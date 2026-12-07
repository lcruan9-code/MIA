"""Complementa test_golden_dataset_sistemas.py, generalizado para qualquer
sistema: aquele teste mede se o motor RECUPERA o De/Para conhecido (coluna
candidata == sinonimo cadastrado, match quase textual). Este mede a
capacidade real de FUZZY-MATCHING: a coluna candidata testada aqui e' sempre
DIFERENTE, byte a byte, do sinonimo cadastrado — grafias plausiveis de
sistema legado real:

- truncamento de identificador estilo Firebird 1.x/2.x (limite classico de
  10 caracteres em bancos antigos);
- remocao de underscore (convencao comum em exports/dumps mais antigos).

Achado de code review (no golden dataset do HOST): sem este teste, a taxa
"de recuperacao" sozinha da uma falsa sensacao de robustez de fuzzy-match.
Este teste existe para nao deixar esse gap escondido em nenhum sistema — o
numero aqui e' esperado ser MENOR que o do teste irmao, e isso e' esperado
e correto de reportar, nao um bug a esconder.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from application.use_cases.mapear_campos import mapear_entidade
from domain.entidades.entidade import Entidade
from tests.test_golden_dataset_sistemas import SISTEMAS

CAMINHO_BASE_CONHECIMENTO = Path(__file__).resolve().parent.parent / "base_conhecimento"
TAMANHO_TRUNCAMENTO_FIREBIRD_LEGADO = 10
PISO_MINIMO_ACEITAVEL = 0.30  # tarefa genuinamente mais dificil que recuperacao — ver docstring


def _carregar_dados(nome_sistema: str) -> dict:
    caminho = CAMINHO_BASE_CONHECIMENTO / f"{nome_sistema}.json"
    with caminho.open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def _variar_grafia(coluna: str) -> set[str]:
    """Grafias plausiveis para a MESMA coluna em um sistema de origem real."""
    variantes = {
        coluna[:TAMANHO_TRUNCAMENTO_FIREBIRD_LEGADO],
        coluna.replace("_", ""),
    }
    variantes.discard(coluna)  # so interessam variantes que de fato mudam algo
    return variantes


@pytest.mark.parametrize("nome_sistema", sorted(SISTEMAS))
def test_motor_heuristico_com_grafia_diferente_do_sinonimo_cadastrado(nome_sistema: str):
    dados = _carregar_dados(nome_sistema)

    total_avaliavel = 0
    total_correto = 0
    divergencias: list[str] = []

    for nome_entidade, dados_entidade in dados["entidades"].items():
        if not dados_entidade.get("campos"):
            continue

        # Pool de colunas = variantes de TODOS os sinonimos da entidade (nao os sinonimos originais).
        variante_para_sinonimo: dict[str, str] = {}
        for dados_campo in dados_entidade["campos"].values():
            for sinonimo in dados_campo.get("sinonimos", []):
                for variante in _variar_grafia(sinonimo):
                    variante_para_sinonimo[variante] = sinonimo

        if not variante_para_sinonimo:
            continue  # nenhuma variacao possivel nesta entidade (sinonimos curtos/sem underscore)

        entidade = Entidade.de_dict(nome_entidade, dados_entidade)
        colunas_origem = list(variante_para_sinonimo)
        propostas = {p.campo: p for p in mapear_entidade(entidade, colunas_origem)}

        for nome_campo, dados_campo in dados_entidade["campos"].items():
            sinonimos_corretos = set(dados_campo.get("sinonimos", []))
            variantes_corretas = {
                variante
                for variante, sinonimo in variante_para_sinonimo.items()
                if sinonimo in sinonimos_corretos
            }
            if not variantes_corretas:
                continue  # este campo nao teve nenhuma variante gerada — fora da avaliacao

            total_avaliavel += 1
            proposta = propostas[nome_campo]
            if proposta.coluna_origem in variantes_corretas:
                total_correto += 1
            else:
                divergencias.append(
                    f"{nome_entidade}.{nome_campo}: motor escolheu "
                    f"'{proposta.coluna_origem}' (score {proposta.score}), "
                    f"esperado uma variante de {sorted(sinonimos_corretos)} "
                    f"({sorted(variantes_corretas)})"
                )

    assert total_avaliavel > 0, f"[{nome_sistema}] nenhuma variacao de grafia foi gerada — teste nao exercitou nada"

    taxa_acerto = total_correto / total_avaliavel
    mensagem = (
        f"[{nome_sistema}] Taxa de acerto com grafia DIFERENTE do sinonimo cadastrado "
        f"(truncamento estilo Firebird / sem underscore): "
        f"{total_correto}/{total_avaliavel} ({taxa_acerto:.0%}). "
        f"Divergencias: {divergencias}"
    )
    print(mensagem)
    assert taxa_acerto >= PISO_MINIMO_ACEITAVEL, mensagem
