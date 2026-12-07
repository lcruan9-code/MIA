"""Teste de integracao do endpoint /download — confirma o fix do bug real:
MIA nao conseguia entregar o .sql pronto porque a rota antiga tentava
interpretar o binario como JSON.
"""
from __future__ import annotations

import sys
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_download_devolve_o_binario_com_content_disposition(monkeypatch):
    conteudo_sql = b"INSERT INTO produto VALUES (1, 'teste');"

    async def _obter_fake(job_id: str):
        assert job_id == "job-concluido"
        return {"ok": True, "conteudo": conteudo_sql}

    monkeypatch.setattr("app.main.worker.obter_bytes_resultado", _obter_fake)

    with TestClient(app) as client:
        resposta = client.get("/download/job-concluido")

    assert resposta.status_code == 200
    assert resposta.content == conteudo_sql
    assert "attachment" in resposta.headers["content-disposition"]
    assert "job-concluido" in resposta.headers["content-disposition"]


def test_download_de_job_nao_concluido_devolve_404(monkeypatch):
    async def _obter_fake(job_id: str):
        return {"erro": "resposta_de_erro", "status": 404, "detalhe": "nao encontrado"}

    monkeypatch.setattr("app.main.worker.obter_bytes_resultado", _obter_fake)

    with TestClient(app) as client:
        resposta = client.get("/download/job-que-nao-existe")

    assert resposta.status_code == 404


def test_download_com_worker_fora_do_ar_devolve_502(monkeypatch):
    async def _obter_fake(job_id: str):
        return {"erro": "motor_indisponivel", "detalhe": "worker parado"}

    monkeypatch.setattr("app.main.worker.obter_bytes_resultado", _obter_fake)

    with TestClient(app) as client:
        resposta = client.get("/download/qualquer")

    assert resposta.status_code == 502
