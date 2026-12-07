"""Estrategia estrutural: a coluna de origem PARECE uma FK (prefixo id_/codigo_/cod_)
e o campo destino tambem E' uma FK (fk_interna/fk_externa/fk_condicional_por_regime)?

Sinal fraco isolado (por isso o peso baixo no motor_score), mas desempata
bem quando nome e tipo ficam ambiguos entre um campo comum e uma FK.
"""
from __future__ import annotations

_PREFIXOS_FK = ("id_", "codigo_", "cod_")
_NEUTRO = 0.7


def score_estrutural(tipo_campo: str, nome_coluna_origem: str) -> float:
    parece_fk_na_origem = nome_coluna_origem.lower().startswith(_PREFIXOS_FK)
    campo_e_fk = tipo_campo.startswith("fk_")

    if campo_e_fk and parece_fk_na_origem:
        return 1.0
    if campo_e_fk and not parece_fk_na_origem:
        return 0.3
    if not campo_e_fk and parece_fk_na_origem:
        return 0.4
    return _NEUTRO
