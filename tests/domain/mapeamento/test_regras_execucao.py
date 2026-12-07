"""Testa o motor de regras de execucao adaptativa.

O motor deve avaliar expressoes de forma segura (AST restrita), aplicar
defaults, transformacoes e validacoes, e falhar alto quando algo nao faz
sentido.
"""
from __future__ import annotations

import pytest

from domain.mapeamento.regras_execucao import (
    ExpressaoInvalida,
    RegrasExecucao,
    ValidacaoFalhou,
)


def test_transformacao_aritmetica_markup_de_preco():
    regras = RegrasExecucao.a_partir_de_dict({
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
        ]
    })

    registros = [{"preco_custo": "10.00"}]
    resultado = regras.aplicar(registros)

    assert resultado == [{"preco_custo": "10.00", "preco_venda": "13.0"}]


def test_transformacao_com_funcao_max():
    regras = RegrasExecucao.a_partir_de_dict({
        "transformacoes": [
            {"campo": "estoque", "expressao": "max(0, estoque)"},
        ]
    })

    resultado = regras.aplicar([
        {"estoque": "-5"},
        {"estoque": "10"},
    ])

    assert resultado[0]["estoque"] == "0"
    assert resultado[1]["estoque"] == "10"


def test_defaults_preenche_campo_ausente():
    regras = RegrasExecucao.a_partir_de_dict({
        "defaults": [
            {"campo": "preco_custo", "valor": "10.00"},
        ]
    })

    resultado = regras.aplicar([
        {"nome": "Produto sem custo"},
        {"nome": "Produto com custo", "preco_custo": "5.00"},
    ])

    assert resultado[0]["preco_custo"] == "10.00"
    assert resultado[1]["preco_custo"] == "5.00"


def test_defaults_preenche_campo_vazio():
    regras = RegrasExecucao.a_partir_de_dict({
        "defaults": [
            {"campo": "preco_custo", "valor": "1.00"},
        ]
    })

    resultado = regras.aplicar([{"preco_custo": ""}])

    assert resultado[0]["preco_custo"] == "1.00"


def test_validacao_falha_alto_com_mensagem_clara():
    regras = RegrasExecucao.a_partir_de_dict({
        "validacoes": [
            {
                "campo": "nome",
                "condicao": "nome != ''",
                "mensagem": "Nome do produto e obrigatorio",
            }
        ]
    })

    with pytest.raises(ValidacaoFalhou, match="Nome do produto e obrigatorio"):
        regras.aplicar([{"nome": ""}])


def test_validacao_passa_quando_condicao_atendida():
    regras = RegrasExecucao.a_partir_de_dict({
        "validacoes": [
            {"campo": "preco_venda", "condicao": "preco_venda > 0", "mensagem": "Preco deve ser positivo"}
        ]
    })

    resultado = regras.aplicar([{"preco_venda": "15.00"}])

    assert resultado == [{"preco_venda": "15.00"}]


def test_expressao_invalida_falha_alto():
    # Expressoes inseguras sao rejeitadas ja' na construcao (fail fast),
    # antes mesmo de tocar nos registros.
    with pytest.raises(ExpressaoInvalida):
        RegrasExecucao.a_partir_de_dict({
            "transformacoes": [
                {"campo": "x", "expressao": "__import__('os').system('echo pwned')"},
            ]
        })


def test_expressao_com_operador_nao_permitido_falha():
    with pytest.raises(ExpressaoInvalida):
        RegrasExecucao.a_partir_de_dict({
            "transformacoes": [
                {"campo": "x", "expressao": "x << 1"},
            ]
        })


def test_funcao_nao_permitida_falha():
    with pytest.raises(ExpressaoInvalida):
        RegrasExecucao.a_partir_de_dict({
            "transformacoes": [
                {"campo": "x", "expressao": "print(x)"},
            ]
        })


def test_comparacao_multipla_funciona():
    regras = RegrasExecucao.a_partir_de_dict({
        "validacoes": [
            {"campo": "preco", "condicao": "0 < preco <= 100", "mensagem": "Fora da faixa"}
        ]
    })

    assert regras.aplicar([{"preco": "50"}])

    with pytest.raises(ValidacaoFalhou):
        regras.aplicar([{"preco": "150"}])


def test_referencia_campo_inexistente_retorna_vazio():
    regras = RegrasExecucao.a_partir_de_dict({
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.10"},
        ]
    })

    # Sem preco_custo no registro, a variavel resolve para string vazia,
    # que nao e' numero — expressao vai falhar.
    with pytest.raises(ExpressaoInvalida):
        regras.aplicar([{"nome": "X"}])


def test_sem_regras_aplicar_retorna_copia_dos_registros():
    regras = RegrasExecucao.a_partir_de_dict(None)
    registros = [{"a": "1"}]

    resultado = regras.aplicar(registros)

    assert resultado == registros
    assert resultado is not registros


def test_ordem_defaults_antes_de_transformacoes():
    regras = RegrasExecucao.a_partir_de_dict({
        "defaults": [
            {"campo": "preco_custo", "valor": "10.00"},
        ],
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.20"},
        ]
    })

    resultado = regras.aplicar([{"nome": "X"}])

    assert resultado[0]["preco_custo"] == "10.00"
    assert resultado[0]["preco_venda"] == "12.0"
