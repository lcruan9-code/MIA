"""Testa a deteccao de SGBD e versao a partir de arquivos de banco."""
from __future__ import annotations

import struct

from pathlib import Path

import pytest

from infrastructure.database import detectar_sgbd


@pytest.fixture
def tmp_fdb(tmp_path: Path) -> Path:
    """Cria um arquivo .fdb fake com header de Firebird 2.5 (ODS 11.2)."""
    caminho = tmp_path / "banco.fdb"
    dados = bytearray(128)
    dados[0] = 0x01  # database page
    # ODS fica em offset 18 (uint16 LE) com o flag 0x8000 do Firebird, e o
    # minor em offset 20. Os offsets 0x55/0x56 usados antes nao eram o ODS:
    # num .fdb real vinham zerados. Corrigido com base de producao 2026-08-26.
    struct.pack_into("<H", dados, 18, 11 | 0x8000)  # ODS major 11
    struct.pack_into("<H", dados, 20, 2)  # ODS minor
    caminho.write_bytes(bytes(dados))
    return caminho


@pytest.fixture
def tmp_mdf(tmp_path: Path) -> Path:
    """Cria um arquivo .mdf fake com magic number do SQL Server."""
    caminho = tmp_path / "banco.mdf"
    caminho.write_bytes(b"\x01\x0f\xcf\xd0\x00\x00\x00\x00")
    return caminho


@pytest.fixture
def tmp_bak(tmp_path: Path) -> Path:
    """Cria um arquivo .bak sem header identificavel (fallback por extensao)."""
    caminho = tmp_path / "backup.bak"
    caminho.write_bytes(b"BACKUP")
    return caminho


def test_detectar_firebird_pelo_header(tmp_fdb: Path):
    info = detectar_sgbd.detectar(tmp_fdb)
    assert info.sgbd == "firebird"
    assert info.versao == "2.5"
    assert info.confianca == "alta"
    assert "ODS 11.2" in info.detalhe


def test_detectar_firebird_5_pelo_header(tmp_path: Path):
    caminho = tmp_path / "gdoor.fdb"
    dados = bytearray(128)
    dados[0] = 0x01
    struct.pack_into("<H", dados, 18, 13 | 0x8000)
    struct.pack_into("<H", dados, 20, 1)
    caminho.write_bytes(bytes(dados))

    info = detectar_sgbd.detectar(caminho)
    assert info.sgbd == "firebird"
    assert info.versao == "5.0"
    assert "Firebird 5.0" in info.detalhe


def test_detectar_sqlserver_pelo_header(tmp_mdf: Path):
    info = detectar_sgbd.detectar(tmp_mdf)
    assert info.sgbd == "sqlserver"
    assert info.confianca == "alta"


def test_detectar_backup_por_extensao(tmp_bak: Path):
    info = detectar_sgbd.detectar(tmp_bak)
    assert info.sgbd == "sqlserver"
    assert info.confianca == "media"


def test_detectar_firebird_backup_por_extensao(tmp_path: Path):
    caminho = tmp_path / "banco.fbk"
    caminho.write_bytes(b"NAO_E_HEADER")

    info = detectar_sgbd.detectar(caminho)
    assert info.sgbd == "firebird"
    assert info.confianca == "media"
    assert "backup" in info.detalhe.lower()


def test_detectar_desconhecido(tmp_path: Path):
    caminho = tmp_path / "banco.xyz"
    caminho.write_bytes(b"conteudo qualquer")

    info = detectar_sgbd.detectar(caminho)
    assert info.sgbd == "desconhecido"
    assert info.confianca == "baixa"


def test_detectar_arquivo_inexistente(tmp_path: Path):
    caminho = tmp_path / "nao_existe.fdb"
    info = detectar_sgbd.detectar(caminho)
    assert info.sgbd == "desconhecido"
    assert info.confianca == "baixa"
    assert "nao encontrado" in info.detalhe.lower()


def test_detecta_postgres_por_magic_pgdmp(tmp_path):
    """Dump custom do pg_dump comeca com 'PGDMP' — vale mais que a extensao,
    porque cliente renomeia .backup para .bak."""
    caminho = tmp_path / "base.bak"
    caminho.write_bytes(b"PGDMP" + b"\x00" * 32)

    info = detectar_sgbd.detectar(caminho)

    assert info.sgbd == "postgres"
    assert info.confianca == "alta"


def test_detecta_postgres_por_extensao_backup(tmp_path):
    caminho = tmp_path / "base.backup"
    caminho.write_bytes(b"\x00" * 32)

    info = detectar_sgbd.detectar(caminho)

    assert info.sgbd == "postgres"
    assert "nao pergunte a versao" in info.detalhe.lower()


def test_le_versao_do_servidor_no_header_custom(tmp_path):
    """A versao esta nos primeiros bytes do dump. Perguntar ao usuario e' rodada
    perdida — foi o que aconteceu em 2026-08-27 (ele respondeu 'nao sei')."""
    caminho = tmp_path / "base.backup"
    caminho.write_bytes(
        b"PGDMP" + b"\x01\x0e\x00" + b"\x00meubanco\x00" + b"14.5" + b"\x00" * 16
    )

    info = detectar_sgbd.detectar(caminho)

    assert info.sgbd == "postgres"
    assert info.versao == "14.5"
    assert "14.5" in info.detalhe


def test_le_versao_de_dump_plain(tmp_path):
    caminho = tmp_path / "base.sql"
    caminho.write_bytes(b"-- Dumped from database version 9.6.6\n-- Dumped by pg_dump\n")

    assert detectar_sgbd.versao_do_dump_postgres(caminho) == "9.6.6"


def test_versao_desconhecida_nao_quebra(tmp_path):
    caminho = tmp_path / "base.backup"
    caminho.write_bytes(b"PGDMP" + b"\x00" * 64)

    info = detectar_sgbd.detectar(caminho)

    assert info.versao == "desconhecida"
    assert "worker tenta de novo" in info.detalhe
