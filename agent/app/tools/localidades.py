"""Estados e cidades do destino, para a MIA perguntar com lista fechada.

Por que e' obrigatorio: a tabela `cliente` do LC tem id_cidade, id_estado,
id_cidade2 e id_estado2. Sem cidade/UF confirmados, o worker cai no default e
grava 0 nesses campos — bug real de 2026-08-26 (Belem/PA). Perguntar em texto
livre nao resolve: "Sao Paulo", "S. Paulo" e "SAO PAULO" nao resolvem para o
mesmo id. Por isso a MIA oferece a lista, o usuario escolhe, e o id vai fechado.

A fonte e' o `banco_novo.sql` do worker — o mesmo arquivo que popula o destino.
Ler dali garante que o id existe do outro lado.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from infrastructure.drivers.catalogo import WORKER_JAVA_LIB

BANCO_NOVO = (
    WORKER_JAVA_LIB.parent
    / "src" / "br" / "com" / "lcsistemas" / "syspdv" / "resource" / "banco_novo.sql"
)

_TUPLA = re.compile(r"\(([^()]*)\)")


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    ).upper().strip()


def _valores(linha: str) -> list[list[str]]:
    """Quebra o VALUES de um INSERT em listas de campos, ja sem aspas."""
    corpo = linha.split("VALUES", 1)[-1]
    saida = []
    for bruto in _TUPLA.findall(corpo):
        campos = [c.strip().strip("'").replace("\\'", "'") for c in bruto.split(",")]
        saida.append(campos)
    return saida


@lru_cache(maxsize=1)
def _carregar() -> tuple[list[dict], list[dict]]:
    """Le os INSERT de estados/cidades do banco_novo.sql.

    O dump quebra o statement em varias linhas: o cabecalho com VALUES fica
    numa linha e as tuplas nas seguintes, ate o `;`. Parser que olha so' a
    linha do INSERT nao acha nada — foi o que aconteceu na primeira versao.
    """
    if not BANCO_NOVO.exists():
        return [], []

    estados: list[dict] = []
    cidades: list[dict] = []
    alvo: str | None = None

    with BANCO_NOVO.open(encoding="utf-8", errors="ignore") as arquivo:
        for linha in arquivo:
            if "INSERT INTO `estados`" in linha:
                alvo = "estados"
            elif "INSERT INTO `cidades`" in linha:
                alvo = "cidades"
            elif alvo is None:
                continue

            for campos in _valores(linha):
                if len(campos) < 4:
                    continue
                if alvo == "estados":
                    # (id, iduf, uf, nome, ...)
                    estados.append(
                        {"id": campos[0], "iduf": campos[1], "uf": campos[2], "nome": campos[3]}
                    )
                else:
                    # (id, codigocidade, iduf, nome)
                    cidades.append(
                        {"id": campos[0], "codigo_ibge": campos[1],
                         "iduf": campos[2], "nome": campos[3]}
                    )

            if linha.rstrip().endswith(";"):
                alvo = None

    return estados, cidades


async def listar_estados() -> dict[str, Any]:
    """Todos os estados do destino, para montar a lista de escolha."""
    estados, _ = _carregar()
    if not estados:
        return {
            "erro": "banco_novo_nao_encontrado",
            "detalhe": f"Nao achei {BANCO_NOVO}. Peca a UF ao usuario por escrito.",
        }
    return {
        "total": len(estados),
        "estados": [{"uf": e["uf"], "nome": e["nome"], "iduf": e["iduf"]} for e in estados],
        "como_usar": (
            "Ofereca como cartoes (mia-opcoes). Depois chame buscar_cidades com a UF "
            "escolhida — nunca peca o nome da cidade em texto livre, porque 'Sao Paulo' "
            "e 'S. Paulo' nao resolvem para o mesmo id."
        ),
    }


async def buscar_cidades(uf: str, filtro: str = "", limite: int = 40) -> dict[str, Any]:
    """Cidades de uma UF. `filtro` reduz a lista quando o estado tem centenas.

    `limite` default 40 e' para o CHAT: lista longa em texto vira ruido e estoura
    o limite de resposta de ferramenta. O combobox do front chama com limite
    alto, porque quem filtra ali e' o navegador e nao custa token.
    """
    estados, cidades = _carregar()
    if not estados:
        return {"erro": "banco_novo_nao_encontrado", "detalhe": f"Nao achei {BANCO_NOVO}."}

    alvo = _sem_acento(uf)
    achado = next((e for e in estados if _sem_acento(e["uf"]) == alvo), None)
    if achado is None:
        return {
            "erro": "uf_desconhecida",
            "detalhe": f"'{uf}' nao esta no destino.",
            "ufs_validas": sorted(e["uf"] for e in estados),
        }

    do_estado = [c for c in cidades if c["iduf"] == achado["iduf"]]
    if filtro:
        pedaco = _sem_acento(filtro)
        do_estado = [c for c in do_estado if pedaco in _sem_acento(c["nome"])]

    # Lista longa vira ruido no chat e estoura o limite da resposta.
    cortou = len(do_estado) > limite
    return {
        "uf": achado["uf"],
        "iduf": achado["iduf"],
        "id_estado": achado["id"],
        "total_no_estado": len([c for c in cidades if c["iduf"] == achado["iduf"]]),
        "cidades": [
            {"id_cidade": c["id"], "nome": c["nome"], "codigo_ibge": c["codigo_ibge"]}
            for c in do_estado[:limite]
        ],
        "aviso": (
            f"Mostrando {limite}. Peca ao usuario as primeiras letras da cidade e chame de "
            "novo com `filtro`."
            if cortou else None
        ),
    }
