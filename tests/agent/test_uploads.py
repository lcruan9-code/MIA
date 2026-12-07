import sys
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import pytest  # noqa: E402

from app import uploads  # noqa: E402


def test_e_planilha_reconhece_xlsx_e_xls():
    assert uploads.e_planilha("arquivo.xlsx") is True
    assert uploads.e_planilha("arquivo.xls") is True
    assert uploads.e_planilha("ARQUIVO.XLSX") is True  # case-insensitive


def test_e_planilha_rejeita_outras_extensoes():
    assert uploads.e_planilha("banco.fdb") is False
    assert uploads.e_planilha("backup.fbk") is False


def test_salvar_e_localizar_planilha(monkeypatch, tmp_path):
    # Arrange: isola o diretorio de staging num tmp_path. job_id precisa ser
    # um UUID valido (formato exigido desde a correcao de path traversal).
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")
    job_id = "11111111-1111-1111-1111-111111111111"

    # Act
    caminho_salvo = uploads.salvar_planilha(job_id, "produtos.xlsx", b"conteudo falso")

    # Assert
    assert caminho_salvo.exists()
    assert caminho_salvo.read_bytes() == b"conteudo falso"
    assert uploads.localizar_planilha(job_id) == caminho_salvo


def test_localizar_planilha_inexistente_devolve_none(monkeypatch, tmp_path):
    # UUID valido, mas nenhum arquivo staged com esse id
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")
    assert uploads.localizar_planilha("22222222-2222-2222-2222-222222222222") is None


def test_localizar_planilha_antes_de_qualquer_upload_devolve_none(monkeypatch, tmp_path):
    # Diretorio nem existe ainda; UUID valido, so' nao ha arquivo nenhum
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "nunca-criado")
    assert uploads.localizar_planilha("33333333-3333-3333-3333-333333333333") is None


def test_localizar_planilha_com_path_traversal_falha_alto_em_vez_de_escapar_do_diretorio(monkeypatch, tmp_path):
    # Achado de code review: job_id vem de uma chamada de ferramenta do LLM.
    # Sem validacao, isso escaparia de DIR_UPLOADS e leria qualquer arquivo do disco.
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")

    with pytest.raises(uploads.JobIdInvalido):
        uploads.localizar_planilha("../../../../Users/alguem/Documents/planilha")


def test_salvar_planilha_com_job_id_invalido_falha_alto(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")

    with pytest.raises(uploads.JobIdInvalido):
        uploads.salvar_planilha("nao-e-um-uuid", "arquivo.xlsx", b"conteudo")


def test_job_id_valido_no_formato_uuid_funciona_normalmente(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")
    job_id = "550e8400-e29b-41d4-a716-446655440000"

    caminho = uploads.salvar_planilha(job_id, "arquivo.xlsx", b"conteudo")

    assert caminho.exists()
    assert uploads.localizar_planilha(job_id) == caminho


def test_backup_postgres_e_banco():
    """Regressao 2026-08-27: `.backup` era recusado no chat mesmo com o worker
    sabendo restaurar via pg_restore."""
    assert uploads.e_banco("Base.backup") is True
    assert uploads.e_banco("Base.dump") is True
    assert uploads.e_banco("Base.BACKUP") is True


def test_extensoes_do_worker_todas_aceitas():
    for nome in ("a.fdb", "a.fbk", "a.gdb", "a.bak", "a.mdf", "a.ldf",
                 "a.backup", "a.dump", "a.sql", "a.zip"):
        assert uploads.e_banco(nome) is True, nome


def test_arquivo_sem_extensao_nao_e_banco_nem_planilha():
    assert uploads.e_banco("dump_sem_extensao") is False
    assert uploads.e_planilha("dump_sem_extensao") is False
