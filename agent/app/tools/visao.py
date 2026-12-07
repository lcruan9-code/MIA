"""A MIA le print da tela de cadastro do sistema de origem.

Por que isso resolve um problema real: o schema diz que existe uma coluna
`ESPECI` e outra `LOCAL_PRODUTO`, mas nao diz qual delas o operador enxerga
como "Descricao do produto". O print da tela diz — o rotulo esta escrito ao
lado do campo. E' a prova que falta para desempatar o que o nome da coluna nao
resolve.

Nunca decide sozinho (cumpre o contrato VisionAdapter): devolve candidatos com
confianca, e o que a MIA fizer com eles passa pelo usuario.
"""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

import httpx

from .. import caderno, config, dicionario

# Um print de tela nao precisa de mais que isso, e limite alto vira custo.
LIMITE_BYTES = 6 * 1024 * 1024
EXTENSOES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

INSTRUCAO = """Voce esta vendo o print de uma tela de CADASTRO de um sistema legado.

Liste os campos visiveis. Para cada um devolva:
- "rotulo": o texto que aparece na tela, exatamente como escrito
- "valor": o conteudo preenchido, se houver (senao "")
- "confianca": 0.0 a 1.0, o quanto voce tem certeza de que leu certo

Responda SO com JSON no formato:
{"campos": [{"rotulo": "...", "valor": "...", "confianca": 0.9}]}

Nao invente campo que nao esta na imagem. Se a imagem estiver ilegivel,
devolva {"campos": []}."""


def _erro(codigo: str, detalhe: str) -> dict[str, Any]:
    return {"erro": codigo, "detalhe": detalhe}


async def _perguntar_ao_modelo(imagem: bytes, mime: str) -> dict[str, Any]:
    """Manda a imagem para o provedor no formato OpenAI (image_url + base64)."""
    corpo = {
        "model": config.LLM_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": INSTRUCAO},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime};base64,{base64.b64encode(imagem).decode()}"
                        },
                    },
                ],
            }
        ],
    }
    cabecalhos = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.LLM_API_KEY}",
    }
    async with httpx.AsyncClient(timeout=config.TIMEOUT_LLM) as cliente:
        resposta = await cliente.post(
            f"{config.LLM_BASE_URL}/chat/completions", headers=cabecalhos, json=corpo
        )

    if resposta.status_code >= 400:
        return _erro(
            "modelo_recusou_a_imagem",
            f"HTTP {resposta.status_code}: {resposta.text[:200]}. "
            "O modelo configurado pode nao aceitar imagem — troque MIA_LLM_MODEL "
            "por um com visao, ou me diga os campos por escrito.",
        )

    # O gateway as vezes devolve SSE mesmo sem stream; reusa o parser do llm.
    from .. import llm  # noqa: PLC0415

    if "text/event-stream" in resposta.headers.get("content-type", ""):
        mensagem = llm._montar_mensagem_de_sse(resposta.text)
    else:
        escolhas = resposta.json().get("choices") or []
        mensagem = (escolhas[0].get("message") if escolhas else {}) or {}

    texto = (mensagem.get("content") or "").strip()
    if not texto:
        return _erro("resposta_vazia", "O modelo nao devolveu nada para a imagem.")

    achado = re.search(r"\{.*\}", texto, re.S)
    if not achado:
        return _erro("resposta_nao_e_json", texto[:200])
    try:
        return json.loads(achado.group(0))
    except json.JSONDecodeError:
        return _erro("json_invalido", texto[:200])


def _casar_com_campos_do_lc(entidade: str, campos: list[dict]) -> list[dict[str, Any]]:
    """Rotulo da tela -> campo do LC, usando o mesmo dicionario do mapeamento."""
    dic = dicionario.carregar()
    sinonimos = dic["sinonimos"].get(entidade, {})
    saida = []
    for campo in campos:
        rotulo = str(campo.get("rotulo", "")).strip()
        if not rotulo:
            continue
        norm = dicionario.normalizar(rotulo)
        destino = next(
            (d for d, alt in sinonimos.items() if norm == d or norm in alt), None
        )
        if destino is None:
            destino = next(
                (
                    d
                    for tk in norm.split("_")
                    for d, alt in sinonimos.items()
                    if tk and (tk == d or tk in alt)
                ),
                None,
            )
        saida.append(
            {
                "rotulo_na_tela": rotulo,
                "valor_exemplo": str(campo.get("valor", ""))[:60],
                "campo_do_lc": destino,
                "confianca_ocr": campo.get("confianca"),
            }
        )
    return saida


def _texto_do_pdf(caminho: Path) -> dict[str, Any]:
    """Extrai o texto de um PDF de registro (ficha de produto, relatorio).

    PDF costuma ser MELHOR que print para este trabalho: o texto vem exato, sem
    passar por OCR nem por modelo de visao. Um valor lido errado por OCR
    ("O" no lugar de "0") nao casa com nada na busca por coluna, e a MIA
    concluiria que o registro nao esta na tabela — quando o problema era a
    leitura.
    """
    try:
        from pypdf import PdfReader  # noqa: PLC0415
    except ImportError:
        return _erro(
            "pypdf_ausente",
            "Leitura de PDF indisponivel neste ambiente. Peca um print ou os "
            "valores digitados.",
        )

    try:
        leitor = PdfReader(str(caminho))
        paginas = [(p.extract_text() or "") for p in leitor.pages[:5]]
    except Exception as erro:  # noqa: BLE001 — PDF corrompido nao pode derrubar o chat
        return _erro("pdf_ilegivel", f"Nao consegui ler o PDF: {str(erro)[:150]}")

    texto = "\n".join(paginas).strip()
    if not texto:
        return _erro(
            "pdf_sem_texto",
            "O PDF nao tem camada de texto (provavelmente e' imagem escaneada). "
            "Mande como imagem que eu tento ler pela visao, ou digite os valores.",
        )
    return {"texto": texto[:6000], "paginas_lidas": len(paginas)}


async def ler_pdf_de_registro(caminho_do_arquivo: str, entidade: str) -> dict[str, Any]:
    """Le um PDF com UM registro real e devolve o texto para casar com as colunas.

    Fluxo que isto habilita, e que e' o mesmo que um humano faria:
    1. o usuario manda a ficha de um produto (nome, preco, codigo de barras);
    2. daqui sai o texto exato;
    3. `procurar_valores_na_tabela` diz em QUE COLUNA cada valor esta;
    4. batida exata e' prova — nao palpite pelo nome da coluna.
    """
    caminho = Path(caminho_do_arquivo)
    if not caminho.exists():
        return _erro("arquivo_nao_encontrado", f"Nao achei '{caminho_do_arquivo}'.")
    if caminho.suffix.lower() != ".pdf":
        return _erro("nao_e_pdf", f"'{caminho.suffix}' nao e' PDF. Use interpretar_print_de_cadastro.")

    lido = _texto_do_pdf(caminho)
    if "erro" in lido:
        return lido

    caderno.anotar(
        tipo="pdf_lido",
        fonte="ler_pdf_de_registro",
        texto=f"Li um PDF de registro de {entidade}: {lido['paginas_lidas']} pagina(s).",
    )
    return {
        "entidade": entidade,
        "texto_do_documento": lido["texto"],
        "proximo_passo": (
            "Deste texto, extraia os VALORES do registro (nome, preco, codigo de "
            "barras, unidade) e chame procurar_valores_na_tabela com eles. A coluna "
            "que contiver o valor E' o campo — isso e' prova, nao palpite. Depois "
            "grave cada par com ensinar_mapeamento."
        ),
    }


async def interpretar_print_de_cadastro(
    caminho_da_imagem: str, entidade: str
) -> dict[str, Any]:
    """Le o print e diz quais campos do LC aparecem na tela.

    Use quando o schema for ambiguo: duas colunas candidatas ao mesmo campo, ou
    coluna com nome que nao diz nada (ESPECI, DS1, X_DESC). O rotulo da tela
    desempata. Peca ao usuario um print da tela de cadastro DA ENTIDADE que voce
    esta mapeando, com um registro preenchido.
    """
    caminho = Path(caminho_da_imagem)
    if not caminho.exists():
        return _erro("imagem_nao_encontrada", f"Nao achei '{caminho_da_imagem}'.")

    mime = EXTENSOES.get(caminho.suffix.lower())
    if mime is None:
        return _erro(
            "formato_nao_suportado",
            f"'{caminho.suffix}' nao serve. Use {', '.join(sorted(EXTENSOES))}.",
        )

    imagem = caminho.read_bytes()
    if len(imagem) > LIMITE_BYTES:
        return _erro(
            "imagem_grande_demais",
            f"{len(imagem) // 1024} KB acima do limite. Recorte so' a area do cadastro.",
        )

    bruto = await _perguntar_ao_modelo(imagem, mime)
    if "erro" in bruto:
        return bruto

    campos = _casar_com_campos_do_lc(entidade, bruto.get("campos") or [])
    reconhecidos = [c for c in campos if c["campo_do_lc"]]

    caderno.anotar(
        tipo="print_interpretado",
        fonte="interpretar_print_de_cadastro",
        texto=(
            f"Print de cadastro de {entidade}: li {len(campos)} campo(s) na tela, "
            f"{len(reconhecidos)} casaram com campo do LC "
            f"({', '.join(c['campo_do_lc'] for c in reconhecidos[:8])})."
        ),
    )

    return {
        "entidade": entidade,
        "campos_lidos": campos,
        "reconhecidos": len(reconhecidos),
        "proximo_passo": (
            "Confirme com o usuario QUAL COLUNA da tabela corresponde a cada rotulo "
            "da tela e chame ensinar_mapeamento para cada confirmacao. O print diz o "
            "rotulo, so' o usuario sabe o nome da coluna por tras dele."
        ),
    }
