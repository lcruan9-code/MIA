"""Contrato de visao computacional — apoio secundario, nunca decide sozinho.

Fase 3 do roadmap (multimodalidade). Casos de uso concretos ainda a definir
(print de tela de sistema legado, relatorio digitalizado, planilha como
imagem) — este Protocol fixa o formato de resposta desde ja para nao travar
o motor heuristico quando a Fase 3 comecar.
"""
from __future__ import annotations

from typing import Any, Protocol


class VisionAdapter(Protocol):
    def extrair_campos(self, imagem_bytes: bytes) -> list[dict[str, Any]]:
        """Devolve candidatos a campo (texto, posicao, confianca do OCR).

        Nunca e a fonte principal — so reduz ambiguidade do dicionario/schema.
        """
        ...
