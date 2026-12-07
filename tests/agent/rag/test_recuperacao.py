"""Conjunto dourado de recuperacao.

Cada caso aqui e' uma pergunta que a MIA ja errou na pratica, com o trecho que
teria evitado o erro. Se a recuperacao parar de trazer esse trecho, o teste
quebra antes do usuario descobrir.

Usa o embedder lexico de proposito: e' deterministico, nao baixa modelo e nao
depende de rede. O que estes testes provam e' a FUSAO (BM25 + denso + RRF) e o
recorte dos trechos — nao a qualidade do modelo neural, que e' so' um dos dois
lados da fusao.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import loop  # noqa: E402
from app.rag import trechos as mod_trechos  # noqa: E402
from app.rag.embeddings import EmbedderLexical  # noqa: E402
from app.rag.indice import IndiceVetorial  # noqa: E402

# (pergunta, id do trecho que precisa aparecer)
DOURADOS = [
    # 2026-08-27: perguntou a versao do PG ao usuario. A resposta estava no
    # codigo do worker o tempo todo.
    ("qual a versao do postgresql desse backup?", "worker:pgVersao"),
    ("o usuario nao sabe qual versao do pg gerou o dump", "worker:pgVersao"),
    # Tipo de origem decide o gerenciador (Firebird x Postgres x SQL Server).
    ("o tipo de origem e postgres ou firebird?", "worker:tipoOrigem"),
    # Fluxo de banco de origem.
    ("o cliente mandou um .fdb, e agora?",
     "prompt:BANCO DE ORIGEM (.fdb/.fbk/.gdb, .bak/.mdf/.ldf, .backup/.dump, .sql, .zip)"),
    # Desambiguar coluna com nome opaco pedindo print da tela.
    ("o usuario mandou um print da tela de cadastro", "prompt:QUANDO PEDIR PRINT DA TELA"),
]

# O QUE ESTE CONJUNTO NAO COBRE, de proposito:
# "quero migrar so os clientes, nao tudo" NAO recupera `worker:tabelas`, nem no
# lexico nem no neural. O motivo nao e' a busca: o texto do parametro ("tabelas
# selecionadas, separadas por virgula") descreve o FORMATO e nao a INTENCAO, e
# nenhum dos dois metodos pode inventar a ponte. O caminho para consertar e'
# enriquecer o trecho na origem, nao afrouxar o teste ate ele passar.


@pytest.fixture(scope="module")
def indice(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("indice") / "vetores.sqlite"
    ix = IndiceVetorial(caminho, embedder=EmbedderLexical())
    ix.reindexar(mod_trechos.coletar(loop.IDENTIDADE))
    return ix


@pytest.mark.parametrize(("pergunta", "id_esperado"), DOURADOS)
def test_recupera_o_trecho_que_responde(indice, pergunta, id_esperado):
    achados = indice.buscar(pergunta, k=6)
    ids = [a.trecho.id for a in achados]
    assert id_esperado in ids, f"esperava {id_esperado} no top-6, veio {ids}"


def test_parametro_automatico_avisa_para_nao_perguntar(indice):
    achado = next(a for a in indice.buscar("versao do postgres", k=8)
                  if a.trecho.id == "worker:pgVersao")
    assert "nao pergunte ao usuario" in achado.trecho.texto.lower()


def test_busca_vazia_nao_quebra(indice):
    assert indice.buscar("") == []
    assert indice.buscar("   ") == []


def test_reindexar_e_incremental(indice):
    """Reiniciar o agente nao pode recalcular embedding de trecho intocado."""
    resultado = indice.reindexar(mod_trechos.coletar(loop.IDENTIDADE))
    assert resultado["recalculados"] == 0
    assert resultado["total"] > 100


def test_sem_indice_o_prompt_volta_inteiro(monkeypatch):
    """Degradacao segura: RAG e' otimizacao, nao requisito.

    Se o indice nao subir, a MIA precisa continuar sabendo tudo — mais cara,
    nunca mais burra.
    """
    from app.rag import contexto

    monkeypatch.setattr(contexto, "_indice", None)
    assert contexto.recuperar("qualquer coisa") == ""
    assert loop.montar_system_prompt("qualquer coisa") == loop._prompt_completo()


def test_com_indice_o_prompt_encolhe_e_mantem_o_nucleo(monkeypatch, tmp_path):
    from app import prompt_secoes
    from app.rag import contexto

    ix = IndiceVetorial(tmp_path / "v.sqlite", embedder=EmbedderLexical())
    ix.reindexar(mod_trechos.coletar(loop.IDENTIDADE))
    monkeypatch.setattr(contexto, "_indice", ix)

    montado = loop.montar_system_prompt("qual a versao do postgresql desse backup?")

    assert len(montado) < len(loop._prompt_completo())
    # O ganho nao pode custar regra: o nucleo vai inteiro, sempre.
    assert prompt_secoes.montar_nucleo(loop.IDENTIDADE) in montado
    assert "pgVersao" in montado


def test_bloco_recuperado_respeita_o_teto_de_caracteres(monkeypatch, tmp_path):
    from app.rag import contexto

    ix = IndiceVetorial(tmp_path / "v.sqlite", embedder=EmbedderLexical())
    ix.reindexar(mod_trechos.coletar(loop.IDENTIDADE))
    monkeypatch.setattr(contexto, "_indice", ix)

    bloco = contexto.recuperar("migracao de banco firebird", limite_chars=500)
    assert len(bloco) < 1200  # 500 de trechos + o cabecalho explicativo
