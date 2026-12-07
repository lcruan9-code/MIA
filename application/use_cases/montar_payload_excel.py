"""Aplica um mapeamento CONFIRMADO (campo do importador -> cabecalho da
planilha) sobre as linhas lidas, montando o payload exatamente no formato
que o worker.LeitorPlanilha.ler() espera: {"produtos":[...], "clientes":[...],
"receber":[...]}, com todo valor convertido para string (LeitorPlanilha faz
.asText() em cada campo — confirmado no codigo real do worker).

So monta o payload de dados ja mapeados pelo motor heuristico + confirmados
pelo usuario (fila de revisao — threshold.py). Nunca decide sozinho um
mapeamento abaixo do limiar de auto-aceite.
"""
from __future__ import annotations

from typing import Any

from domain.entidades.entidade import Entidade
from domain.sanitizacao import higienizador

CHAVES_PAYLOAD = ("produtos", "clientes", "receber")


class PayloadExcelVazio(ValueError):
    """Falha alto: o worker rejeita se produtos/clientes/receber vierem todos vazios."""


def montar_registros(
    linhas: list[dict[str, Any]],
    mapeamento: dict[str, str],
    entidade: Entidade | None = None,
) -> list[dict[str, str]]:
    """`mapeamento`: {campo_destino: cabecalho_da_planilha}. So inclui campos
    que tem mapeamento confirmado — campo sem mapeamento simplesmente nao
    aparece no registro (o worker trata ausencia como vazio/default).

    Se `entidade` for passada, aplica a sanitizacao declarada no dicionario
    (ex: telefone, remover_pontuacao) ANTES de enviar pro worker — sem isso,
    o dado ia cru mesmo com a estrategia documentada no JSON (achado de code
    review: metadado declarado, nunca aplicado)."""
    registros: list[dict[str, str]] = []
    for linha in linhas:
        registro: dict[str, str] = {}
        for campo_destino, cabecalho_origem in mapeamento.items():
            valor = linha.get(cabecalho_origem)
            if valor is None or valor == "":
                continue
            valor_str = str(valor)
            campo = entidade.campos.get(campo_destino) if entidade is not None else None
            if campo is not None and campo.sanitizacao:
                valor_str = str(higienizador.sanitizar(valor_str, campo.sanitizacao))
            registro[campo_destino] = valor_str
        registros.append(registro)
    return registros


def montar_payload(
    produtos: list[dict[str, str]] | None = None,
    clientes: list[dict[str, str]] | None = None,
    receber: list[dict[str, str]] | None = None,
) -> dict[str, list[dict[str, str]]]:
    payload: dict[str, list[dict[str, str]]] = {}
    if produtos:
        payload["produtos"] = produtos
    if clientes:
        payload["clientes"] = clientes
    if receber:
        payload["receber"] = receber

    if not payload:
        raise PayloadExcelVazio(
            "Nenhum registro em produtos/clientes/receber — o worker rejeita payload vazio."
        )
    return payload
