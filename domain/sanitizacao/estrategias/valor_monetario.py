"""Normaliza valor monetario em texto livre — 'R$ 1.234,56', '1.234,56',
'30,00', '1234.56', ou ja numerico — para uma string numerica canonica
('1234.56'), sem ambiguidade de separador decimal.

Camada de defesa dupla: o worker (ExcelValores.parseNumero) tambem trata
esses formatos, mas sanitizar aqui garante que o dado sai da MIA ja no
formato canônico, reduzindo a superfície de erro em parsers downstream.
"""
from __future__ import annotations

import re

_NAO_NUMERICO_NEM_SEPARADOR = re.compile(r"[^0-9,\.\-]")


def normalizar_valor_monetario(bruto: str | float | int | None) -> str:
    if bruto is None:
        return "0.00"
    if isinstance(bruto, (int, float)):
        return f"{float(bruto):.2f}"

    texto = str(bruto).strip()
    if not texto:
        return "0.00"

    limpo = _NAO_NUMERICO_NEM_SEPARADOR.sub("", texto)  # remove 'R$', espacos, letras
    if not limpo or limpo == "-":
        return "0.00"

    negativo = limpo.startswith("-")
    limpo = limpo.lstrip("-")

    # Decide o separador decimal pelo ULTIMO simbolo (',' ou '.') que aparece
    indice_virgula = limpo.rfind(",")
    indice_ponto = limpo.rfind(".")

    if indice_virgula > indice_ponto:
        limpo = limpo.replace(".", "").replace(",", ".")  # '.' = milhar, ',' = decimal
    elif indice_ponto > indice_virgula:
        limpo = limpo.replace(",", "")  # ',' = milhar, '.' = decimal

    try:
        valor = float(limpo)
    except ValueError:
        return "0.00"

    if negativo:
        valor = -valor

    return f"{valor:.2f}"
