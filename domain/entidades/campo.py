"""Campo de uma entidade no dicionario heuristico.

Formato espelha 1:1 o exemplo da secao 6 do plano geral (base_conhecimento/*.json).
Imutavel: uma vez carregado do JSON semente, ninguem reescreve um Campo em
memoria — quem quer ajustar comportamento cria uma nova instancia (ex: ao
aplicar um ajuste de peso vindo da memoria evolutiva).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Campo:
    nome: str
    sinonimos: tuple[str, ...] = field(default_factory=tuple)
    tipo: str = "texto"
    peso: float = 0.5
    sanitizacao: str | None = None
    validacao: str | None = None
    resolucao: str | None = None
    fallback: str | None = None
    regra_conflito: str | None = None

    @staticmethod
    def de_dict(nome: str, dados: dict[str, Any]) -> Campo:
        return Campo(
            nome=nome,
            sinonimos=tuple(dados.get("sinonimos", ())),
            tipo=dados.get("tipo", "texto"),
            peso=float(dados.get("peso", 0.5)),
            sanitizacao=dados.get("sanitizacao"),
            validacao=dados.get("validacao"),
            resolucao=dados.get("resolucao"),
            fallback=dados.get("fallback"),
            regra_conflito=dados.get("regra_conflito"),
        )
