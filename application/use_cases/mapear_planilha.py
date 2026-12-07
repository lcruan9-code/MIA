"""Caso de uso: propor o mapeamento cabecalho-de-planilha -> campo do
importador Excel, usando o motor heuristico da Fase 1 contra dado REAL (nao
mais so o golden dataset de teste).

Fecha o ciclo: o motor foi testado contra base_conhecimento/host.json
(extraido de codigo Java estatico); aqui ele roda contra colunas de uma
planilha que alguem realmente subiu na conversa.
"""
from __future__ import annotations

import json
from pathlib import Path

from domain.entidades.entidade import Entidade

from .mapear_campos import MapeamentoCampo, mapear_entidade

CAMINHO_DICIONARIO_EXCEL = Path(__file__).resolve().parent.parent.parent / "base_conhecimento" / "excel.json"

ENTIDADES_SUPORTADAS = ("produto", "cliente", "receber")


class EntidadeExcelDesconhecida(ValueError):
    """Falha alto: so 'produto'/'cliente'/'receber' tem dicionario no importador Excel."""


def carregar_entidade_excel(nome_entidade: str) -> Entidade:
    if nome_entidade not in ENTIDADES_SUPORTADAS:
        raise EntidadeExcelDesconhecida(
            f"'{nome_entidade}' nao e' uma entidade do importador Excel. Use uma de {ENTIDADES_SUPORTADAS}."
        )
    with CAMINHO_DICIONARIO_EXCEL.open(encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    return Entidade.de_dict(nome_entidade, dados["entidades"][nome_entidade])


def mapear_cabecalhos_planilha(nome_entidade: str, cabecalhos: list[str]) -> list[MapeamentoCampo]:
    """Para cada campo do importador Excel (`nome_entidade`), propoe qual
    cabecalho da planilha corresponde, com score e classificacao de threshold."""
    entidade = carregar_entidade_excel(nome_entidade)
    return mapear_entidade(entidade, cabecalhos)
