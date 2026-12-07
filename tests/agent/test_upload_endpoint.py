"""Teste de integracao do endpoint /upload — confirma o fix do bug real
visto no chat: subir um .xlsx nao pode mais tentar abrir Firebird.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app import uploads  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _staging_isolado(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")


def _bytes_xlsx() -> bytes:
    workbook = Workbook()
    workbook.active.append(["Codigo", "Descricao"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_upload_de_xlsx_nao_encaminha_para_o_worker(monkeypatch):
    """Este e' o teste que trava o bug real: se alguem reintroduzir o forward
    cego pro worker.processar_migracao para arquivos Excel, este teste falha."""
    chamou_worker = False

    async def _processar_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "nao-deveria-chegar-aqui"}

    monkeypatch.setattr("app.main.worker.processar_migracao", _processar_fake)

    with TestClient(app) as client:
        resposta = client.post(
            "/upload",
            files={"arquivo": ("PROD-ITENS.xlsx", _bytes_xlsx(), "application/octet-stream")},
        )

    corpo = resposta.json()
    assert resposta.status_code == 200
    assert corpo["tipoArquivo"] == "planilha"
    assert corpo["status"] == "aguardando_mapeamento"
    assert "jobId" in corpo
    assert chamou_worker is False  # o ponto central do teste


def test_upload_de_xlsx_fica_staged_e_legivel_pela_ferramenta_de_planilha(monkeypatch):
    monkeypatch.setattr("app.main.worker.processar_migracao", lambda *a, **kw: None)

    with TestClient(app) as client:
        resposta = client.post(
            "/upload",
            files={"arquivo": ("produtos.xlsx", _bytes_xlsx(), "application/octet-stream")},
        )

    job_id = resposta.json()["jobId"]
    caminho = uploads.localizar_planilha(job_id)
    assert caminho is not None
    assert caminho.exists()


def test_upload_de_fdb_tambem_fica_staged_e_nao_vai_direto_pro_worker(monkeypatch):
    """Mudanca deliberada (2026-08-26): banco TAMBEM fica staged. O worker sabe
    ler o banco, mas nao adivinha de qual SISTEMA ele veio nem QUAIS entidades
    migrar — a MIA pergunta antes. Sem isso, migrava tudo, possivelmente com os
    Steps do sistema errado."""
    chamou_worker = False

    async def _enviar_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "nao-deveria-chegar-aqui"}

    monkeypatch.setattr("app.main.worker.processar_migracao", _enviar_fake)

    with TestClient(app) as client:
        resposta = client.post(
            "/upload",
            files={"arquivo": ("banco.fdb", b"bytes falsos de banco", "application/octet-stream")},
        )

    corpo = resposta.json()
    assert resposta.status_code == 200
    assert corpo["tipoArquivo"] == "banco"
    assert corpo["status"] == "aguardando_sistema_e_entidades"
    assert chamou_worker is False
