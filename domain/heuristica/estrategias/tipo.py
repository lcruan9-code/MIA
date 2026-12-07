"""Estrategia de tipo: compatibilidade entre o tipo declarado no dicionario
e o tipo inferido do NOME da coluna de origem.

Limitacao honesta: sem `SourceAdapter` concreto ainda (Fase 2), nao ha schema
real (metadado de tipo JDBC) disponivel — a inferencia aqui e' so por
convencao de nome de coluna (prefixos/sufixos comuns nos sistemas ja
migrados: id_/codigo_, valor_/vlr_/preco_, dt_, etc). Trocar por tipo real de
coluna assim que `infrastructure/database/*` existir nao muda a assinatura
de `score_tipo`.
"""
from __future__ import annotations

_PREFIXOS_INTEIRO = ("id_", "codigo_", "cod_")
_TOKENS_DECIMAL = ("valor", "vlr", "preco", "aliq", "peso", "fator", "estoque", "comissao", "desconto", "limite")
_TOKENS_DATA = ("dt_", "data")
_TOKENS_BOOLEANO = ("ativo", "status")

_COMPATIVEL_PARCIAL: dict[tuple[str, str], float] = {
    ("documento", "texto"): 0.7,
    ("fk_interna", "inteiro"): 0.6,
    ("fk_externa", "inteiro"): 0.6,
    ("fk_condicional_por_regime", "texto"): 0.5,
    ("fk_condicional_por_regime", "inteiro"): 0.5,
}


def inferir_tipo_por_nome_coluna(nome_coluna: str) -> str:
    """Melhor palpite de tipo so pelo nome — heuristica de convencao, nao de schema real."""
    nome = nome_coluna.lower()
    if nome.startswith(_PREFIXOS_INTEIRO) or nome.endswith("_id"):
        return "inteiro"
    if any(token in nome for token in _TOKENS_DECIMAL):
        return "decimal"
    if any(nome.startswith(token) or token in nome for token in _TOKENS_DATA):
        return "data"
    if nome in _TOKENS_BOOLEANO:
        return "booleano"
    return "texto"


def score_tipo(tipo_campo: str, tipo_origem_inferido: str) -> float:
    if tipo_campo == tipo_origem_inferido:
        return 1.0
    return _COMPATIVEL_PARCIAL.get((tipo_campo, tipo_origem_inferido), 0.3)
