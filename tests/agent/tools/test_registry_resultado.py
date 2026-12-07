"""Testa a ferramenta consultar_resultado_migracao depois do fix: devolve
LINK de download, nunca tenta buscar/embutir o binario do .sql."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import config  # noqa: E402
from app.tools import registry  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_consultar_resultado_migracao_concluida_devolve_url_download(monkeypatch):
    async def _status_fake(job_id: str):
        return {"status": "CONCLUIDO", "jobId": job_id}

    monkeypatch.setattr(registry.worker, "consultar_status", _status_fake)
    monkeypatch.setattr(config, "AGENTE_URL_PUBLICA", "http://localhost:8090")

    resultado_str = await registry.executar("consultar_resultado_migracao", {"job_id": "abc-123"})
    resultado = json.loads(resultado_str)

    assert resultado["status"] == "CONCLUIDO"
    assert resultado["url_download"] == "http://localhost:8090/download/abc-123"
    # nunca deve tentar buscar o binario aqui
    assert "conteudo" not in resultado


@pytest.mark.anyio
async def test_consultar_resultado_migracao_ainda_processando_nao_da_link(monkeypatch):
    async def _status_fake(job_id: str):
        return {"status": "PROCESSANDO", "jobId": job_id}

    monkeypatch.setattr(registry.worker, "consultar_status", _status_fake)

    resultado_str = await registry.executar("consultar_resultado_migracao", {"job_id": "abc-123"})
    resultado = json.loads(resultado_str)

    assert "url_download" not in resultado
    assert resultado["status"] == "PROCESSANDO"


@pytest.mark.anyio
async def test_consultar_resultado_migracao_propaga_erro_do_worker(monkeypatch):
    async def _status_fake(job_id: str):
        return {"erro": "motor_indisponivel", "detalhe": "worker parado"}

    monkeypatch.setattr(registry.worker, "consultar_status", _status_fake)

    resultado_str = await registry.executar("consultar_resultado_migracao", {"job_id": "abc-123"})
    resultado = json.loads(resultado_str)

    assert resultado["erro"] == "motor_indisponivel"
