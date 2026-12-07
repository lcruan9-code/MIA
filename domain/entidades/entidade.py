"""Entidade de destino (ex: cliente, produto) no dicionario heuristico."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from .campo import Campo


@dataclass(frozen=True)
class Entidade:
    nome: str
    sinonimos: tuple[str, ...] = field(default_factory=tuple)
    peso: float = 1.0
    # MappingProxyType, nao dict: um dict mutavel dentro de dataclass frozen
    # so bloqueia reatribuir o atributo, nao bloqueia campos["x"] = outro —
    # o proxy fecha essa brecha e mantem a garantia real de imutabilidade.
    campos: Mapping[str, Campo] = field(default_factory=lambda: MappingProxyType({}))

    @staticmethod
    def de_dict(nome: str, dados: dict[str, Any]) -> Entidade:
        campos = {
            nome_campo: Campo.de_dict(nome_campo, dados_campo)
            for nome_campo, dados_campo in dados.get("campos", {}).items()
        }
        return Entidade(
            nome=nome,
            sinonimos=tuple(dados.get("sinonimos", ())),
            peso=float(dados.get("peso", 1.0)),
            campos=MappingProxyType(campos),
        )
