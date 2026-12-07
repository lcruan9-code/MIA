"""Contrato de escrita no destino — a lacuna que faltava no plano v1.

O staging H2 (`infrastructure/staging/h2_staging.py`) implementa este mesmo
contrato para gravacao em memoria durante o dry-run; um `mysql_target.py`
futuro implementa para a escrita definitiva. O orchestrator so conhece o
Protocol, nunca a implementacao concreta.
"""
from __future__ import annotations

from typing import Any, Protocol


class TargetAdapter(Protocol):
    """Escrita no destino (staging H2 durante dry-run, ou o banco final)."""

    def connect(self) -> None:
        """Abre a conexao com o destino."""
        ...

    def create_schema_if_needed(self) -> None:
        """Garante que o schema de destino (banco_novo.sql) existe."""
        ...

    def begin_transaction(self) -> None:
        ...

    def commit(self) -> None:
        ...

    def rollback(self) -> None:
        ...

    def bulk_insert(self, tabela: str, registros: list[dict[str, Any]]) -> int:
        """Insere em lote. Devolve a quantidade efetivamente inserida."""
        ...

    def upsert(self, tabela: str, chave: list[str], registros: list[dict[str, Any]]) -> int:
        """Insere ou atualiza por chave natural. Devolve a quantidade afetada."""
        ...
