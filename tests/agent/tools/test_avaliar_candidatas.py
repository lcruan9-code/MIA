"""Escolher a tabela por EVIDENCIA nos dados, nao pelo nome que soa bem.

Incidente 2026-08-27: perguntada onde estavam os produtos, a MIA ofereceu seis
tabelas ordenadas por contagem de campos do schema. Cinco estavam vazias, a
certa nao estava na lista, e o usuario — testando de proposito — escolheu uma
vazia. Ela aceitou.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import avaliar_candidatas as ac  # noqa: E402

# `produtos` existe no schema e nao tem uma linha. `ibpt` tem NCM e descricao
# (tabela de tributacao). `pro` tem codigo de barras com DV valido.
DUMP = """
CREATE TABLE IF NOT EXISTS `produtos` (`id` int, `descricao` varchar(60), `preco` decimal(10,2));
CREATE TABLE IF NOT EXISTS `ibpt` (`id` int, `ncm` varchar(8), `descricao` varchar(60));
INSERT INTO `ibpt` (`id`, `ncm`, `descricao`) VALUES
(1,'22030000','CERVEJAS DE MALTE'),(2,'22011000','AGUAS MINERAIS NATURAIS'),
(3,'22089000','OUTRAS BEBIDAS ESPIRITUOSAS');
CREATE TABLE IF NOT EXISTS `pro` (`id` int, `ean` varchar(14), `dscr` varchar(60));
INSERT INTO `pro` (`id`, `ean`, `dscr`) VALUES
(1,'7891000100103','LEITE MOCA 395G'),(2,'7894900011517','COCA COLA 2L'),
(3,'7896004000336','BISCOITO RECHEADO 140G');
"""


@pytest.fixture
def dump(tmp_path):
    caminho = tmp_path / "sistema.sql"
    caminho.write_text(DUMP, encoding="utf-8")
    return caminho


def test_tabela_vazia_nao_entra_como_candidata(dump):
    r = ac.avaliar(dump, "produto")
    assert "produtos" not in [c["tabela"] for c in r["candidatas"]]
    assert "produtos" in r["existem_no_schema_mas_estao_vazias"]


def test_codigo_de_barras_pesa_mais_que_ncm(dump):
    """A tabela IBPT tem NCM e descricao e vencia a tabela de produto de verdade
    quando os campos eram apenas CONTADOS, sem peso."""
    r = ac.avaliar(dump, "produto")
    assert r["candidatas"][0]["tabela"] == "pro"
    assert "codigo_barras" in r["candidatas"][0]["campos_do_lc_encontrados"]


def test_conferir_recusa_a_escolha_do_usuario_quando_a_tabela_esta_vazia(dump):
    r = ac.conferir_escolha(dump, "produto", "produtos")
    assert r["confirmada"] is False
    assert r["motivo"] == "sem_dados"
    assert "esta vazia" in r["o_que_dizer_ao_usuario"]
    # Nao basta recusar: tem que apontar a saida.
    assert r["sugestao"][0]["tabela"] == "pro"


def test_conferir_aceita_a_tabela_que_se_sustenta(dump):
    r = ac.conferir_escolha(dump, "produto", "pro")
    assert r["confirmada"] is True
    assert r["colunas_por_campo"]["codigo_barras"] == "ean"


def test_declara_que_cliente_e_fornecedor_sao_indistinguiveis_nos_dados(dump):
    """Honestidade sobre o limite: essa e' a unica pergunta que precisa do usuario."""
    assert "MESMA assinatura" in (ac.avaliar(dump, "cliente")["limite_honesto"] or "")
    assert ac.avaliar(dump, "produto")["limite_honesto"] is None


def test_dump_so_com_estrutura_avisa_em_vez_de_devolver_vazio(tmp_path):
    caminho = tmp_path / "so_schema.sql"
    caminho.write_text("CREATE TABLE IF NOT EXISTS `x` (`id` int);", encoding="utf-8")
    r = ac.avaliar(caminho, "produto")
    assert r["erro"] == "nenhuma_tabela_com_dado"


def test_avaliacao_termina_em_tempo_de_conversa(dump):
    """Guarda de desempenho, nao de estetica.

    A primeira versao levava 120 SEGUNDOS no dump real de 112 MB: 74 tabelas
    perfiladas, e cada um dos 12 detectores refazendo normalizacao unicode e
    extracao de digitos no mesmo valor. Numa conversa isso e' inutilizavel — o
    usuario fica olhando a tela. Se alguem reintroduzir trabalho por-detector,
    este teste nao pega o numero absoluto, mas o proximo abaixo pega a causa.
    """
    import time

    inicio = time.monotonic()
    ac.avaliar(dump, "produto")
    assert time.monotonic() - inicio < 5.0


def test_feicoes_do_valor_sao_calculadas_uma_vez_so():
    """A causa raiz dos 120s: cada detector refazia o trabalho do anterior."""
    from app.tools import perfil_semantico as ps

    v = ps._Valor(" 7891000100103 ")
    assert v.digitos == "7891000100103"
    assert v.so_digitos is True
    assert v.tem_arroba is False
    # Todo detector precisa declarar a guarda barata; sem ela o teste caro roda
    # em valor que nao tem a menor chance de casar.
    assert all(len(d) == 4 and callable(d[3]) for d in ps.DETECTORES)
