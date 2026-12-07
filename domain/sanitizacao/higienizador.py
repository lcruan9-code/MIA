"""Despacha o valor bruto para a estrategia de sanitizacao certa, por nome.

O dicionario heuristico (base_conhecimento/*.json) referencia a estrategia
pelo nome (ex: "sanitizacao": "telefone") — este modulo e' o unico lugar que
sabe transformar esse nome em funcao real. Novas estrategias entram aqui.
"""
from __future__ import annotations

from typing import Any, Callable

from .estrategias.encoding import decodificar_legado
from .estrategias.nulos import aplicar_padrao_nulo
from .estrategias.pontuacao import remover_pontuacao
from .estrategias.telefone import limpar_telefone
from .estrategias.valor_monetario import normalizar_valor_monetario

MAX_LEN_TELEFONE_PADRAO = 14

_ESTRATEGIAS: dict[str, Callable[[Any], Any]] = {
    "telefone": lambda v: limpar_telefone(v, MAX_LEN_TELEFONE_PADRAO),
    "encoding_legado": decodificar_legado,
    "remover_pontuacao": remover_pontuacao,
    "valor_monetario": normalizar_valor_monetario,
}


class EstrategiaDesconhecida(ValueError):
    """Erro explicito quando o dicionario referencia uma estrategia que nao existe.

    Falha alto (fail fast) em vez de passar o valor bruto adiante em silencio —
    dado sujo que passa sem sanitizar e' o mesmo risco do incidente real do
    telefone documentado no plano.
    """


def sanitizar(valor: Any, nome_estrategia: str | None) -> Any:
    """Aplica a estrategia nomeada. Sem nome de estrategia, devolve o valor como veio."""
    if nome_estrategia is None:
        return valor
    try:
        estrategia = _ESTRATEGIAS[nome_estrategia]
    except KeyError:
        raise EstrategiaDesconhecida(
            f"Estrategia de sanitizacao '{nome_estrategia}' nao esta registrada em higienizador.py"
        ) from None
    return estrategia(valor)


def aplicar_padrao_nulo_por_tipo(valor: Any, tipo: str) -> Any:
    """Exposto separadamente: nulos dependem do TIPO da coluna, nao de um nome de estrategia fixo."""
    return aplicar_padrao_nulo(valor, tipo)
