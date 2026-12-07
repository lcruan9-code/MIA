"""Testa as ferramentas de banco de origem (agent/app/tools/banco.py).

A chamada real ao worker e' mockada; a leitura do schema Firebird e' testada
com um .fdb fake, que vai falhar na conexao (sem servidor/engine), mas ainda
permite verificar a deteccao de SGBD e o caminho feliz da ferramenta.
"""
from __future__ import annotations

import struct

import sys
from pathlib import Path

import pytest

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import uploads  # noqa: E402
from app.tools import banco  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _staging_isolado(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")


def _criar_fdb_staged(job_id: str, tmp_path: Path) -> Path:
    """Cria um .fdb fake com header Firebird 5.0 e salva no staging."""
    dados = bytearray(128)
    dados[0] = 0x01
    # ODS em offset 18 (uint16 LE, flag 0x8000) e minor em 20 — ver
    # detectar_sgbd._detectar_firebird_por_header.
    struct.pack_into("<H", dados, 18, 13 | 0x8000)
    struct.pack_into("<H", dados, 20, 1)
    return uploads.salvar_arquivo(job_id, "gdoor.fdb", bytes(dados))


@pytest.mark.anyio
async def test_analisar_banco_enviado_detecta_firebird_e_retorna_metadados(tmp_path):
    job_id = "11111111-1111-1111-1111-111111111111"
    _criar_fdb_staged(job_id, tmp_path)

    resultado = await banco.analisar_banco_enviado(job_id)

    assert resultado["arquivo"].endswith(".fdb")
    assert resultado["sgbd_detectado"]["sgbd"] == "firebird"
    assert resultado["sgbd_detectado"]["versao"] == "5.0"
    assert resultado["sgbd_detectado"]["confianca"] == "alta"
    # Sem servidor/engine real, a conexao deve falhar, mas a ferramenta nao quebra
    assert resultado["schema_lido"]["conectado"] is False
    assert "erro_conexao" in resultado["schema_lido"]
    # Deve tentar identificar o sistema mesmo sem schema completo
    assert resultado.get("sistema_candidato") is not None or resultado.get("instrucao")


@pytest.mark.anyio
async def test_analisar_banco_enviado_job_id_inexistente():
    resultado = await banco.analisar_banco_enviado("00000000-0000-0000-0000-000000000000")
    assert resultado["erro"] == "banco_nao_encontrado"


@pytest.mark.anyio
async def test_iniciar_migracao_banco_entidade_invalida_nao_chama_worker(monkeypatch):
    job_id = "22222222-2222-2222-2222-222222222222"
    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)

    resultado = await banco.iniciar_migracao_banco(
        job_id, sistema="gdoor", uf="PA", entidades=["PRODUTO", "NAO_EXISTE"]
    )

    assert resultado["erro"] == "entidades_invalidas"
    assert "NAO_EXISTE" in resultado["entidades_invalidas"]
    assert chamou_worker is False


@pytest.mark.anyio
async def test_iniciar_migracao_banco_regras_execucao_invalidas_nao_chama_worker(monkeypatch, tmp_path):
    job_id = "33333333-3333-3333-3333-333333333333"
    _criar_fdb_staged(job_id, tmp_path)

    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)

    resultado = await banco.iniciar_migracao_banco(
        job_id,
        sistema="gdoor",
        uf="PA",
        entidades=["PRODUTO"],
        regras_execucao={
            "transformacoes": [{"campo": "preco_venda", "expressao": "x << 1"}]
        },
    )

    assert resultado["erro"] == "regras_execucao_invalidas"
    assert chamou_worker is False


@pytest.mark.anyio
async def test_iniciar_migracao_banco_chama_worker_com_regras_validas(monkeypatch, tmp_path):
    job_id = "44444444-4444-4444-4444-444444444444"
    _criar_fdb_staged(job_id, tmp_path)

    payload_recebido = {}

    async def _worker_fake(arquivo_bytes, filename, sistema, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None, pg_versao=""):
        payload_recebido.update({
            "filename": filename,
            "sistema": sistema,
            "uf": uf,
            "regime": regime,
            "tabelas": tabelas,
            "pg_versao": pg_versao,
        })
        return {"jobId": "job-banco-ok", "status": "FILA"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)

    regras = {
        "transformacoes": [{"campo": "preco_venda", "expressao": "preco_custo * 1.30"}],
        "defaults": [{"campo": "preco_custo", "valor": "10.00"}],
    }

    resultado = await banco.iniciar_migracao_banco(
        job_id,
        sistema="gdoor",
        uf="PA",
        entidades=["PRODUTO"],
        regime="NORMAL",
        regras_execucao=regras,
    )

    assert resultado["jobId"] == "job-banco-ok"
    assert payload_recebido["sistema"] == "gdoor"
    assert payload_recebido["uf"] == "PA"
    assert payload_recebido["regime"] == "NORMAL"
    assert payload_recebido["tabelas"] == ["PRODUTO"]
    assert resultado.get("regras_execucao_recebidas") == ["transformacoes", "defaults"]


@pytest.mark.anyio
async def test_iniciar_migracao_banco_banco_nao_encontrado():
    resultado = await banco.iniciar_migracao_banco(
        "00000000-0000-0000-0000-000000000000", sistema="gdoor", uf="PA"
    )
    assert resultado["erro"] == "banco_nao_encontrado"


@pytest.mark.anyio
async def test_iniciar_migracao_banco_propaga_erro_do_worker(monkeypatch, tmp_path):
    job_id = "55555555-5555-5555-5555-555555555555"
    _criar_fdb_staged(job_id, tmp_path)

    async def _worker_fake(*a, **kw):
        return {"erro": "motor_indisponivel", "detalhe": "worker parado"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)

    resultado = await banco.iniciar_migracao_banco(
        job_id, sistema="gdoor", uf="PA", entidades=["PRODUTO"]
    )

    assert resultado["erro"] == "motor_indisponivel"
    assert "regras_execucao_recebidas" not in resultado


@pytest.mark.anyio
async def test_pg_versao_chega_ao_worker_sem_estourar(monkeypatch, tmp_path):
    """Regressao 2026-08-27: pg_versao foi plumbado na funcao errada e a
    migracao morria com `enviar_banco() got an unexpected keyword argument
    'pg_versao'` — 3 tentativas, e o worker nunca chegou a ser chamado."""
    job_id = "55555555-5555-5555-5555-555555555555"
    _criar_fdb_staged(job_id, tmp_path)
    recebido = {}

    async def _worker_fake(**kw):
        recebido.update(kw)
        return {"jobId": "ok"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)

    resultado = await banco.iniciar_migracao_banco(
        job_id, sistema="lcweb", uf="PA", pg_versao="14"
    )

    assert "erro" not in resultado
    assert recebido["pg_versao"] == "14"


@pytest.mark.anyio
async def test_sem_pg_versao_o_worker_recebe_vazio_e_auto_detecta(monkeypatch, tmp_path):
    job_id = "66666666-6666-6666-6666-666666666666"
    _criar_fdb_staged(job_id, tmp_path)
    recebido = {}

    async def _worker_fake(**kw):
        recebido.update(kw)
        return {"jobId": "ok"}

    monkeypatch.setattr(banco.worker, "enviar_banco", _worker_fake)
    await banco.iniciar_migracao_banco(job_id, sistema="lcweb", uf="PA")

    assert recebido["pg_versao"] == ""
