"""Coluna `idAlgo` nao e' nome criptado — e' caminho, e da' para provar.

2026-08-27: a MIA disse "os nomes estao todos criptados (idendr, idprf, fj...)"
e pediu print da tela para resolver o endereco do cliente. Nao estavam
criptados: `cli.idendr` apontava para `endr`, e `endr.idb` para a tabela de
bairros. Tudo verificavel pelos valores.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import relacionamentos as rel  # noqa: E402


def _ids(n):
    return [[str(i)] for i in range(1, n + 1)]


TABELAS = {
    # cliente: aponta para endereco; `ativo` (0/1) nao pode virar relacionamento
    "cli": (
        ["id", "nrs", "idendr", "ativo"],
        [[str(i), f"CLIENTE {i}", str(i), str(i % 2)] for i in range(1, 21)],
    ),
    # endereco: tabela-ponte pura, so' ids
    "endr": (["id", "idb"], [[str(i), str(i)] for i in range(1, 21)]),
    # bairro: o campo de verdade esta aqui, dois saltos adiante
    "bai": (["id", "b"], [[str(i), f"BAIRRO NUMERO {i}"] for i in range(1, 21)]),
}


def test_prova_a_ligacao_pelos_valores():
    r = rel.descobrir(TABELAS, "cli")
    ligacao = next(l for l in r["ligacoes"] if l["coluna"] == "idendr")
    assert ligacao["aponta_para"] == "endr"
    assert ligacao["sobreposicao"] == 1.0


def test_chave_primaria_nao_aponta_para_lugar_nenhum():
    """Sem excluir a PK, `cli.id` "apontava" para qualquer tabela de ids."""
    assert "id" not in [l["coluna"] for l in rel.descobrir(TABELAS, "cli")["ligacoes"]]


def test_coluna_com_poucos_valores_distintos_nao_vira_relacionamento():
    """`ativo` so' assume 0 e 1: casaria com qualquer sequencia de ids por acaso."""
    assert "ativo" not in [l["coluna"] for l in rel.descobrir(TABELAS, "cli")["ligacoes"]]


def test_segue_a_cadeia_ate_achar_o_campo_de_verdade():
    """cli -> endr (so' ids) -> bai (onde o nome do bairro mora)."""
    r = rel.seguir_cadeia(TABELAS, "cli", profundidade=2)
    destinos = {(c["de"], c["para"]) for c in r["caminhos"]}
    assert ("cli", "endr") in destinos
    assert ("endr", "bai") in destinos
    com_campo = [c for c in r["caminhos"] if c["campos_do_lc_na_tabela_destino"]]
    assert com_campo and com_campo[0]["para"] == "bai"


def test_um_salto_so_nao_encontra_o_campo():
    """Prova de que a profundidade importa: parar em `endr` nao responde nada —
    e' onde a MIA parou e pediu print."""
    r = rel.seguir_cadeia(TABELAS, "cli", profundidade=1)
    assert [c["para"] for c in r["caminhos"]] == ["endr"]
    assert not any(c["campos_do_lc_na_tabela_destino"] for c in r["caminhos"])


def test_tabela_sem_dados_avisa():
    assert rel.descobrir(TABELAS, "inexistente")["erro"] == "tabela_sem_dados"
