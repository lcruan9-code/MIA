"""Camada 1 do protocolo do orquestrador: coluna que o SQL grava existe no destino?

Vem da skill `orquestrador-migracao` (criterio 5.1), que hoje roda como
`tools/validar_colunas.ps1` do worker — script de linha de comando que alguem
precisa lembrar de rodar. Aqui vira ferramenta da MIA, porque ela ja' tem o
.sql gerado em maos e o `banco_novo.sql` do destino.

Por que essa checagem e' bloqueante: coluna inexistente nao falha na geracao do
dump — falha na hora do import, no cliente, depois que todo mundo deu a
migracao por boa. E' o mesmo padrao do descarte silencioso, so' que mais tarde
e mais caro.

Escopo honesto: isto e' a Camada 1 (estrutura). A Camada 2 do protocolo —
contagem real origem x destino — continua fora, e o motivo esta em
`LIMITE_CAMADA_2` abaixo.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from infrastructure.drivers.catalogo import WORKER_JAVA_LIB

BANCO_NOVO = (
    WORKER_JAVA_LIB.parent
    / "src" / "br" / "com" / "lcsistemas" / "syspdv" / "resource" / "banco_novo.sql"
)

LIMITE_CAMADA_2 = (
    "Contagem origem x destino nao entra aqui. Depois do pg_restore o container "
    "e' derrubado, e para .fdb a MIA teria que reabrir o banco. Enquanto isso, o "
    "sinal disponivel e' o `ignorados` por step (resumo_migracao)."
)

CREATE = re.compile(r"CREATE TABLE `(?P<tabela>\w+)` \((?P<corpo>.*?)\n\)", re.S)
COLUNA_DDL = re.compile(r"^\s*`(?P<coluna>\w+)`\s", re.M)
# INSERT INTO `produto` (`id`,`nome`,...) VALUES  — com ou sem crase.
INSERT = re.compile(
    r"INSERT\s+INTO\s+`?(?P<tabela>\w+)`?\s*\((?P<colunas>[^)]*)\)\s*VALUES", re.I
)
NOME_COLUNA = re.compile(r"`?(\w+)`?")


@lru_cache(maxsize=1)
def schema_do_destino() -> dict[str, frozenset[str]]:
    """tabela -> colunas, lido do banco_novo.sql."""
    if not BANCO_NOVO.exists():
        return {}
    texto = BANCO_NOVO.read_text(encoding="utf-8", errors="ignore")
    return {
        m.group("tabela"): frozenset(COLUNA_DDL.findall(m.group("corpo")))
        for m in CREATE.finditer(texto)
    }


def validar_sql(conteudo: str) -> dict[str, Any]:
    """Confere cada INSERT do dump contra o schema de destino."""
    destino = schema_do_destino()
    if not destino:
        return {
            "erro": "schema_do_destino_indisponivel",
            "detalhe": f"Nao achei {BANCO_NOVO}. Nao da' para validar estrutura.",
        }

    problemas: list[dict[str, Any]] = []
    tabelas_vistas: set[str] = set()

    for achado in INSERT.finditer(conteudo):
        tabela = achado.group("tabela")
        tabelas_vistas.add(tabela)
        colunas = [c for c in NOME_COLUNA.findall(achado.group("colunas")) if c]

        if tabela not in destino:
            problemas.append(
                {
                    "tabela": tabela,
                    "tipo": "estrutura",
                    "erro": f"Tabela `{tabela}` nao existe em banco_novo.sql.",
                    "responsavel": "agente_migracao",
                }
            )
            continue

        faltando = [c for c in colunas if c not in destino[tabela]]
        if faltando:
            problemas.append(
                {
                    "tabela": tabela,
                    "tipo": "estrutura",
                    "colunas_inexistentes": sorted(set(faltando)),
                    "erro": (
                        f"INSERT em `{tabela}` grava coluna que nao existe no destino: "
                        f"{', '.join(sorted(set(faltando)))}."
                    ),
                    "responsavel": "agente_migracao",
                }
            )

    # Erro repetido em milhares de INSERT da mesma tabela vira uma linha so'.
    unicos: dict[str, dict[str, Any]] = {}
    for problema in problemas:
        unicos.setdefault(problema["erro"], problema)

    aprovado = not unicos
    return {
        "camada": "1 - estrutura",
        "aprovado": aprovado,
        "tabelas_no_dump": sorted(tabelas_vistas),
        "problemas": list(unicos.values()),
        "veredito": (
            "Estrutura OK: toda coluna gravada existe em banco_novo.sql."
            if aprovado
            else f"BLOQUEADO: {len(unicos)} problema(s) de estrutura. "
            "Nao apresente a migracao como aprovada — o import vai falhar no cliente."
        ),
        "fora_do_escopo": LIMITE_CAMADA_2,
    }
