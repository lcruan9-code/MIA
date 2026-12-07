"""Extrai schemas de origem dos Step.java do worker-java.

Este script le os arquivos Java de cada sistema em
worker-java/src/br/com/lcsistemas/syspdv/<sistema>/step/ (e tambem os pacotes
legados gdoor/ e host_hotline/), extrai tabelas e colunas de origem a partir
dos SQLs de SELECT/INSERT, e gera base_conhecimento/<sistema>.json no formato
canonico usado pelo motor de identificacao da MIA.

Uso:
    python scripts/extrair_schema_worker_java.py

Sistemas explicitamente roteados pela FabricaMigracao recebem o SGBD correto;
os demais usam 'firebird' como fallback (comportamento do worker).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


RAIZ = Path(__file__).resolve().parents[1]
WORKER_JAVA = Path(
    r"C:\PROJETOS\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java"
)
DIR_BASE = RAIZ / "base_conhecimento"


# Mapeamento sistema -> SGBD, extraido dos comentarios da FabricaMigracao.
# Sistemas nao listados herdam o fallback Firebird do worker.
SGBD_POR_SISTEMA: dict[str, str] = {
    "prodo": "Firebird",
    "salepro": "Firebird",
    "gdoor": "Firebird",
    "sgbr": "Firebird",
    "conectpdv": "Firebird",
    "gfil": "Firebird",
    "resulth": "Firebird",
    "sief": "Firebird",
    "athenas": "Firebird",
    "acmil": "Firebird",
    "arpa": "PostgreSQL",
    "gestores": "PostgreSQL",
    "lcweb": "PostgreSQL",
    "yzidro": "PostgreSQL",
    "linkpro": "PostgreSQL",
    "trido": "PostgreSQL",
    "digisat": "MySQL",
    "sti3": "MySQL",
    "supermarket": "MySQL",
    "vrsystem": "SQL Server",
    "sicnet": "SQL Server",
    "better": "SQL Server",
    "esystem": "SQL Server",
    "rm": "SQL Server",
    "moderniza": "SQL Server",
    "hiper": "SQL Server",
    "excel": "Excel",
}


def _normalizar_nome(sistema: str) -> str:
    """Nome canonico do sistema (minusculo, sem espacos)."""
    return sistema.lower().strip().replace(" ", "_")


def _remover_comentarios_java(codigo: str) -> str:
    """Remove comentarios de bloco e de linha, mas preserva strings."""
    # Remove comentarios de bloco /* */
    codigo = re.sub(r"/\*.*?\*/", " ", codigo, flags=re.DOTALL)
    # Remove comentarios de linha //
    codigo = re.sub(r"//.*", "", codigo)
    return codigo


def _concatenar_strings_java(codigo: str) -> str:
    """Junta literais de string concatenados com + em Java."""
    # Regex iterativa: enquanto houver "..." + "..." (possivelmente com
    # espacos/quebras de linha entre eles), junta.
    padrao = re.compile(r'"([^"]*)"\s*\+\s*"([^"]*)"')
    while True:
        novo, subs = padrao.subn(r'"\1\2"', codigo)
        if subs == 0:
            break
        codigo = novo
    return codigo


def _extrair_strings(codigo: str) -> list[str]:
    """Retorna todas as strings literais do codigo Java."""
    return re.findall(r'"([^"]*)"', codigo)


def _encontrar_sql_principal(strings: list[str]) -> str:
    """Entre as strings do arquivo, escolhe o SQL de maior tamanho que tem
    SELECT e FROM — geralmente e a query principal do step."""
    candidatos = [
        s for s in strings
        if re.search(r"\bSELECT\b", s, re.IGNORECASE) and re.search(r"\bFROM\b", s, re.IGNORECASE)
    ]
    if not candidatos:
        return ""
    return max(candidatos, key=len)


def _limpar_sql(sql: str) -> str:
    """Normaliza espacos e remove casts/aliases simples do SQL."""
    sql = re.sub(r"\s+", " ", sql)
    # Remove CAST(x AS TIPO) -> x
    sql = re.sub(r"CAST\s*\(\s*([^)]+?)\s+AS\s+[^)]+\)", r"\1", sql, flags=re.IGNORECASE)
    return sql.strip()


def _extrair_tabela_origem(sql: str) -> str | None:
    """Extrai a tabela principal do FROM (ignora JOINs e subqueries simples)."""
    sql = _limpar_sql(sql)
    # Procura FROM tabela [WHERE|JOIN|GROUP|ORDER|LIMIT]
    match = re.search(
        r"\bFROM\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?)\b",
        sql, re.IGNORECASE,
    )
    if match:
        return match.group(1)
    return None


def _extrair_colunas_select(sql: str) -> list[str]:
    """Extrai nomes de colunas da clausula SELECT.

    Remove funcoes agregadas simples e ignora subqueries. Funciona para a
    maioria dos Step.java, onde o SELECT e' uma lista plana de colunas.
    """
    sql = _limpar_sql(sql)
    match = re.search(r"\bSELECT\s+(.*?)\s+\bFROM\b", sql, re.IGNORECASE | re.DOTALL)
    if not match:
        return []

    corpo = match.group(1)
    colunas: list[str] = []
    for parte in corpo.split(","):
        parte = parte.strip()
        if not parte:
            continue
        # Remove alias: "coluna AS alias" ou "coluna alias"
        parte = re.sub(r"\s+AS\s+\S+$", "", parte, flags=re.IGNORECASE)
        parte = re.sub(r"\s+\S+$", "", parte)
        # Remove funcoes: FN(col) -> col
        parte = parte.strip()
        func_match = re.match(r"[A-Za-z_][A-Za-z0-9_]*\s*\(\s*(.*?)\s*\)$", parte)
        if func_match:
            parte = func_match.group(1)
        # Ignora subqueries e expressoes complexas
        if "(" in parte or "SELECT" in parte.upper():
            continue
        nome = parte.strip().split(".")[-1]  # tabela.coluna -> coluna
        if nome:
            colunas.append(nome)
    return colunas


def _extrair_tabela_destino(sql: str) -> str | None:
    """Extrai tabela destino de INSERT INTO lc_sistemas.<tabela>."""
    match = re.search(
        r"INSERT\s+INTO\s+(?:lc_sistemas\.)?([A-Za-z_][A-Za-z0-9_]*)",
        sql, re.IGNORECASE,
    )
    return match.group(1) if match else None


def _entidade_por_tabela_destino(tabela_destino: str) -> str:
    """Mapeia tabela destino para nome canônico da entidade."""
    mapeamento = {
        "produto": "produto",
        "cliente": "cliente",
        "fornecedor": "fornecedor",
        "ncm": "ncm",
        "cest": "cest",
        "categoria": "categoria",
        "subcategoria": "subcategoria",
        "unidade": "unidade",
        "fabricante": "fabricante",
        "grupo_tributacao": "grupo_tributacao",
        "cst": "cst",
        "cfop": "cfop",
    }
    return mapeamento.get(tabela_destino.lower(), tabela_destino.lower())


def _entidade_por_nome_arquivo(nome: str) -> str | None:
    """Infere entidade pelo nome do arquivo Step.java."""
    nome = nome.replace("Step.java", "")
    # Remove prefixo do sistema (ex: ProdoProduto -> Produto)
    for sis in sorted(SGBD_POR_SISTEMA.keys(), key=len, reverse=True):
        if nome.lower().startswith(sis.lower()):
            nome = nome[len(sis):]
            break
    nome = nome.lower()
    mapeamento = {
        "produto": "produto",
        "cliente": "cliente",
        "fornecedor": "fornecedor",
        "ncm": "ncm",
        "cest": "cest",
        "categoria": "categoria",
        "subcategoria": "subcategoria",
        "unidade": "unidade",
        "fabricante": "fabricante",
        "grupotributacao": "grupo_tributacao",
        "cstcfop": "cst_cfop",
        "pagar": "pagar",
        "receber": "receber",
        "ajustegeral": None,
        "ajusteposmigracao": None,
    }
    return mapeamento.get(nome)


def _processar_step(caminho: Path) -> dict[str, Any] | None:
    """Processa um arquivo Step.java e retorna metadados da entidade."""
    codigo = caminho.read_text(encoding="utf-8", errors="ignore")
    codigo = _remover_comentarios_java(codigo)
    codigo = _concatenar_strings_java(codigo)
    strings = _extrair_strings(codigo)

    sql_select = _encontrar_sql_principal(strings)
    if not sql_select:
        return None

    tabela_origem = _extrair_tabela_origem(sql_select)
    colunas = _extrair_colunas_select(sql_select)

    # Tenta achar INSERT para tabela destino
    tabela_destino = None
    for s in strings:
        if "INSERT INTO" in s.upper():
            tabela_destino = _extrair_tabela_destino(s)
            if tabela_destino:
                break

    entidade = _entidade_por_nome_arquivo(caminho.name)
    if entidade is None:
        return None

    return {
        "arquivo": caminho.name,
        "entidade": entidade,
        "origem_tabela": tabela_origem,
        "destino_tabela": tabela_destino,
        "colunas": colunas,
        "sql_select": sql_select,
    }


def _listar_sistemas() -> dict[str, Path]:
    """Descobre sistemas no worker-java."""
    sistemas: dict[str, Path] = {}
    base_syspdv = WORKER_JAVA / "src" / "br" / "com" / "lcsistemas" / "syspdv"
    if base_syspdv.exists():
        for diretorio in sorted(base_syspdv.iterdir()):
            if not diretorio.is_dir():
                continue
            step_dir = diretorio / "step"
            if step_dir.exists() and any(step_dir.glob("*Step.java")):
                sistemas[_normalizar_nome(diretorio.name)] = step_dir

    # Sistemas fora do pacote syspdv (legados/vivos)
    for nome, caminho in [
        ("gdoor", WORKER_JAVA / "src" / "br" / "com" / "lcsistemas" / "gdoor" / "step"),
        ("host", WORKER_JAVA / "src" / "br" / "com" / "lcsistemas" / "host_hotline" / "step"),
    ]:
        if caminho.exists() and any(caminho.glob("*Step.java")):
            sistemas[nome] = caminho

    return sistemas


def _montar_dicionario(sistema: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Monta o JSON canônico de base_conhecimento/<sistema>.json."""
    entidades: dict[str, Any] = {}
    tabelas_origem: set[str] = set()

    for step in steps:
        entidade = step["entidade"]
        tabela = step.get("origem_tabela") or ""
        if tabela:
            tabelas_origem.add(tabela.upper())

        campos: dict[str, Any] = {}
        for col in step.get("colunas", []):
            nome_campo = col.lower()
            campos[nome_campo] = {
                "origem": f"{tabela}.{col}" if tabela else col,
                "sinonimos": [col.upper()],
                "tipo": "texto",
            }

        entidades[entidade] = {
            "origem_tabela": tabela,
            "destino_tabela": f"lc_sistemas.{entidade}",
            "campos": campos,
        }

    return {
        "sistema": sistema,
        "nome_completo": sistema.upper(),
        "fonte": f"extraido automaticamente de {WORKER_JAVA.name}/src/br/com/lcsistemas/.../{sistema}/step/",
        "papel": "bootstrap_automatico",
        "origem": {
            "sgbd": SGBD_POR_SISTEMA.get(sistema, "Firebird"),
            "tabelas": sorted(tabelas_origem),
        },
        "entidades": entidades,
    }


def main() -> int:
    if not WORKER_JAVA.exists():
        print(f"Worker-java nao encontrado em: {WORKER_JAVA}", file=sys.stderr)
        return 1

    DIR_BASE.mkdir(parents=True, exist_ok=True)
    sistemas = _listar_sistemas()
    print(f"Sistemas encontrados: {len(sistemas)}")

    for sistema, step_dir in sorted(sistemas.items()):
        steps: list[dict[str, Any]] = []
        for caminho in sorted(step_dir.glob("*Step.java")):
            try:
                dados = _processar_step(caminho)
                if dados:
                    steps.append(dados)
            except Exception as erro:
                print(f"  [aviso] {sistema}/{caminho.name}: {erro}")

        if not steps:
            print(f"  {sistema}: nenhum step processado")
            continue

        dicionario = _montar_dicionario(sistema, steps)
        destino = DIR_BASE / f"{sistema}.json"
        destino.write_text(
            json.dumps(dicionario, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"  {sistema}: {len(steps)} steps -> {destino.name}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
