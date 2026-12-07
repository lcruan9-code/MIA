"""Ordenador topologico (algoritmo de Kahn) para steps de migracao.

Dado um grafo de dependencias entre entidades de migracao (ex.: produto depende
de categoria, receber depende de cliente), esta funcao devolve a ordem segura de
execucao (dependencias primeiro). Ciclos sao detectados e reportados.

Uso no gerador:
    from domain.ordenacao.topologico import ordenar

    deps = {
        "cliente":   [],
        "categoria": [],
        "produto":   ["categoria"],
        "receber":   ["cliente"],
        "pagar":     [],
    }
    ordem = ordenar(deps)
    # ["categoria", "cliente", "pagar", "produto", "receber"]
"""
from __future__ import annotations

from collections import deque
from typing import Mapping


class CicloDetectadoError(Exception):
    """Lancado quando as dependencias formam um ciclo, o que tornaria a
    migracao impossivel de ordenar sem violar restricoes de FK.
    """


def ordenar(dependencias: Mapping[str, list[str]]) -> list[str]:
    """Ordena as entidades pelo algoritmo de Kahn (BFS topologico).

    Args:
        dependencias: mapa ``{entidade: [dependencias_que_devem_vir_antes]}``.
            Todas as entidades referenciadas como dependencia devem aparecer
            como chave, mesmo que sua lista seja vazia.

    Returns:
        Lista de entidades em ordem topologica (dependencias primeiro).

    Raises:
        CicloDetectadoError: se o grafo tiver ciclo.
    """
    # Garante que toda dependencia referenciada esta no grafo
    grafo: dict[str, list[str]] = {n: list(deps) for n, deps in dependencias.items()}
    for deps in list(grafo.values()):
        for d in deps:
            if d not in grafo:
                grafo[d] = []

    nos = list(grafo)
    # grau de entrada = quantos predessores cada no tem
    grau_entrada: dict[str, int] = {n: 0 for n in nos}
    # sucessores: quem "depende de" cada no
    sucessores: dict[str, list[str]] = {n: [] for n in nos}

    for no, deps in grafo.items():
        for dep in deps:
            grau_entrada[no] += 1
            sucessores[dep].append(no)

    # Fila inicial: nos sem dependencias (grau == 0), ordenados para determinismo
    fila: deque[str] = deque(sorted(n for n, g in grau_entrada.items() if g == 0))
    resultado: list[str] = []

    while fila:
        atual = fila.popleft()
        resultado.append(atual)
        for vizinho in sorted(sucessores[atual]):
            grau_entrada[vizinho] -= 1
            if grau_entrada[vizinho] == 0:
                fila.append(vizinho)

    if len(resultado) != len(nos):
        ciclo = [n for n in nos if grau_entrada[n] > 0]
        raise CicloDetectadoError(
            f"Ciclo de dependencias detectado entre: {ciclo}. "
            "Revise as dependencias de FK — pode haver FK circular ou "
            "dependencia de entidade fora do escopo de migracao."
        )

    return resultado


# ── Constantes: ordem padrao do LC para sistemas bem conhecidos ──────────────
# Entidades que quase sempre aparecem e cujas FK seguem esta hierarquia.
# O gerador usa como fallback quando nao ha schema para inferir as relacoes.
ORDEM_PADRAO_ENTIDADES: list[str] = [
    "unidade",
    "ncm",
    "cest",
    "categoria",
    "produto",
    "cliente",
    "fornecedores",
    "receber",
    "pagar",
    "nfse",
    "nfe",
    "pdv",
]

# Dependencias canonicas entre entidades do LC (baseadas no banco_novo.sql)
DEPENDENCIAS_PADRAO: dict[str, list[str]] = {
    "unidade":     [],
    "ncm":         [],
    "cest":        ["ncm"],
    "categoria":   [],
    "produto":     ["categoria", "ncm", "cest", "unidade"],
    "cliente":     [],
    "fornecedores": [],
    "receber":     ["cliente"],
    "pagar":       ["fornecedores"],
    "nfse":        ["cliente"],
    "nfe":         ["produto", "cliente", "fornecedores"],
    "pdv":         ["produto", "cliente"],
}
