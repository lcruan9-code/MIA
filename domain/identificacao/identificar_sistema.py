"""Identifica qual sistema de origem um banco representa a partir do schema.

A MIA compara as tabelas e colunas descobertas no banco com as assinaturas
dos sistemas bootstrapados em base_conhecimento/. Se o score for alto o
suficiente, ela identifica sozinha; senao, pede confirmacao ou aprendizado.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CandidatoSistema:
    sistema: str
    nome_completo: str
    score: float
    tabelas_encontradas: list[str]
    tabelas_faltando: list[str]
    justificativa: str


# Diretorio com os dicionarios heuristicos dos sistemas.
DIR_BASE_CONHECIMENTO = Path(__file__).resolve().parents[2] / "base_conhecimento"


def _carregar_dicionarios() -> dict[str, dict[str, Any]]:
    """Carrega todos os <sistema>.json do base_conhecimento."""
    dicionarios: dict[str, dict[str, Any]] = {}
    if not DIR_BASE_CONHECIMENTO.exists():
        return dicionarios
    for arquivo in DIR_BASE_CONHECIMENTO.glob("*.json"):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        sistema = dados.get("sistema")
        if sistema:
            dicionarios[sistema] = dados
    return dicionarios


def _extrair_assinatura(dicionario: dict[str, Any]) -> dict[str, set[str]]:
    """Monta {tabela: {colunas}} esperadas a partir do dicionario."""
    assinatura: dict[str, set[str]] = {}
    origem = dicionario.get("origem", {})
    for tabela in origem.get("tabelas", []):
        assinatura[tabela.upper()] = set()

    for entidade in dicionario.get("entidades", {}).values():
        tabela = entidade.get("origem_tabela", "")
        if not tabela:
            continue
        tabela = tabela.upper()
        if tabela not in assinatura:
            assinatura[tabela] = set()
        for campo in entidade.get("campos", {}).values():
            origem_campo = campo.get("origem", "")
            if origem_campo and "." in origem_campo:
                _, nome_coluna = origem_campo.split(".", 1)
                assinatura[tabela].add(nome_coluna.upper())
            sinonimos = campo.get("sinonimos", [])
            for s in sinonimos:
                assinatura[tabela].add(s.upper())

    return assinatura


def _normalizar_schema(schema: dict[str, Any]) -> dict[str, set[str]]:
    """Converte schema descoberto em {tabela: {colunas}}."""
    resultado: dict[str, set[str]] = {}
    for tabela in schema.get("tabelas", []):
        nome = tabela.get("nome", "").upper()
        colunas = {c.get("nome", "").upper() for c in tabela.get("colunas", [])}
        resultado[nome] = colunas
    return resultado


def _calcular_score(
    schema_real: dict[str, set[str]],
    assinatura: dict[str, set[str]],
) -> tuple[float, list[str], list[str]]:
    """Calcula score de similaridade entre schema real e assinatura.

    Retorna (score, tabelas_encontradas, tabelas_faltando).
    """
    if not assinatura:
        return 0.0, [], []

    tabelas_esperadas = set(assinatura.keys())
    tabelas_reais = set(schema_real.keys())

    encontradas = sorted(tabelas_esperadas & tabelas_reais)
    faltando = sorted(tabelas_esperadas - tabelas_reais)
    extras = sorted(tabelas_reais - tabelas_esperadas)

    if not tabelas_esperadas:
        return 0.0, [], []

    # Peso da presenca de tabelas (70%)
    score_tabelas = len(encontradas) / len(tabelas_esperadas)

    # Peso das colunas esperadas dentro das tabelas encontradas (30%)
    score_colunas_total = 0.0
    if encontradas:
        for tabela in encontradas:
            colunas_esperadas = assinatura[tabela]
            colunas_reais = schema_real.get(tabela, set())
            if colunas_esperadas:
                score_colunas_total += len(colunas_esperadas & colunas_reais) / len(colunas_esperadas)
            else:
                score_colunas_total += 1.0
        score_colunas = score_colunas_total / len(encontradas)
    else:
        score_colunas = 0.0

    # Penalidade leve por tabelas extras (sistema pode ter tabelas a mais)
    penalidade_extras = min(0.1 * len(extras), 0.2)

    score = 0.7 * score_tabelas + 0.3 * score_colunas - penalidade_extras
    return max(0.0, score), encontradas, faltando


def identificar(schema: dict[str, Any]) -> list[CandidatoSistema]:
    """Identifica o sistema mais provavel a partir do schema descoberto.

    Retorna lista ordenada pelo score (maior primeiro).
    """
    schema_real = _normalizar_schema(schema)
    dicionarios = _carregar_dicionarios()
    candidatos: list[CandidatoSistema] = []

    for sistema, dicionario in dicionarios.items():
        assinatura = _extrair_assinatura(dicionario)
        score, encontradas, faltando = _calcular_score(schema_real, assinatura)
        candidatos.append(
            CandidatoSistema(
                sistema=sistema,
                nome_completo=dicionario.get("nome_completo", sistema),
                score=round(score, 3),
                tabelas_encontradas=encontradas,
                tabelas_faltando=faltando,
                justificativa=(
                    f"Encontrou {len(encontradas)}/{len(encontradas) + len(faltando)} "
                    f"tabelas esperadas."
                ),
            )
        )

    candidatos = [c for c in candidatos if c.score > 0]
    candidatos.sort(key=lambda c: c.score, reverse=True)
    return candidatos


def classificar(score: float) -> str:
    """Classifica o score em auto_aceito / revisao_humana / desconhecido."""
    if score >= 0.85:
        return "auto_aceito"
    if score >= 0.50:
        return "revisao_humana"
    return "desconhecido"
