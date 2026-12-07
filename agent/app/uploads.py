"""Staging local de arquivos que NAO vao direto pro worker.

O worker so entende arquivo de banco (.fdb/.fbk/.mdf) — uma planilha Excel
precisa passar pelo motor heuristico da MIA primeiro (ler colunas, propor
mapeamento, confirmar com o usuario) antes de virar o JSON que
`worker.LeitorPlanilha` espera. Ate isso acontecer, o arquivo fica aqui, nao
no worker.

Staging em memoria de processo (dict), nao em banco: e' fase de testes, um
restart da MIA perde os uploads pendentes — aceitavel por enquanto, e
documentado, nao escondido.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from . import config

DIR_UPLOADS = config.RAIZ / "agent" / "uploads"
EXTENSOES_PLANILHA = (".xlsx", ".xls")
# Documento de apoio: ficha/print de um registro real, que a MIA usa para
# descobrir qual coluna e' qual pelo VALOR. Nao e' banco nem planilha.
EXTENSOES_DOCUMENTO = (".pdf", ".png", ".jpg", ".jpeg", ".webp")
# Bancos de origem que o worker sabe abrir sozinho — ficam staged aqui ate o
# usuario dizer DE QUAL SISTEMA vieram e QUAIS entidades migrar.
# Espelha `accitaExtensoes()` do portal (portal/src/lib/catalogoSistemas.ts):
# Firebird .fdb/.fbk/.gdb, SQL Server .bak/.mdf/.ldf, PostgreSQL .backup/.dump,
# dump MySQL/SQL puro .sql e o .zip do Digisat. Ficar so' com o conjunto
# Firebird+SQLServer barrava sistema JA mapeado no worker: em 2026-08-27 um
# .backup de origem PostgreSQL (Link PRO e cia) foi recusado no chat com
# ".backup nao e' suportado", mesmo o worker sabendo restaurar via pg_restore.
EXTENSOES_BANCO = (
    ".fdb", ".fbk", ".gdb",
    ".bak", ".mdf", ".ldf",
    ".backup", ".dump",
    ".sql", ".zip",
)


class JobIdInvalido(ValueError):
    """job_id fora do formato UUID — nunca vira caminho de arquivo.

    Achado de code review: job_id chega ate localizar_planilha() vindo direto
    de uma chamada de ferramenta do LLM (registry.py). Sem essa validacao,
    um job_id tipo '..\\..\\Users\\alguem\\Documents\\planilha' escaparia de
    DIR_UPLOADS via path traversal e leria qualquer .xlsx acessivel no disco.
    """


def _validar_job_id(job_id: str) -> str:
    try:
        return str(uuid.UUID(job_id))
    except (ValueError, AttributeError, TypeError):
        raise JobIdInvalido(f"job_id invalido (precisa ser um UUID): {job_id!r}") from None


def e_planilha(filename: str) -> bool:
    return Path(filename).suffix.lower() in EXTENSOES_PLANILHA


def salvar_planilha(job_id: str, filename: str, conteudo: bytes) -> Path:
    job_id = _validar_job_id(job_id)
    DIR_UPLOADS.mkdir(parents=True, exist_ok=True)
    extensao = Path(filename).suffix.lower()
    caminho = DIR_UPLOADS / f"{job_id}{extensao}"
    caminho.write_bytes(conteudo)
    return caminho


def e_documento(filename: str) -> bool:
    return Path(filename).suffix.lower() in EXTENSOES_DOCUMENTO


def e_banco(filename: str) -> bool:
    return Path(filename).suffix.lower() in EXTENSOES_BANCO


def salvar_arquivo(job_id: str, filename: str, conteudo: bytes) -> Path:
    """Staging generico (planilha ou banco), preservando a extensao original."""
    job_id = _validar_job_id(job_id)
    DIR_UPLOADS.mkdir(parents=True, exist_ok=True)
    caminho = DIR_UPLOADS / f"{job_id}{Path(filename).suffix.lower()}"
    caminho.write_bytes(conteudo)
    return caminho


def _localizar(job_id: str, extensoes: tuple[str, ...]) -> Path | None:
    job_id = _validar_job_id(job_id)
    if not DIR_UPLOADS.exists():
        return None
    for extensao in extensoes:
        candidato = DIR_UPLOADS / f"{job_id}{extensao}"
        if candidato.exists():
            return candidato
    return None


def localizar_documento(job_id: str) -> Path | None:
    """Acha a ficha/print staged pelo job_id."""
    return _localizar(job_id, EXTENSOES_DOCUMENTO)


def localizar_banco(job_id: str) -> Path | None:
    """Acha o banco staged pelo job_id."""
    return _localizar(job_id, EXTENSOES_BANCO)


def localizar_planilha(job_id: str) -> Path | None:
    """Acha o arquivo staged pelo job_id, testando as extensoes suportadas.

    Devolve None (nao levanta) para job_id no formato certo mas nao
    encontrado — so' formato invalido levanta JobIdInvalido, que quem chama
    (agent/app/tools/planilha.py) converte em erro estruturado pro chat.
    """
    job_id = _validar_job_id(job_id)
    if not DIR_UPLOADS.exists():
        return None
    for extensao in EXTENSOES_PLANILHA:
        candidato = DIR_UPLOADS / f"{job_id}{extensao}"
        if candidato.exists():
            return candidato
    return None
