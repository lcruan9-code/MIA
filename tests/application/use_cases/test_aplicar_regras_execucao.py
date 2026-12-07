"""Testa o caso de uso que aplica regras de execucao adaptativa."""
from __future__ import annotations

import pytest

from application.use_cases.aplicar_regras_execucao import (
    ExpressaoInvalida,
    ValidacaoFalhou,
    aplicar_regras,
)


def test_aplicar_regras_com_transformacao_e_default():
    registros = [
        {"nome": "Produto A", "preco_custo": "10.00"},
        {"nome": "Produto B"},  # sem preco_custo
    ]
    regras = {
        "defaults": [
            {"campo": "preco_custo", "valor": "5.00"},
        ],
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
        ],
    }

    resultado = aplicar_regras(registros, regras)

    assert resultado[0]["preco_venda"] == "13.0"
    assert resultado[1]["preco_custo"] == "5.00"
    assert resultado[1]["preco_venda"] == "6.5"


def test_aplicar_regras_none_nao_altera_registros():
    registros = [{"a": "1"}]

    resultado = aplicar_regras(registros, None)

    assert resultado == [{"a": "1"}]
    assert resultado is not registros


def test_aplicar_regras_validacao_falha_alto():
    registros = [{"nome": ""}]
    regras = {
        "validacoes": [
            {"campo": "nome", "condicao": "nome != ''", "mensagem": "Nome obrigatorio"}
        ]
    }

    with pytest.raises(ValidacaoFalhou, match="Nome obrigatorio"):
        aplicar_regras(registros, regras)


def test_aplicar_regras_expressao_invalida_propaga_erro():
    registros = [{"x": "1"}]
    regras = {
        "transformacoes": [
            {"campo": "y", "expressao": "x << 1"},
        ]
    }

    with pytest.raises(ExpressaoInvalida):
        aplicar_regras(registros, regras)
