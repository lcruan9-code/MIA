"""Testa o throttling real de polling em loop.conversar() — o fix pro bug
observado: MIA consultava status varias vezes em fracoes de segundo, estourava
MAX_RODADAS_FERRAMENTA quase instantaneamente e desistia antes da migracao
ter tido qualquer chance de terminar.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import config, loop  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _resposta_tool_call(nome: str, argumentos: dict, chamada_id: str = "call-1") -> dict:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": chamada_id, "function": {"name": nome, "arguments": json.dumps(argumentos)}}
        ],
    }


def _resposta_texto(texto: str) -> dict:
    return {"role": "assistant", "content": texto}


@pytest.mark.anyio
async def test_conversar_espera_de_verdade_entre_polls_nao_terminais(monkeypatch):
    # Arrange: LLM sempre pede pra checar status (nunca termina sozinho dentro
    # do limite de rodadas) — o motor "worker" nunca conclui de verdade aqui,
    # so' testamos que o loop ESPERA entre as tentativas.
    monkeypatch.setattr(config, "MAX_RODADAS_FERRAMENTA", 3)
    monkeypatch.setattr(config, "INTERVALO_POLLING_SEGUNDOS", 0.01)  # rapido pro teste

    async def _llm_fake(mensagens, ferramentas):
        return _resposta_tool_call("consultar_status_migracao", {"job_id": "x"})

    async def _executar_fake(nome, argumentos):
        return json.dumps({"status": "PROCESSANDO"})

    dormidas = []

    async def _sleep_fake(segundos):
        dormidas.append(segundos)

    monkeypatch.setattr(loop.llm, "completar", _llm_fake)
    monkeypatch.setattr(loop.registry, "executar", _executar_fake)
    monkeypatch.setattr(loop.asyncio, "sleep", _sleep_fake)

    # Act
    eventos = [e async for e in loop.conversar([], "ja terminou?")]

    # Assert: dormiu entre CADA poll nao-terminal (nao instantaneo)
    assert dormidas == [0.01, 0.01, 0.01]
    assert eventos[-1]["tipo"] == "erro"  # estourou rodadas, mas so' depois de esperar de verdade


@pytest.mark.anyio
async def test_conversar_nao_espera_quando_status_e_terminal(monkeypatch):
    monkeypatch.setattr(config, "MAX_RODADAS_FERRAMENTA", 3)
    monkeypatch.setattr(config, "INTERVALO_POLLING_SEGUNDOS", 5)

    chamadas_llm = {"n": 0}

    async def _llm_fake(mensagens, ferramentas):
        chamadas_llm["n"] += 1
        if chamadas_llm["n"] == 1:
            return _resposta_tool_call("consultar_status_migracao", {"job_id": "x"})
        return _resposta_texto("Pronto! Migracao concluida.")

    async def _executar_fake(nome, argumentos):
        return json.dumps({"status": "CONCLUIDO"})

    dormiu = False

    async def _sleep_fake(segundos):
        nonlocal dormiu
        dormiu = True

    monkeypatch.setattr(loop.llm, "completar", _llm_fake)
    monkeypatch.setattr(loop.registry, "executar", _executar_fake)
    monkeypatch.setattr(loop.asyncio, "sleep", _sleep_fake)

    eventos = [e async for e in loop.conversar([], "ja terminou?")]

    assert dormiu is False  # status terminal — sem espera artificial
    assert eventos[-1]["tipo"] == "resposta"


@pytest.mark.anyio
async def test_conversar_nao_espera_para_ferramentas_que_nao_sao_de_status(monkeypatch):
    monkeypatch.setattr(config, "MAX_RODADAS_FERRAMENTA", 2)
    monkeypatch.setattr(config, "INTERVALO_POLLING_SEGUNDOS", 5)

    chamadas_llm = {"n": 0}

    async def _llm_fake(mensagens, ferramentas):
        chamadas_llm["n"] += 1
        if chamadas_llm["n"] == 1:
            return _resposta_tool_call("listar_sistemas_conhecidos", {})
        return _resposta_texto("Aqui esta a lista.")

    async def _executar_fake(nome, argumentos):
        return json.dumps({"sistemas": ["host"], "status": "PROCESSANDO"})  # status incidental, nao e' sobre migracao

    dormiu = False

    async def _sleep_fake(segundos):
        nonlocal dormiu
        dormiu = True

    monkeypatch.setattr(loop.llm, "completar", _llm_fake)
    monkeypatch.setattr(loop.registry, "executar", _executar_fake)
    monkeypatch.setattr(loop.asyncio, "sleep", _sleep_fake)

    await_result = [e async for e in loop.conversar([], "quais sistemas voce conhece?")]

    assert dormiu is False  # so' throttla consultar_status_migracao/consultar_resultado_migracao
    assert await_result[-1]["tipo"] == "resposta"


def test_teto_de_rodadas_cabe_no_fluxo_de_descoberta():
    """Regressao 2026-08-27: o teto era 6, dimensionado quando a MIA tinha meia
    duzia de ferramentas. Descobrir um sistema novo gasta mais que isso so' no
    caminho legitimo, e o usuario via 'entrei em loop' sem haver loop nenhum."""
    from app import config

    # caderno, analisar, avaliar candidatas, perfilar, seguir relacionamentos,
    # conferir escolha, ensinar tabela, ensinar mapeamento, gerar pacote.
    PASSOS_MINIMOS_DA_DESCOBERTA = 9
    assert config.MAX_RODADAS_FERRAMENTA > PASSOS_MINIMOS_DA_DESCOBERTA
