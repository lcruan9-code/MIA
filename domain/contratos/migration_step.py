"""Contrato de execucao segura por entidade.

Espelha 1:1 a interface `MigracaoStep` (prepare/execute/rollback/cleanup) real
do worker-java (br.com.lcsistemas.host_hotline.core.MigracaoStep), ja validada
em producao para 25+ sistemas de origem. O MIA nao reinventa esse contrato —
generaliza os steps que hoje sao classes Java hard-coded por sistema.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class StepStats:
    """Estatisticas de um step apos a execucao. Espelha MigracaoContext.StepStats."""

    nome: str
    inseridos: int = 0
    ignorados: int = 0
    erros: int = 0


@dataclass
class MigrationContext:
    """Contexto compartilhado entre todos os steps de uma migracao.

    Espelha MigracaoContext.java: carrega config, as duas conexoes (origem e
    destino), estatisticas por step e um mapa generico de "extras" para os
    mapas de resolucao de ID que um step passa para o proximo (ex: NCM ->
    id_ncm, cliente -> id_cliente), do jeito que o worker-java ja faz.
    """

    config: dict[str, Any]
    origem_conn: Any = None
    destino_conn: Any = None
    stats: dict[str, StepStats] = field(default_factory=dict)
    extras: dict[str, Any] = field(default_factory=dict)

    def get(self, chave: str, padrao: Any = None) -> Any:
        return self.extras.get(chave, padrao)

    def put(self, chave: str, valor: Any) -> None:
        self.extras[chave] = valor

    def registrar_stats(self, step: str, inseridos: int, ignorados: int, erros: int) -> None:
        self.stats[step] = StepStats(step, inseridos, ignorados, erros)


class MigrationStep(Protocol):
    """Um step encapsula a transferencia de UMA entidade (ex: NCM, Cliente).

    Regras de orquestracao (a cargo do `application/orchestrator.py`, nao do
    step): cada step roda em transacao isolada; se `execute` falhar,
    `rollback` roda automaticamente antes de propagar o erro; `cleanup`
    sempre roda (try/finally), com ou sem erro; em modo dry-run, `execute`
    grava no staging (H2), nunca no destino final.
    """

    def nome(self) -> str:
        """Nome exibido em logs/UI (ex: 'NCM', 'Fornecedor')."""
        ...

    def prepare(self, ctx: MigrationContext) -> None:
        """Limpa staging/destino, adiciona colunas auxiliares na origem se preciso."""
        ...

    def execute(self, ctx: MigrationContext) -> None:
        """Le da origem (ja mapeada pelo motor heuristico) e escreve no staging/destino."""
        ...

    def rollback(self, ctx: MigrationContext) -> None:
        """Desfaz o que prepare/execute escreveram. Chamado automaticamente em erro."""
        ...

    def cleanup(self, ctx: MigrationContext) -> None:
        """Remove colunas auxiliares, libera recursos. Sempre roda."""
        ...
