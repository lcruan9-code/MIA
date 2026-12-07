"""Testes para o ordenador topologico de steps de migracao."""
from __future__ import annotations

import pytest

from domain.ordenacao.topologico import (
    CicloDetectadoError,
    DEPENDENCIAS_PADRAO,
    ordenar,
)


def test_grafo_simples_sem_ciclo():
    deps = {
        "cliente":   [],
        "categoria": [],
        "produto":   ["categoria"],
        "receber":   ["cliente"],
    }
    ordem = ordenar(deps)
    assert ordem.index("categoria") < ordem.index("produto")
    assert ordem.index("cliente") < ordem.index("receber")


def test_grafo_com_multiplas_dependencias():
    deps = {
        "unidade":   [],
        "ncm":       [],
        "cest":      ["ncm"],
        "categoria": [],
        "produto":   ["categoria", "ncm", "cest", "unidade"],
    }
    ordem = ordenar(deps)
    for dep in ["categoria", "ncm", "cest", "unidade"]:
        assert ordem.index(dep) < ordem.index("produto")
    assert ordem.index("ncm") < ordem.index("cest")


def test_ciclo_e_detectado():
    deps = {
        "a": ["b"],
        "b": ["c"],
        "c": ["a"],
    }
    with pytest.raises(CicloDetectadoError):
        ordenar(deps)


def test_dependencia_implicita_e_adicionada():
    # "pagar" depende de "fornecedores", mas "fornecedores" nao foi declarada
    deps = {
        "pagar": ["fornecedores"],
    }
    ordem = ordenar(deps)
    assert "fornecedores" in ordem
    assert ordem.index("fornecedores") < ordem.index("pagar")


def test_grafo_vazio():
    assert ordenar({}) == []


def test_grafo_sem_dependencias():
    deps = {"a": [], "b": [], "c": []}
    ordem = ordenar(deps)
    assert set(ordem) == {"a", "b", "c"}


def test_dependencias_padrao_sao_ordenadas():
    # As dependencias canonicas do LC nao devem ter ciclos
    ordem = ordenar(DEPENDENCIAS_PADRAO)
    assert len(ordem) == len(DEPENDENCIAS_PADRAO)
    # produto deve vir apos categoria
    assert ordem.index("categoria") < ordem.index("produto")
    # receber deve vir apos cliente
    assert ordem.index("cliente") < ordem.index("receber")
