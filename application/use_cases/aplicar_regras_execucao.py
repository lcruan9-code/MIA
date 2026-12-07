"""Caso de uso: aplicar regras de execucao adaptativa sobre registros ja
mapeados, antes de montar o payload final.

As regras vem da intencao do usuario (ex: "quero so produto",
"preco_venda = custo * 1.3", "se nao tiver custo, use 10"). Este modulo
converte o dict vindo do chat em RegrasExecucao e aplica.
"""
from __future__ import annotations

from typing import Any

from domain.mapeamento.regras_execucao import (
    ExpressaoInvalida,
    RegrasExecucao,
    ValidacaoFalhou,
)


def aplicar_regras(
    registros: list[dict[str, str]], regras: dict[str, Any] | None
) -> list[dict[str, str]]:
    """Aplica regras dinamicas sobre uma lista de registros.

    Args:
        registros: registros ja mapeados (campo_destino -> valor_str).
        regras: dict com chaves entidades/transformacoes/defaults/validacoes,
            ou None.

    Returns:
        Nova lista de registros com regras aplicadas.

    Raises:
        ExpressaoInvalida: se uma expressao for invalida/nao segura.
        ValidacaoFalhou: se algum registro violar uma validacao.
    """
    regras_obj = RegrasExecucao.a_partir_de_dict(regras)
    return regras_obj.aplicar(registros)


__all__ = ["aplicar_regras", "ExpressaoInvalida", "ValidacaoFalhou"]
