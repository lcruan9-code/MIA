"""Testa a normalizacao de valores monetarios em formato brasileiro."""
from __future__ import annotations

import pytest

from domain.sanitizacao.estrategias.valor_monetario import normalizar_valor_monetario


@pytest.mark.parametrize(
    "entrada,esperado",
    [
        (None, "0.00"),
        ("", "0.00"),
        ("0", "0.00"),
        ("R$ 0,00", "0.00"),
        ("30,00", "30.00"),
        ("R$ 30,00", "30.00"),
        ("1.234,56", "1234.56"),
        ("R$ 1.234,56", "1234.56"),
        ("1234.56", "1234.56"),
        ("1,234.56", "1234.56"),  # formato US com milhar
        ("-R$ 50,00", "-50.00"),
        (50, "50.00"),
        (50.5, "50.50"),
        ("abc", "0.00"),
        ("R$ -", "0.00"),
    ],
)
def test_normalizar_valor_monetario(entrada, esperado):
    assert normalizar_valor_monetario(entrada) == esperado
