"""Testa o cliente LLM contra os dois formatos de resposta reais: JSON puro
(OpenRouter) e SSE mesmo sem stream:true (OmniRoute — achado ao vivo:
content-type sempre text/event-stream, independente do parametro `stream`
no pedido). Sem esse fix, trocar pra OmniRoute quebraria toda chamada com
'Resposta do provedor nao e' JSON valido'.
"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import config, llm  # noqa: E402

_AsyncClientReal = httpx.AsyncClient


def _client_mockado(handler):
    return _AsyncClientReal(transport=httpx.MockTransport(handler))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _sem_cliente_reaproveitado():
    """O cliente HTTP agora vive no modulo, entre chamadas.

    Sem zerar aqui, o primeiro teste que monkeypatcha httpx.AsyncClient deixa o
    mock cacheado e os testes seguintes usam o mock do anterior — falha que
    depende da ORDEM dos testes, o pior tipo de teste instavel.
    """
    llm._cliente = None
    yield
    llm._cliente = None


def _resposta_sse(*eventos: dict) -> httpx.Response:
    corpo = "".join(f"data: {__import__('json').dumps(e)}\n\n" for e in eventos) + "data: [DONE]\n\n"
    return httpx.Response(200, text=corpo, headers={"content-type": "text/event-stream"})


@pytest.mark.anyio
async def test_completar_com_resposta_json_pura_openrouter(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "oi"}}]},
            headers={"content-type": "application/json"},
        )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    mensagem = await llm.completar([{"role": "user", "content": "oi"}])

    assert mensagem == {"role": "assistant", "content": "oi"}


@pytest.mark.anyio
async def test_completar_com_sse_reconstroi_conteudo_de_texto(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return _resposta_sse(
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "o"}}]},
            {"choices": [{"delta": {"content": "k"}}]},
        )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    mensagem = await llm.completar([{"role": "user", "content": "oi"}])

    assert mensagem["role"] == "assistant"
    assert mensagem["content"] == "ok"
    assert "tool_calls" not in mensagem


@pytest.mark.anyio
async def test_completar_com_sse_reconstroi_tool_call_fatiado(monkeypatch):
    # Arrange: tool_call chega em pedacos, como o OpenAI streaming real faz —
    # id/nome no primeiro chunk do indice, argumentos concatenados aos poucos.
    def handler(request: httpx.Request) -> httpx.Response:
        return _resposta_sse(
            {"choices": [{"delta": {"role": "assistant", "tool_calls": [
                {"index": 0, "id": "call_1", "function": {"name": "consultar_status_migracao", "arguments": ""}}
            ]}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": '{"job_'}}
            ]}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": 'id": "abc"}'}}
            ]}}]},
        )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    mensagem = await llm.completar([{"role": "user", "content": "status?"}])

    assert mensagem["tool_calls"] == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "consultar_status_migracao", "arguments": '{"job_id": "abc"}'},
        }
    ]


@pytest.mark.anyio
async def test_completar_com_sse_ignora_linha_corrompida_sem_quebrar(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        corpo = (
            'data: {"choices": [{"delta": {"content": "a"}}]}\n\n'
            "data: {isso nao e json valido\n\n"
            'data: {"choices": [{"delta": {"content": "b"}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=corpo, headers={"content-type": "text/event-stream"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    mensagem = await llm.completar([{"role": "user", "content": "oi"}])

    assert mensagem["content"] == "ab"


@pytest.mark.anyio
async def test_listar_modelos_free_com_ferramentas_formato_openrouter(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [
            {"id": "minimax/minimax-m3:free", "supported_parameters": ["tools"], "context_length": 1000},
            {"id": "modelo-pago:pro", "supported_parameters": ["tools"], "context_length": 1000},
            {"id": "sem-tools:free", "supported_parameters": [], "context_length": 1000},
        ]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    modelos = await llm.listar_modelos_free_com_ferramentas()

    assert [m["id"] for m in modelos] == ["minimax/minimax-m3:free"]


@pytest.mark.anyio
async def test_listar_modelos_free_com_ferramentas_formato_omniroute(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [
            {"id": "auto/best-free", "capabilities": {"tool_calling": True}, "context_length": 1000000},
            {"id": "auto/best-vision", "capabilities": {"tool_calling": False}, "context_length": 1000000},
            {"id": "cline/algum-modelo-pago", "capabilities": {"tool_calling": True}, "context_length": 1000},
        ]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    modelos = await llm.listar_modelos_free_com_ferramentas()

    assert [m["id"] for m in modelos] == ["auto/best-free"]


@pytest.mark.anyio
async def test_cadeia_cai_para_o_proximo_modelo_quando_o_primeiro_falha(monkeypatch):
    """Regressao 2026-08-27: `auto/best-free` deu 502 em 4 provedores seguidos
    e a MIA morreu na primeira falha, com nemotron respondendo 200 ao lado."""
    monkeypatch.setattr(config, "LLM_MODELOS", ("quebrado", "bom"))
    # 1 tentativa por modelo: o que este teste verifica e' a TROCA de modelo,
    # nao o retry. Com o default de 2 a lista viria ["quebrado","quebrado","bom"].
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 1)
    tentados = []

    async def _fake(mensagens, ferramentas, modelo):
        tentados.append(modelo)
        if modelo == "quebrado":
            raise llm.ErroLLM("Provedor devolveu 502")
        return {"role": "assistant", "content": "ok"}

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    assert (await llm.completar([]))["content"] == "ok"
    assert tentados == ["quebrado", "bom"]


@pytest.mark.anyio
async def test_401_nao_repete_o_mesmo_modelo(monkeypatch):
    """401 nao melhora com insistencia: nao ha' retry NO MESMO modelo.

    Regra revista em 2026-09-01: antes o 401 abortava a cadeia INTEIRA. Isso
    estava errado num gateway multi-provedor, onde a mesma chave vale para uns
    e nao para outros. O que continua valendo e' nao repetir o modelo que ja'
    recusou — a cadeia segue para o proximo (ver
    test_401_de_um_modelo_nao_derruba_a_cadeia)."""
    monkeypatch.setattr(config, "LLM_MODELOS", ("a", "b", "c"))
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 3)
    monkeypatch.setattr(config, "ESPERA_ENTRE_TENTATIVAS", 0)
    tentados = []

    async def _fake(mensagens, ferramentas, modelo):
        tentados.append(modelo)
        raise llm.ErroLLMFatal("Chave de API recusada (401).")

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    with pytest.raises(llm.ErroLLMFatal):
        await llm.completar([])
    # Uma tentativa por modelo, nao tres: 401 nao se resolve repetindo.
    assert tentados == ["a", "b", "c"]


@pytest.mark.anyio
async def test_cadeia_esgotada_diz_o_que_cada_modelo_respondeu(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODELOS", ("um", "dois"))

    async def _fake(mensagens, ferramentas, modelo):
        raise llm.ErroLLM(f"502 em {modelo}")

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    with pytest.raises(llm.ErroLLM) as erro:
        await llm.completar([])
    assert "um: 502 em um" in str(erro.value)
    assert "dois: 502 em dois" in str(erro.value)


def test_resposta_so_com_raciocinio_e_tratada_como_falha():
    """Caso real: HTTP 200, 399 tokens de saida, content null e o texto todo em
    reasoning_content. Passava adiante como sucesso e o usuario via balao vazio."""
    with pytest.raises(llm.ErroLLM, match="raciocinio interno"):
        llm._validar_mensagem(
            {"role": "assistant", "content": None, "reasoning_content": "pensando..."},
            "nemotron",
        )


def test_resposta_com_tool_call_sem_texto_continua_valida():
    mensagem = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": "1", "function": {"name": "listar_estados", "arguments": "{}"}}
        ],
    }
    assert llm._validar_mensagem(mensagem, "x") is mensagem


def _sse(*eventos: str) -> str:
    return "".join(f"data: {e}\n\n" for e in eventos) + "data: [DONE]\n\n"


def test_duas_ferramentas_sem_index_nao_colam_os_nomes():
    """Regressao 2026-08-27: o OmniRoute manda tool_calls com `id` e SEM `index`.

    Agrupar por index jogava as duas no mesmo balde e o nome virava
    `consultar_cadernolistar_opcoes_de_migracao`. Na rodada seguinte o provedor
    rejeitava a mensagem com HTTP 400 e o usuario via "erro do provedor" —
    culpando o gateway por um bug nosso. Travou duas migracoes reais.
    """
    corpo = _sse(
        '{"choices":[{"delta":{"role":"assistant","tool_calls":[{"id":"call-a",'
        '"function":{"name":"consultar_caderno","arguments":"{}"}}]}}]}',
        '{"choices":[{"delta":{"tool_calls":[{"id":"call-b",'
        '"function":{"name":"listar_opcoes_de_migracao","arguments":"{\\"x\\":1}"}}]}}]}',
    )

    mensagem = llm._montar_mensagem_de_sse(corpo)

    nomes = [c["function"]["name"] for c in mensagem["tool_calls"]]
    assert nomes == ["consultar_caderno", "listar_opcoes_de_migracao"]
    assert [c["id"] for c in mensagem["tool_calls"]] == ["call-a", "call-b"]
    assert mensagem["tool_calls"][1]["function"]["arguments"] == '{"x":1}'


def test_formato_openai_com_index_continua_funcionando():
    """Argumentos fatiados por index (padrao OpenAI) ainda precisam concatenar."""
    corpo = _sse(
        '{"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1",'
        '"function":{"name":"buscar_cidades","arguments":"{\\"uf\\":"}}]}}]}',
        '{"choices":[{"delta":{"tool_calls":[{"index":0,'
        '"function":{"arguments":"\\"PA\\"}"}}]}}]}',
    )

    mensagem = llm._montar_mensagem_de_sse(corpo)

    assert len(mensagem["tool_calls"]) == 1
    assert mensagem["tool_calls"][0]["function"]["arguments"] == '{"uf":"PA"}'


def test_fragmento_sem_id_e_sem_index_continua_a_chamada_anterior():
    corpo = _sse(
        '{"choices":[{"delta":{"tool_calls":[{"id":"c1",'
        '"function":{"name":"listar_estados","arguments":"{\\"a\\":"}}]}}]}',
        '{"choices":[{"delta":{"tool_calls":[{"function":{"arguments":"1}"}}]}}]}',
    )

    mensagem = llm._montar_mensagem_de_sse(corpo)

    assert len(mensagem["tool_calls"]) == 1
    assert mensagem["tool_calls"][0]["function"]["arguments"] == '{"a":1}'


@pytest.mark.anyio
async def test_tenta_o_mesmo_modelo_de_novo_antes_de_trocar(monkeypatch):
    """Solucco de provedor nao pode custar o modelo que estava funcionando."""
    monkeypatch.setattr(config, "LLM_MODELOS", ("unico",))
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 2)
    monkeypatch.setattr(config, "ESPERA_ENTRE_TENTATIVAS", 0)
    tentativas = []

    async def _fake(mensagens, ferramentas, modelo):
        tentativas.append(modelo)
        if len(tentativas) == 1:
            raise llm.ErroLLM("Provedor devolveu 502")
        return {"role": "assistant", "content": "voltou"}

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    assert (await llm.completar([]))["content"] == "voltou"
    assert tentativas == ["unico", "unico"]


@pytest.mark.anyio
async def test_chave_recusada_nao_repete(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODELOS", ("a",))
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 3)
    monkeypatch.setattr(config, "ESPERA_ENTRE_TENTATIVAS", 0)
    tentativas = []

    async def _fake(mensagens, ferramentas, modelo):
        tentativas.append(modelo)
        raise llm.ErroLLMFatal("401")

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    with pytest.raises(llm.ErroLLMFatal):
        await llm.completar([])
    assert len(tentativas) == 1


def test_argumentos_de_tool_call_invalidos_viram_falha():
    """Dois JSON concatenados eram exatamente o sintoma do bug do index."""
    with pytest.raises(llm.ErroLLM, match="argumentos invalidos"):
        llm._validar_mensagem(
            {
                "role": "assistant",
                "tool_calls": [
                    {"id": "1", "function": {"name": "x", "arguments": '{"a":1}{"b":2}'}}
                ],
            },
            "modelo",
        )


def test_tool_call_sem_nome_vira_falha():
    with pytest.raises(llm.ErroLLM, match="sem nome"):
        llm._validar_mensagem(
            {"role": "assistant", "tool_calls": [{"id": "1", "function": {"arguments": "{}"}}]},
            "modelo",
        )


@pytest.mark.anyio
async def test_401_de_um_modelo_nao_derruba_a_cadeia(monkeypatch):
    """Medido em 2026-09-01: a mesma chave dava 200 em `opencode/big-pickle` e
    `auto/best-free` e 401 em `oc/hy3-free`. Tratar 401 como fatal abortava a
    cadeia no meio e deixava a MIA muda com um modelo bom logo adiante."""
    monkeypatch.setattr(config, "LLM_MODELOS", ("recusa", "bom"))
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 1)
    tentados = []

    async def _fake(mensagens, ferramentas, modelo):
        tentados.append(modelo)
        if modelo == "recusa":
            raise llm.ErroLLMFatal("Chave de API recusada (401).")
        return {"role": "assistant", "content": "segui"}

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    assert (await llm.completar([]))["content"] == "segui"
    assert tentados == ["recusa", "bom"]


@pytest.mark.anyio
async def test_401_em_todos_vira_erro_de_configuracao(monkeypatch):
    """Quando ninguem aceita a chave, ai' sim o problema e' o .env — e a
    mensagem tem que dizer isso, nao 'provedor indisponivel'."""
    monkeypatch.setattr(config, "LLM_MODELOS", ("a", "b"))
    monkeypatch.setattr(config, "TENTATIVAS_POR_MODELO", 1)

    async def _fake(mensagens, ferramentas, modelo):
        raise llm.ErroLLMFatal("Chave de API recusada (401).")

    monkeypatch.setattr(llm, "_uma_tentativa", _fake)

    with pytest.raises(llm.ErroLLMFatal, match="MIA_LLM_API_KEY"):
        await llm.completar([])
