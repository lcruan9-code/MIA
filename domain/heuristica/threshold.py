"""Threshold de confianca (secao 9 do plano geral) — o "freio de mao" do motor.

| Score        | Acao                          |
|--------------|--------------------------------|
| >= 0.85      | Auto-aceita, sem intervencao   |
| 0.50 - 0.84  | Fila de revisao humana         |
| < 0.50       | Descarta, campo fica nao mapeado |
"""
from __future__ import annotations

LIMIAR_AUTO_ACEITA = 0.85
LIMIAR_REVISAO_MINIMO = 0.50

AUTO_ACEITO = "auto_aceito"
REVISAO_HUMANA = "revisao_humana"
DESCARTADO = "descartado"


def classificar(score: float) -> str:
    if score >= LIMIAR_AUTO_ACEITA:
        return AUTO_ACEITO
    if score >= LIMIAR_REVISAO_MINIMO:
        return REVISAO_HUMANA
    return DESCARTADO
