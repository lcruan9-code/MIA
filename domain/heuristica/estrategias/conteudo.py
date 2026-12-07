"""Estrategia de conteudo (regex/range sobre AMOSTRA de dados de origem).

Ainda nao decide nada: depende de `SourceAdapter.sample_data()`, que so tem
contrato (domain/contratos/source_adapter.py) e nenhuma implementacao
concreta ainda — `infrastructure/database/*` e' Fase 2 do roadmap. Devolve
score neutro sempre, de forma explicita, em vez de fingir que avalia
conteudo que nunca recebeu.
"""
from __future__ import annotations

from typing import Any

NEUTRO = 0.5


def score_conteudo(validacao: str | None, amostra: list[Any]) -> float:
    """Por enquanto sempre neutro — nenhuma amostra chega aqui ainda."""
    del validacao, amostra  # aceitos para nao quebrar a assinatura quando a Fase 2 chegar
    return NEUTRO
