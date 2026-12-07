"""Cliente OpenAI-compativel. Serve OpenRouter, OmniRoute ou qualquer gateway
que fale /chat/completions — trocar de provedor e' mudar .env, nunca codigo."""
import asyncio
import json
import logging
import time
from typing import Any

import httpx

from . import config

LOG = logging.getLogger(__name__)


class ErroLLM(Exception):
    """Falha ao falar com o provedor de modelo."""


_cliente: httpx.AsyncClient | None = None


def cliente() -> httpx.AsyncClient:
    """Um AsyncClient para todo o processo, criado na primeira chamada.

    Antes cada rodada abria e fechava o proprio cliente. Isso joga fora o pool
    de conexoes: uma migracao com 6 rodadas de ferramenta pagava 6 handshakes
    TCP+TLS com o gateway. Reusar tambem deixa keep-alive funcionar.
    """
    global _cliente
    if _cliente is None or _cliente.is_closed:
        _cliente = httpx.AsyncClient(
            timeout=httpx.Timeout(
                # `connect` curto porque gateway parado tem que falhar rapido;
                # `read` longo porque modelo pensando e' normal.
                connect=config.TIMEOUT_LLM_CONEXAO,
                read=config.TIMEOUT_LLM,
                write=config.TIMEOUT_LLM_CONEXAO,
                pool=config.TIMEOUT_LLM_CONEXAO,
            ),
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
        )
    return _cliente


async def fechar_cliente() -> None:
    """Chamado no shutdown do servico para nao vazar socket."""
    global _cliente
    if _cliente is not None and not _cliente.is_closed:
        await _cliente.aclose()
    _cliente = None


def _cabecalhos() -> dict[str, str]:
    cab = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.LLM_API_KEY}",
    }
    # OpenRouter usa estes dois para atribuicao; outros gateways ignoram.
    if config.LLM_PROVEDOR == "openrouter":
        cab["HTTP-Referer"] = config.APP_URL
        cab["X-Title"] = config.APP_TITULO
    return cab


class ErroLLMFatal(ErroLLM):
    """Falha que nao adianta tentar em outro modelo (chave recusada, etc).

    Separada de ErroLLM porque a cadeia de fallback so' faz sentido para falha
    do PROVEDOR (502, 429, sem cota, resposta vazia). Chave errada e' erro de
    configuracao: tentar os outros modelos so' multiplica o tempo de espera
    antes de mostrar a mesma mensagem.
    """


async def completar(
    mensagens: list[dict[str, Any]],
    ferramentas: list[dict[str, Any]] | None = None,
    modelo: str | None = None,
) -> dict[str, Any]:
    """Uma rodada de chat completion, com fallback entre modelos.

    Percorre `config.LLM_MODELOS` na ordem ate um responder. Motivo real: o
    roteador `auto/*` do gateway anuncia que troca de provedor sozinho, mas em
    2026-08-27 ele tentou 4 free seguidos (grok-cli, devin-cli, kimi-coding,
    nemotron) e devolveu 502 em todos — enquanto `opencode/nemotron-3-ultra-free`
    chamado direto respondia 200. Depender de UM alias deixava a MIA muda.

    `modelo` explicito pula a cadeia: quem pede um modelo especifico (teste,
    diagnostico) quer aquele, nao um substituto.
    """
    cadeia = (modelo,) if modelo else config.LLM_MODELOS
    falhas: list[str] = []
    recusas_de_chave = 0
    for candidato in cadeia:
        try:
            return await _com_retry(mensagens, ferramentas, candidato)
        except ErroLLMFatal as erro:
            # 401 NAO aborta a cadeia. Num gateway com varios provedores, a
            # chave pode valer para uns e nao para outros: medido em
            # 2026-09-01, `opencode/big-pickle` e `auto/best-free` deram 200
            # enquanto `oc/hy3-free` deu 401. Abortar no primeiro 401 jogava
            # fora um modelo que funcionava e deixava a MIA muda a toa.
            # So' vira erro de configuracao quando TODOS recusam a chave.
            recusas_de_chave += 1
            falhas.append(f"{candidato}: {erro}")
        except ErroLLM as erro:
            falhas.append(f"{candidato}: {erro}")

    if recusas_de_chave == len(cadeia):
        raise ErroLLMFatal(
            "Todos os modelos recusaram a chave (401). Isso e' configuracao, nao "
            "indisponibilidade: confira MIA_LLM_API_KEY no agent/.env. Tentei "
            + " | ".join(falhas)
        )
    raise ErroLLM(
        "Nenhum modelo da cadeia respondeu. Tentei "
        + " | ".join(falhas)
        + ". Ajuste MIA_LLM_MODEL no agent/.env (aceita lista separada por virgula)."
    )


async def _com_retry(
    mensagens: list[dict[str, Any]],
    ferramentas: list[dict[str, Any]] | None,
    modelo: str,
) -> dict[str, Any]:
    """Tenta o MESMO modelo algumas vezes antes de desistir dele.

    Falha de provedor costuma ser instantanea e passageira: 502 de upstream,
    429 de rajada, conexao recusada durante um restart do gateway. Descer a
    cadeia na primeira falha abandonava um modelo que voltaria em um segundo —
    e, quando os dois modelos passam pelo mesmo upstream, derrubava a conversa
    inteira por um solucco de dois segundos.

    Erro fatal (chave recusada) nao repete: repetir nao muda o resultado.
    """
    ultimo: ErroLLM | None = None
    for tentativa in range(1, config.TENTATIVAS_POR_MODELO + 1):
        inicio = time.monotonic()
        try:
            resposta = await _uma_tentativa(mensagens, ferramentas, modelo)
        except ErroLLMFatal:
            raise
        except ErroLLM as erro:
            ultimo = erro
            LOG.warning(
                "llm falhou modelo=%s tentativa=%d/%d em %.1fs: %s",
                modelo, tentativa, config.TENTATIVAS_POR_MODELO,
                time.monotonic() - inicio, str(erro)[:200],
            )
            if tentativa < config.TENTATIVAS_POR_MODELO:
                await asyncio.sleep(config.ESPERA_ENTRE_TENTATIVAS)
            continue

        LOG.info(
            "llm ok modelo=%s tentativa=%d em %.1fs ferramentas=%d",
            modelo, tentativa, time.monotonic() - inicio,
            len(resposta.get("tool_calls") or []),
        )
        return resposta

    raise ultimo if ultimo is not None else ErroLLM(f"{modelo} nao respondeu.")


async def _uma_tentativa(
    mensagens: list[dict[str, Any]],
    ferramentas: list[dict[str, Any]] | None,
    modelo: str,
) -> dict[str, Any]:
    """Uma chamada a UM modelo. Devolve a `message` ou levanta ErroLLM."""
    corpo: dict[str, Any] = {
        "model": modelo,
        "messages": mensagens,
    }
    if ferramentas:
        corpo["tools"] = ferramentas
        corpo["tool_choice"] = "auto"

    try:
        r = await cliente().post(
            f"{config.LLM_BASE_URL}/chat/completions",
            headers=_cabecalhos(),
            json=corpo,
        )
    except httpx.RequestError as e:
        raise ErroLLM(f"Nao consegui falar com o provedor de modelo: {e}") from e

    if r.status_code == 401:
        raise ErroLLMFatal("Chave de API recusada (401). Confira MIA_LLM_API_KEY no agent/.env.")
    if r.status_code == 402:
        raise ErroLLMFatal("Sem credito no provedor (402). Modelo escolhido nao e' free?")
    if r.status_code == 429:
        raise ErroLLM(
            "Limite de requisicoes do free tier atingido (429). "
            "Espere alguns minutos ou troque MIA_LLM_MODEL."
        )
    if r.status_code >= 400:
        raise ErroLLM(f"Provedor devolveu {r.status_code}: {r.text[:400]}")

    # OmniRoute devolve SSE (text/event-stream) MESMO sem stream:true no pedido
    # — OpenRouter devolve JSON puro. Detecta pelo content-type em vez de supor
    # um so' formato, senao troca de provedor quebra silenciosamente (o corpo
    # SSE nao e' JSON valido, r.json() estoura ValueError e parece erro de rota).
    if "text/event-stream" in r.headers.get("content-type", ""):
        return _validar_mensagem(_montar_mensagem_de_sse(r.text), modelo)

    try:
        dados = r.json()
    except ValueError as e:
        raise ErroLLM(f"Resposta do provedor nao e' JSON valido: {r.text[:300]}") from e

    escolhas = dados.get("choices") or []
    if not escolhas:
        erro = dados.get("error") or dados
        raise ErroLLM(f"Provedor nao devolveu resposta utilizavel: {str(erro)[:400]}")

    return _validar_mensagem(escolhas[0].get("message") or {}, modelo)


def _validar_mensagem(mensagem: dict[str, Any], modelo: str) -> dict[str, Any]:
    """Rejeita resposta que chegou 200 mas nao traz nada utilizavel.

    Caso real (nemotron-3-ultra-free, 2026-08-27): HTTP 200, 399 tokens de
    saida, `content: null` e o texto inteiro dentro de `reasoning_content` —
    o modelo gastou a saida pensando e nunca falou. Sem esta checagem a MIA
    devolvia um balao vazio ao usuario e o log dizia "sucesso". Tratar como
    falha faz a cadeia de fallback tentar o proximo modelo, que e' o
    comportamento util.
    """
    if mensagem.get("tool_calls"):
        _conferir_tool_calls(mensagem["tool_calls"], modelo)
        return mensagem
    if mensagem.get("content"):
        return mensagem
    if mensagem.get("reasoning_content") or mensagem.get("reasoning"):
        raise ErroLLM(
            f"{modelo} respondeu so' com raciocinio interno (reasoning_content) e "
            "deixou content vazio — gastou a saida pensando e nao falou."
        )
    raise ErroLLM(f"{modelo} devolveu 200 sem conteudo e sem chamada de ferramenta.")


def _conferir_tool_calls(chamadas: list[dict[str, Any]], modelo: str) -> None:
    """Recusa tool_call remontado errado, em vez de mandar de volta ao provedor.

    O bug de 2026-08-27 passou despercebido porque nada olhava o resultado da
    remontagem: nome colado (`consultar_cadernolistar_opcoes_de_migracao`) e
    argumentos concatenados viravam JSON invalido, seguiam para a proxima
    rodada, e o provedor respondia 400. O usuario via "erro do provedor" e nos
    procuravamos no lugar errado. Falhar AQUI aponta para a causa certa e ainda
    deixa a cadeia tentar de novo.
    """
    for chamada in chamadas:
        funcao = chamada.get("function") or {}
        nome = funcao.get("name") or ""
        if not nome:
            raise ErroLLM(f"{modelo} devolveu tool_call sem nome de funcao.")
        argumentos = funcao.get("arguments") or "{}"
        try:
            json.loads(argumentos)
        except json.JSONDecodeError as erro:
            raise ErroLLM(
                f"{modelo} devolveu argumentos invalidos para '{nome}': {erro}. "
                f"Recebido: {argumentos[:120]}"
            ) from erro


def _chave_da_chamada(
    chamada: dict[str, Any], ultima: object, por_indice: dict[int, str]
) -> object:
    """Decide a qual tool_call este fragmento pertence.

    O formato da OpenAI numera os fragmentos com `index`, e agrupar por ele
    bastava. O OmniRoute NAO manda `index` — ele identifica cada chamada pelo
    `id` e entrega a chamada inteira num delta so'. Com `chamada.get("index", 0)`
    as duas chamadas caiam no mesmo balde e os nomes eram CONCATENADOS:
    `consultar_caderno` + `listar_opcoes_de_migracao` virou
    `consultar_cadernolistar_opcoes_de_migracao`, ferramenta que nao existe.

    O estrago nao parava ai. Os `arguments` tambem colavam, virando JSON
    invalido, e na rodada seguinte a MIA devolvia ao provedor uma mensagem de
    assistant com tool_call inexistente — que o provedor rejeitava com HTTP 400.
    O erro chegava ao usuario como "Provedor devolveu 400 / upstream request
    failed", culpando o gateway por um bug nosso. Travou duas migracoes reais
    de PostgreSQL em 2026-08-27.

    `por_indice` guarda o vinculo index -> chave. Ele e' necessario porque no
    padrao OpenAI so' o PRIMEIRO fragmento traz o `id`; os pedacos seguintes de
    argumento vem so' com `index`. Sem esse mapa, o primeiro fragmento abriria
    a chave "id:c1" e o segundo abriria "idx:0" — duas chamadas onde ha uma.

    Ordem de preferencia:
    1. `index` ja conhecido — continuacao de uma chamada aberta.
    2. `index` novo — abre chave (usando o `id` se veio junto) e registra.
    3. `id` sozinho — o caso do OmniRoute, que nao manda index.
    4. a ultima chave aberta — fragmento sem identificacao nenhuma pertence a
       chamada que estava sendo montada.
    """
    indice = chamada.get("index")
    identificador = chamada.get("id")

    if indice is not None:
        if indice in por_indice:
            return por_indice[indice]
        chave = f"id:{identificador}" if identificador else f"idx:{indice}"
        por_indice[indice] = chave
        return chave

    if identificador:
        return f"id:{identificador}"

    return ultima if ultima is not None else "idx:0"


def _montar_mensagem_de_sse(corpo_bruto: str) -> dict[str, Any]:
    """Reconstroi a `message` final (formato nao-streaming) a partir de um
    corpo SSE delta-a-delta. tool_calls chegam fatiados por indice — nome e
    argumentos vao sendo concatenados ate a ultima parte."""
    partes_conteudo: list[str] = []
    partes_raciocinio: list[str] = []
    chamadas_por_chave: dict[object, dict[str, Any]] = {}
    papel = "assistant"
    erro_do_stream: str | None = None
    ultima_chave: object = None
    indice_para_chave: dict[int, str] = {}

    for linha in corpo_bruto.splitlines():
        linha = linha.strip()
        if not linha.startswith("data:"):
            continue
        bruto = linha[len("data:"):].strip()
        if not bruto or bruto == "[DONE]":
            continue
        try:
            evento = json.loads(bruto)
        except json.JSONDecodeError:
            continue  # linha SSE corrompida/incompleta — ignora, nao derruba a resposta toda

        # O gateway pode mandar um evento de erro DEPOIS do primeiro [DONE]
        # (ex.: OmniRoute com "Provider returned empty content" e tokens-out=0).
        # Sem ler isso, a falha do provedor chega ao usuario como "o modelo
        # devolveu uma resposta vazia" — mensagem que joga a culpa no lugar
        # errado e esconde a causa real. Guarda e reporta no fim.
        if evento.get("error"):
            erro = evento["error"]
            erro_do_stream = (
                erro.get("message") if isinstance(erro, dict) else str(erro)
            ) or "erro sem mensagem"
            continue

        escolhas = evento.get("choices") or []
        if not escolhas:
            continue
        delta = escolhas[0].get("delta") or {}

        if delta.get("role"):
            papel = delta["role"]
        if delta.get("content"):
            partes_conteudo.append(delta["content"])
        # Modelo "reasoning" manda o pensamento aqui e as vezes nunca preenche
        # content. Guardamos para o chamador saber distinguir "nao respondeu"
        # de "so' pensou" — sao problemas diferentes.
        for campo in ("reasoning_content", "reasoning"):
            if delta.get(campo):
                partes_raciocinio.append(delta[campo])

        for chamada in delta.get("tool_calls") or []:
            chave = _chave_da_chamada(chamada, ultima_chave, indice_para_chave)
            ultima_chave = chave
            atual = chamadas_por_chave.setdefault(
                chave,
                {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
            )
            if chamada.get("id"):
                atual["id"] = chamada["id"]
            funcao = chamada.get("function") or {}
            if funcao.get("name"):
                atual["function"]["name"] += funcao["name"]
            if funcao.get("arguments"):
                atual["function"]["arguments"] += funcao["arguments"]

    conteudo = "".join(partes_conteudo)
    raciocinio = "".join(partes_raciocinio)

    # So' estoura se o stream reportou erro E nao veio nada aproveitavel. Erro
    # depois de conteudo/ferramenta valida nao invalida o que ja chegou.
    if erro_do_stream and not conteudo and not chamadas_por_chave:
        raise ErroLLM(
            f"O provedor de modelo falhou: {erro_do_stream}. "
            "Confira MIA_LLM_BASE_URL e MIA_LLM_MODEL no agent/.env: "
            "o modelo escolhido pode estar sem credito, sem cota ou fora do ar."
        )

    mensagem: dict[str, Any] = {"role": papel, "content": conteudo or None}
    if chamadas_por_chave:
        # Ordem de chegada, nao ordem alfabetica: a chave agora e' texto
        # ("id:call-b" < "id:call-a" seria uma inversao silenciosa).
        mensagem["tool_calls"] = list(chamadas_por_chave.values())
    if raciocinio and not conteudo and not chamadas_por_chave:
        mensagem["reasoning_content"] = raciocinio
    return mensagem


async def listar_modelos_free_com_ferramentas() -> list[dict[str, Any]]:
    """Modelos :free que declaram suporte a tool use.

    Existe porque nem todo modelo gratuito suporta ferramentas — e descobrir isso
    na hora da demo e' tarde demais.
    """
    async with httpx.AsyncClient(timeout=30) as cliente:
        r = await cliente.get(f"{config.LLM_BASE_URL}/models", headers=_cabecalhos())
    if r.status_code >= 400:
        raise ErroLLM(f"Nao consegui listar modelos: {r.status_code} {r.text[:200]}")

    achados = []
    for m in r.json().get("data", []):
        ident = m.get("id", "")
        # Dois formatos de catalogo: OpenRouter usa supported_parameters
        # (lista de strings); OmniRoute usa capabilities.tool_calling (bool).
        suporta_tools = "tools" in (m.get("supported_parameters") or []) or bool(
            (m.get("capabilities") or {}).get("tool_calling")
        )
        # "auto/*" (OmniRoute) sao aliases de roteamento inteligente, nao tem
        # sufixo ":free" mas cobrem opcoes gratuitas por baixo — incluir tambem.
        e_gratis_ou_roteado = ident.endswith(":free") or ident.startswith("auto/")
        if suporta_tools and e_gratis_ou_roteado:
            achados.append(
                {
                    "id": ident,
                    "contexto": m.get("context_length"),
                    "nome": m.get("name", ident),
                }
            )
    achados.sort(key=lambda x: -(x.get("contexto") or 0))
    return achados
