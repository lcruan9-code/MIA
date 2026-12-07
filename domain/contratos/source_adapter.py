"""Contrato de leitura da origem (schema + amostra, nunca a base inteira).

Cada metodo devolve so o que o motor heuristico precisa para decidir um
mapeamento: nomes, tipos e uma amostra pequena — nunca a linha completa do
cliente. Essa e a regra de ouro documentada no plano de acao (secao 0):
"o modelo nunca recebe dado bruto do banco, so schema + amostra".
"""
from __future__ import annotations

from typing import Any, Protocol


class SourceAdapter(Protocol):
    """Leitura da base de origem (Firebird, MySQL, PostgreSQL, SQL Server, ...)."""

    def connect(self) -> None:
        """Abre a conexao com a origem."""
        ...

    def get_tables(self) -> list[str]:
        """Lista as tabelas visiveis no schema de origem."""
        ...

    def get_columns(self, tabela: str) -> list[dict[str, Any]]:
        """Devolve nome, tipo e nulabilidade de cada coluna da tabela."""
        ...

    def sample_data(self, tabela: str, limite: int = 20) -> list[dict[str, Any]]:
        """Devolve ate `limite` linhas de amostra — nunca a tabela inteira."""
        ...
