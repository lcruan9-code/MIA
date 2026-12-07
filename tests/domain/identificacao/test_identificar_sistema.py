"""Testa o motor de identificacao de sistema a partir do schema."""
from __future__ import annotations

from pathlib import Path

import pytest

from domain.identificacao.identificar_sistema import (
    classificar,
    identificar,
)


def _schema_gdoor_minimo() -> dict:
    return {
        "tabelas": [
            {
                "nome": "ESTOQUE",
                "colunas": [
                    {"nome": "CODIGO"},
                    {"nome": "BARRAS"},
                    {"nome": "DESCRICAO"},
                    {"nome": "COD_NCM"},
                    {"nome": "GRUPO"},
                    {"nome": "UND"},
                    {"nome": "QTD"},
                    {"nome": "PRECO_VENDA"},
                    {"nome": "PRECO_CUSTO"},
                    {"nome": "CUSTO_MEDIO"},
                    {"nome": "PRECO_ATACADO"},
                    {"nome": "ST"},
                    {"nome": "SITUACAO"},
                ],
            },
            {"nome": "FORNECEDOR", "colunas": [{"nome": "NOME"}, {"nome": "CNPJ_CNPF"}]},
            {"nome": "CLIENTE", "colunas": [{"nome": "NOME"}, {"nome": "CNPJ_CNPF"}]},
            {"nome": "PAGAR", "colunas": []},
            {"nome": "RECEBER", "colunas": []},
            {"nome": "CEST", "colunas": [{"nome": "CODIGO"}]},
        ]
    }


def _schema_host_minimo() -> dict:
    return {
        "tabelas": [
            {"nome": "PRODUTOS", "colunas": [{"nome": "ncm"}, {"nome": "cest"}, {"nome": "unidade_comecial"}]},
            {"nome": "PRODUTOS_GRUPO", "colunas": [{"nome": "grupo"}]},
            {"nome": "PRODUTOS_MARCA", "colunas": [{"nome": "marca"}]},
            {"nome": "PRODUTOS_SUBGRUPO", "colunas": []},
            {"nome": "FORNECEDOR", "colunas": []},
            {"nome": "CLIENTES", "colunas": []},
            {"nome": "CONTAS_PAGAR", "colunas": []},
            {"nome": "CONTAS_RECEBER", "colunas": []},
        ]
    }


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[3] / "base_conhecimento" / "gdoor.json").exists(),
    reason="base_conhecimento/gdoor.json nao encontrado",
)
def test_identificar_gdoor_a_partir_do_schema_minimo():
    candidatos = identificar(_schema_gdoor_minimo())
    assert len(candidatos) > 0
    melhor = candidatos[0]
    assert melhor.sistema == "gdoor"
    # Schema minimo nao chega a auto_aceito, mas GDOOR deve ser o candidato
    # mais forte e estar no intervalo de revisao humana.
    assert melhor.score >= 0.50
    assert classificar(melhor.score) in ("auto_aceito", "revisao_humana")
    assert "ESTOQUE" in melhor.tabelas_encontradas
    assert "CEST" in melhor.tabelas_encontradas


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[3] / "base_conhecimento" / "host.json").exists(),
    reason="base_conhecimento/host.json nao encontrado",
)
def test_identificar_host_a_partir_do_schema_minimo():
    candidatos = identificar(_schema_host_minimo())
    assert len(candidatos) > 0
    melhor = candidatos[0]
    assert melhor.sistema == "host"
    assert melhor.score >= 0.50
    assert "PRODUTOS" in melhor.tabelas_encontradas


def test_identificar_schema_vazio_retorna_vazio():
    candidatos = identificar({"tabelas": []})
    assert candidatos == []


def test_classificar_thresholds():
    assert classificar(0.90) == "auto_aceito"
    assert classificar(0.85) == "auto_aceito"
    assert classificar(0.70) == "revisao_humana"
    assert classificar(0.50) == "revisao_humana"
    assert classificar(0.49) == "desconhecido"
    assert classificar(0.0) == "desconhecido"


def test_identificar_outros_candidatos_sao_menores():
    candidatos = identificar(_schema_gdoor_minimo())
    if len(candidatos) >= 2:
        assert candidatos[0].score >= candidatos[1].score
