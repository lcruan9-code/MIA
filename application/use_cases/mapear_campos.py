"""Caso de uso: propor o mapeamento campo-a-campo de UMA entidade contra a
lista de colunas disponiveis na tabela de origem.

Nao decide sozinho acima do threshold de risco — so classifica (auto-aceito /
revisao humana / descartado). Quem aceita ou revisa e' a camada de cima
(fila de revisao humana, ainda nao implementada — Fase 2).
"""
from __future__ import annotations

from dataclasses import dataclass

from domain.entidades.entidade import Entidade
from domain.heuristica import motor_score, threshold


@dataclass(frozen=True)
class MapeamentoCampo:
    campo: str
    coluna_origem: str | None
    score: float
    estrategia_vencedora: str
    classificacao: str


def mapear_entidade(entidade: Entidade, colunas_origem: list[str]) -> list[MapeamentoCampo]:
    """Para cada campo da entidade, propoe a melhor coluna de origem e classifica o score."""
    propostas: list[MapeamentoCampo] = []

    for nome_campo, campo in entidade.campos.items():
        melhor = motor_score.melhor_coluna_para_campo(campo, colunas_origem)
        if melhor is None:
            propostas.append(
                MapeamentoCampo(nome_campo, None, 0.0, "nenhuma_coluna_disponivel", threshold.DESCARTADO)
            )
            continue

        propostas.append(
            MapeamentoCampo(
                campo=nome_campo,
                coluna_origem=melhor.coluna_origem,
                score=melhor.score,
                estrategia_vencedora=melhor.estrategia_vencedora,
                classificacao=threshold.classificar(melhor.score),
            )
        )

    return propostas
