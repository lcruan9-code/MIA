"""NULL -> valor padrao, por TIPO de coluna — nunca por tabela especifica.

Generaliza os UPDATEs hard-coded documentados no worker-java (ex: NULL -> 0.000
em custo/preco/margem). A regra e' por tipo de dado, nao por nome de tabela,
para funcionar em qualquer sistema de origem novo sem reescrever nada.
"""
from __future__ import annotations

from typing import Any

_PADRAO_POR_TIPO: dict[str, Any] = {
    "monetario": 0.0,
    "inteiro": 0,
    "texto": "",
    "booleano": False,
}


def aplicar_padrao_nulo(valor: Any, tipo: str) -> Any:
    """Devolve `valor` se nao for nulo; senao o padrao do tipo (ou None se o
    tipo nao tem padrao definido — fica explicito em vez de inventar um)."""
    if valor is not None:
        return valor
    return _PADRAO_POR_TIPO.get(tipo)
