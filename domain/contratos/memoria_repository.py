"""Contrato da memoria evolutiva.

Implementacao real e a pasta `caderno/` que ja existe e ja roda (ver
`mia/agent/app/caderno.py`) — este Protocol existe para o dia em que o motor
heuristico (domain/) precisar ler/gravar licoes sem depender do pacote do
servico HTTP. Ate la, `caderno.py` continua sendo a fonte de verdade; nao
duplicar estrutura em `memoria_agente/`.
"""
from __future__ import annotations

from typing import Any, Protocol


class MemoriaRepository(Protocol):
    def sistemas_conhecidos(self) -> list[str]:
        ...

    def ler_licoes(self, sistema: str | None = None, limite: int = 100) -> list[dict[str, Any]]:
        ...

    def anotar_licao(self, licao: dict[str, Any]) -> None:
        """Append-only: nunca sobrescreve nem apaga uma licao existente."""
        ...
