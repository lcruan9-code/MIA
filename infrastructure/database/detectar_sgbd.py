"""Detecta qual SGBD e versao um arquivo de banco de origem representa.

A MIA precisa identificar o banco antes mesmo de conectar, para escolher o
driver certo e o catalogo de schemas conhecidos.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import struct
from pathlib import Path


@dataclass(frozen=True)
class InfoSGBD:
    sgbd: str
    versao: str
    confianca: str  # 'alta', 'media', 'baixa'
    detalhe: str


# Extensoes tipicas de arquivo de banco de dados (nao dump SQL puro).
EXTENSOES: dict[str, str] = {
    ".fdb": "firebird",
    ".fbk": "firebird_backup",
    ".gdb": "firebird_legacy",
    ".sql": "dump_sql",
    ".bak": "sqlserver_backup",
    ".mdf": "sqlserver_data",
    ".ldf": "sqlserver_log",
    ".backup": "postgres_backup",
    ".dump": "postgres_backup",
    ".zip": "dump_compactado",
}


def _ler_primeiros_bytes(caminho: Path, quantidade: int = 256) -> bytes:
    """Le os primeiros N bytes de um arquivo de forma segura."""
    try:
        with caminho.open("rb") as arquivo:
            return arquivo.read(quantidade)
    except (OSError, PermissionError):
        return b""


def _detectar_por_extensao(caminho: Path) -> InfoSGBD | None:
    ext = caminho.suffix.lower()
    if ext in EXTENSOES:
        sgbd = EXTENSOES[ext]
        if sgbd == "firebird":
            return InfoSGBD(
                sgbd="firebird",
                versao="desconhecida",
                confianca="media",
                detalhe=f"Extensao {ext} indica Firebird.",
            )
        if sgbd == "firebird_backup":
            return InfoSGBD(
                sgbd="firebird",
                versao="desconhecida",
                confianca="media",
                detalhe=f"Extensao {ext} indica backup Firebird.",
            )
        if sgbd == "postgres_backup":
            return InfoSGBD(
                sgbd="postgres",
                versao="desconhecida",
                confianca="media",
                detalhe=(
                    f"Extensao {ext} indica backup PostgreSQL. O worker detecta a "
                    "versao do servidor no header do arquivo e escolhe a imagem "
                    "Docker sozinho — nao pergunte a versao ao usuario."
                ),
            )
        if sgbd == "sqlserver_backup":
            return InfoSGBD(
                sgbd="sqlserver",
                versao="desconhecida",
                confianca="media",
                detalhe=f"Extensao {ext} indica backup SQL Server.",
            )
        return InfoSGBD(
            sgbd=sgbd,
            versao="desconhecida",
            confianca="media",
            detalhe=f"Extensao {ext} indica possivel SGBD.",
        )
    return None


def _detectar_firebird_por_header(caminho: Path) -> InfoSGBD | None:
    """Extrai ODS version do header page de um .fdb Firebird.

    Layout real do header page (struct Ods::header_page):
    - offset 0  : page type (0x01 para database page)
    - offset 16 : hdr_page_size   (uint16 little-endian)
    - offset 18 : hdr_ods_version (uint16 LE) — o bit 0x8000 e' flag, nao versao
    - offset 20 : hdr_ods_minor   (uint16 LE)

    Os offsets 0x55/0x56 usados antes NAO sao o ODS: num .fdb real de Firebird
    3.0 (ODS 12.3) eles vinham zerados, o detector devolvia "ODS 0.0 / nao
    mapeado" e a MIA ficava sem saber qual engine subir. Achado com .fdb de
    producao de 157 MB em 2026-08-26.

    ODS major conhecidos:
    - 11 -> Firebird 2.x (2.1=11.1, 2.5=11.2)
    - 12 -> Firebird 3.0
    - 13 -> Firebird 4.0
    - 13.1 -> Firebird 5.0
    """
    dados = _ler_primeiros_bytes(caminho, 128)
    if len(dados) < 24:
        return None

    page_type = dados[0]
    if page_type != 0x01:
        return None

    # 0x8000 e' ODS_FIREBIRD_FLAG: marca que o arquivo e' Firebird (nao
    # InterBase). Sem mascarar, ODS 12 vira 32780 e nada casa no mapeamento.
    ods_major = struct.unpack_from("<H", dados, 18)[0] & 0x7FFF
    ods_minor = struct.unpack_from("<H", dados, 20)[0]

    mapeamento = {
        (11, 0): ("2.0", "Firebird 2.0"),
        (11, 1): ("2.1", "Firebird 2.1"),
        (11, 2): ("2.5", "Firebird 2.5"),
        (12, 0): ("3.0", "Firebird 3.0"),
        (13, 0): ("4.0", "Firebird 4.0"),
        (13, 1): ("5.0", "Firebird 5.0"),
    }

    versao, detalhe = mapeamento.get((ods_major, ods_minor), (None, None))
    if versao is None:
        # Minor novo dentro de um major conhecido (ex: 12.3 do FB 3.0.x) nao
        # pode virar "desconhecida": o major ja diz qual engine subir.
        por_major = {11: ("2.5", "Firebird 2.x"), 12: ("3.0", "Firebird 3.0"),
                     13: ("4.0", "Firebird 4.0")}
        versao, detalhe = por_major.get(
            ods_major, ("desconhecida", "Firebird (ODS nao mapeado)")
        )
        detalhe = f"{detalhe} (ODS {ods_major}.{ods_minor}, minor nao catalogado)"
    return InfoSGBD(
        sgbd="firebird",
        versao=versao,
        confianca="alta",
        detalhe=f"{detalhe} (ODS {ods_major}.{ods_minor}).",
    )


def _detectar_sqlserver_por_header(caminho: Path) -> InfoSGBD | None:
    """Detecta MDF pelo magic number 0x01 0x0F 0xCF 0xD0 no inicio."""
    dados = _ler_primeiros_bytes(caminho, 8)
    if len(dados) >= 4 and dados[:4] == b"\x01\x0f\xcf\xd0":
        return InfoSGBD(
            sgbd="sqlserver",
            versao="desconhecida",
            confianca="alta",
            detalhe="Magic number de arquivo de dados SQL Server (.mdf).",
        )
    return None


# "Dumped from database version 9.6.6" — cabecalho de dump plain (-Fp).
_VERSAO_EM_TEXTO = re.compile(
    r"database version[^0-9]*(\d{1,2}\.\d{1,2}(?:\.\d{1,3})?)", re.IGNORECASE
)
# String ASCII que e' EXATAMENTE uma versao — no custom (-Fc) ela vem solta no
# header, logo depois do nome do banco.
_VERSAO_PURA = re.compile(r"^\d{1,2}\.\d{1,2}(?:\.\d{1,3})?$")
_RUN_ASCII = re.compile(rb"[ -~]{3,}")


def versao_do_dump_postgres(caminho: Path) -> str | None:
    """Le a versao do servidor que gerou o backup, do proprio arquivo.

    Porta do `DetectorPostgres.detectarVersao()` do worker (mesma ordem de
    tentativas), para a MIA CONTAR a versao ao usuario em vez de PERGUNTAR.
    Perguntar era pior que inutil: em 2026-08-27 ela ofereceu 6 cartoes de
    versao, o usuario respondeu "nao sei", e a informacao estava nos primeiros
    bytes do arquivo o tempo todo. O worker ja detecta sozinho quando pgVersao
    vai vazio — isto aqui existe so' para a MIA saber o que vai acontecer.
    """
    dados = _ler_primeiros_bytes(caminho, 8192)
    if not dados:
        return None
    texto = dados.decode("latin-1", errors="ignore")

    if (achado := _VERSAO_EM_TEXTO.search(texto)) is not None:
        return achado.group(1)

    if dados.startswith(b"PGDMP"):
        for run in _RUN_ASCII.findall(dados[5:]):
            candidato = run.decode("ascii")
            if _VERSAO_PURA.match(candidato):
                return candidato

    # Ultimo recurso: primeiro maj.min com major plausivel de PostgreSQL.
    for bruto in re.finditer(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{1,3}))?", texto):
        if 8 <= int(bruto.group(1)) <= 30:
            return bruto.group(0)
    return None


def _detectar_postgres_por_header(caminho: Path) -> InfoSGBD | None:
    """Dump custom do pg_dump comeca com o magic 'PGDMP'.

    Vale mais que a extensao: cliente renomeia .backup para .bak o tempo todo,
    e ai o detector por extensao mandaria a MIA tratar como SQL Server.
    """
    dados = _ler_primeiros_bytes(caminho, 8)
    if not dados.startswith(b"PGDMP"):
        return None
    versao = versao_do_dump_postgres(caminho)
    return InfoSGBD(
        sgbd="postgres",
        versao=versao or "desconhecida",
        confianca="alta",
        detalhe=(
            "Magic 'PGDMP': dump custom do pg_dump, restaurado via pg_restore "
            "em container Docker pelo worker. "
            + (
                f"Servidor de origem: PostgreSQL {versao} (lido do header). "
                "NAO pergunte a versao ao usuario."
                if versao
                else "Nao consegui ler a versao no header; o worker tenta de novo "
                "sozinho no finalize."
            )
        ),
    )


def detectar(caminho: Path) -> InfoSGBD:
    """Detecta SGBD e versao a partir do arquivo de banco.

    Retorna InfoSGBD com a melhor inferencia possivel. Nunca levanta excecao;
    se nao conseguir identificar, retorna 'desconhecido'.
    """
    if not caminho.exists():
        return InfoSGBD(
            sgbd="desconhecido",
            versao="",
            confianca="baixa",
            detalhe="Arquivo nao encontrado.",
        )

    # Tenta detectar por header (mais confiavel)
    if (fb := _detectar_firebird_por_header(caminho)) is not None:
        return fb
    if (mssql := _detectar_sqlserver_por_header(caminho)) is not None:
        return mssql
    if (pg := _detectar_postgres_por_header(caminho)) is not None:
        return pg

    # Fallback por extensao
    if (ext := _detectar_por_extensao(caminho)) is not None:
        return ext

    # Dump SQL puro nao tem header identificavel; extensao .sql ja foi tratada
    return InfoSGBD(
        sgbd="desconhecido",
        versao="",
        confianca="baixa",
        detalhe="Nao foi possivel identificar o SGBD pelo header ou extensao.",
    )
