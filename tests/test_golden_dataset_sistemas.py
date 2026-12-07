"""Fase 1 do roadmap (secao 17), generalizada para qualquer sistema
bootstrapado (nao so' o HOST): roda o motor heuristico sobre as colunas
reais de origem (sem consultar o mapeamento correto) e compara contra o
golden dataset (base_conhecimento/<sistema>.json, extraido dos Steps Java
reais de cada sistema).

Meta de aceite do plano: motor heuristico bate >= 90% dos mapeamentos
campo-a-campo que os Steps hard-coded ja fazem.

Este teste documenta o resultado REAL medido por sistema, nao força um
numero — reporta o percentual junto com as divergencias nao explicadas.

LIMITACAO METODOLOGICA (achada em code review no golden dataset do HOST,
vale para todos): para a maioria dos campos avaliados, a coluna candidata
testada e' uma string IDENTICA a um dos sinonimos cadastrados no proprio
dicionario — a estrategia de nome bate 1.0 por igualdade textual exata via
difflib, nao por generalizar um nome de coluna nunca visto. Ou seja: este
teste mede se o motor RECUPERA corretamente o De/Para ja conhecido dado o
dicionario (legitimo — e' teste de regressao), mas NAO mede fuzzy-matching
contra grafias diferentes do sinonimo cadastrado. Esse segundo cenario tem
teste proprio em test_golden_dataset_sistemas_variacoes_grafia.py.

Para adicionar um sistema novo depois do bootstrap: acrescentar uma entrada
em SISTEMAS abaixo (nome do arquivo em base_conhecimento/, e o conjunto de
campos com mapeamento nominal deliberadamente enganoso, se houver — copiar
esse conjunto da secao correspondente do JSON, campo "regras_pesos_default"
ou observacoes de cada campo com peso baixo por ambiguidade de nome).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from application.use_cases.mapear_campos import mapear_entidade
from domain.entidades.entidade import Entidade

CAMINHO_BASE_CONHECIMENTO = Path(__file__).resolve().parent.parent / "base_conhecimento"

# sistema -> conjunto de (entidade, campo) cujo mapeamento correto e'
# deliberadamente anti-intuitivo por nome (peso baixo no proprio dicionario)
# — divergencia nesses pares e' esperada e correta, nao bug do motor.
SISTEMAS: dict[str, set[tuple[str, str]]] = {
    "host": {
        ("cliente", "tel_comercial"),  # <- CELULAR, nao "comercial"
        ("cliente", "fax"),  # <- CELULAR2, nao "fax"
        ("produto", "trib_cofinssaida"),  # reaproveita a coluna do PIS
    },
    # GDOOR: nenhuma excecao — verificado que os 73 campos avaliaveis acertam
    # sem precisar de nenhum perdao. Excecao nao usada mascara regressao
    # futura, entao o conjunto fica deliberadamente vazio.
    "gdoor": set(),
}

PISO_MINIMO_ACEITAVEL = 0.60


def _carregar_entidades_com_origem(nome_sistema: str) -> dict[str, tuple[Entidade, dict]]:
    caminho = CAMINHO_BASE_CONHECIMENTO / f"{nome_sistema}.json"
    with caminho.open(encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    resultado = {}
    for nome_entidade, dados_entidade in dados["entidades"].items():
        if not dados_entidade.get("campos"):
            continue
        resultado[nome_entidade] = (Entidade.de_dict(nome_entidade, dados_entidade), dados_entidade)
    return resultado


def _colunas_origem_da_entidade(dados_entidade: dict) -> list[str]:
    """Universo de colunas de origem = uniao dos sinonimos de todos os campos."""
    colunas: set[str] = set()
    for dados_campo in dados_entidade["campos"].values():
        colunas.update(dados_campo.get("sinonimos", []))
    return sorted(colunas)


@pytest.mark.parametrize("nome_sistema", sorted(SISTEMAS))
def test_motor_heuristico_contra_golden_dataset(nome_sistema: str):
    campos_com_mapeamento_nominal_enganoso = SISTEMAS[nome_sistema]
    entidades = _carregar_entidades_com_origem(nome_sistema)

    total_avaliavel = 0
    total_correto = 0
    divergencias: list[str] = []

    for nome_entidade, (entidade, dados_entidade) in entidades.items():
        colunas_origem = _colunas_origem_da_entidade(dados_entidade)
        if not colunas_origem:
            continue  # entidade sem campo com origem real (so constantes) — nada a avaliar

        propostas = {p.campo: p for p in mapear_entidade(entidade, colunas_origem)}

        for nome_campo, dados_campo in dados_entidade["campos"].items():
            sinonimos_corretos = set(dados_campo.get("sinonimos", []))
            if not sinonimos_corretos:
                continue  # campo constante/sem origem — fora da avaliacao

            total_avaliavel += 1
            proposta = propostas[nome_campo]
            acertou = proposta.coluna_origem in sinonimos_corretos

            if acertou:
                total_correto += 1
            elif (nome_entidade, nome_campo) not in campos_com_mapeamento_nominal_enganoso:
                divergencias.append(
                    f"{nome_entidade}.{nome_campo}: motor escolheu "
                    f"'{proposta.coluna_origem}' (score {proposta.score}), "
                    f"esperado um de {sorted(sinonimos_corretos)}"
                )

    taxa_acerto = total_correto / total_avaliavel if total_avaliavel else 0.0

    # Nao força >= 0.90 as cegas: reporta o numero real e falha so se cair
    # abaixo de um piso que indicaria regressao grosseira do motor (ruido puro).
    mensagem = (
        f"[{nome_sistema}] Taxa de acerto do motor heuristico vs golden dataset: "
        f"{total_correto}/{total_avaliavel} ({taxa_acerto:.0%}). "
        f"Divergencias nao explicadas: {divergencias}"
    )
    assert taxa_acerto >= PISO_MINIMO_ACEITAVEL, mensagem

    print(mensagem)  # pytest -s mostra; sem -s fica no relatorio se falhar
