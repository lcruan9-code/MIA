"""Estrategia de nome: similaridade entre a coluna de origem e os sinonimos do campo.

Usa `difflib` (stdlib, sem dependencia externa) sobre nomes normalizados —
minusculo, separadores viram underscore. Suficiente para o golden dataset da
Fase 1; se a Fase 2 precisar de fuzzy matching mais forte (fonetico, N-gram),
troca-se so este modulo.
"""
from __future__ import annotations

import difflib
import re

_NAO_ALFANUMERICO = re.compile(r"[^a-z0-9]+")


def normalizar(texto: str) -> str:
    """minuscula, troca tudo que nao e' letra/digito por '_', tira bordas."""
    bruto = texto.strip().lower()
    return _NAO_ALFANUMERICO.sub("_", bruto).strip("_")


def similaridade(candidato: str, alvo: str) -> float:
    """Razao de similaridade 0..1 entre dois nomes ja normalizados internamente."""
    return difflib.SequenceMatcher(None, normalizar(candidato), normalizar(alvo)).ratio()


def melhor_similaridade(coluna_origem: str, nomes_candidatos: tuple[str, ...]) -> float:
    """Maior similaridade entre a coluna e qualquer sinonimo do campo."""
    if not nomes_candidatos:
        return 0.0
    return max(similaridade(coluna_origem, nome) for nome in nomes_candidatos)
