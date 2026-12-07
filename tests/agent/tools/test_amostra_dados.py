"""Descoberta de coluna pelo valor — o metodo que substitui o palpite."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import amostra_dados as ad  # noqa: E402

# Formato real do dump do MiCROTEC: IF NOT EXISTS, lista de colunas no INSERT,
# e as tuplas em linhas separadas ate o `;`.
DUMP = """/*!40101 SET NAMES utf8 */;
CREATE TABLE IF NOT EXISTS `pro` (
  `id` int(11) NOT NULL,
  `ean` varchar(14) DEFAULT NULL,
  `dscr` varchar(60) DEFAULT NULL,
  `vlr` decimal(10,2) DEFAULT NULL
);
INSERT INTO `pro` (`id`, `ean`, `dscr`, `vlr`) VALUES
(1, '7891000100103', 'LEITE MOCA 395G', 8.49),
(2, '7894900011517', 'COCA COLA 2L', 12.50),
(3, NULL, 'PAO FRANCES, KG', 18.90);
CREATE TABLE IF NOT EXISTS `vazia` (`id` int(11) NOT NULL);
"""


@pytest.fixture
def dump(tmp_path):
    caminho = tmp_path / "microtec.sql"
    caminho.write_text(DUMP, encoding="utf-8")
    return caminho


def test_le_todas_as_tabelas_mesmo_com_if_not_exists(dump):
    """`IF NOT EXISTS` engolia o nome e o dump virava 112 tabelas chamadas IF."""
    assert ad.tabelas_do_arquivo(dump) == ["pro", "vazia"]


def test_pega_as_colunas_do_proprio_insert(dump):
    colunas, linhas = ad._linhas_da_tabela(dump, "pro", 10)
    assert colunas == ["id", "ean", "dscr", "vlr"]
    assert len(linhas) == 3


def test_virgula_dentro_de_texto_nao_quebra_a_linha(dump):
    """'PAO FRANCES, KG' tem virgula; split(',') partiria o registro em dois."""
    _, linhas = ad._linhas_da_tabela(dump, "pro", 10)
    assert linhas[2][2] == "PAO FRANCES, KG"
    assert len(linhas[2]) == 4


def test_amostra_mostra_formato_e_nao_conteudo(dump):
    r = ad.amostrar(dump, "pro", [], linhas=3)
    formato = r["formato_por_coluna"]
    assert "COCA COLA 2L" not in str(formato), "amostra nao pode vazar o valor"
    assert "texto de" in formato["dscr"][0]
    assert formato["vlr"][0] == "decimal"


def test_valor_do_registro_prova_a_coluna(dump):
    """O que o humano faz: pega o produto da ficha e ve em que coluna ele esta."""
    r = ad.procurar(dump, "pro", [], {"nome": "COCA COLA 2L", "barras": "7891000100103"})

    assert r["achados"]["nome"][0]["coluna"] == "dscr"
    assert r["achados"]["nome"][0]["batidas_exatas"] == 1
    assert r["achados"]["barras"][0]["coluna"] == "ean"
    assert "nome -> dscr" in r["resumo"]


def test_valor_com_acento_e_caixa_diferente_ainda_casa(dump):
    r = ad.procurar(dump, "pro", [], {"nome": "coca-cola 2l"})
    assert r["achados"]["nome"][0]["coluna"] == "dscr"


def test_valor_que_nao_existe_nao_inventa_coluna(dump):
    r = ad.procurar(dump, "pro", [], {"nome": "PRODUTO INEXISTENTE XYZ"})
    assert r["achados"]["nome"] == []
    assert "Nenhum valor bateu exato" in r["resumo"]


def test_tabela_sem_dados_diz_isso(dump):
    assert ad.amostrar(dump, "vazia", ["id"])["linhas_encontradas"] == 0


DUMP_COM_MOVIMENTO = """
CREATE TABLE IF NOT EXISTS `pro` (`id` int, `cod` int, `dscr` varchar(60), `vnd` decimal(10,2));
INSERT INTO `pro` (`id`, `cod`, `dscr`, `vnd`) VALUES
(1, 6114, '#ESM.RISQ.CINT.PEROLA BL.8ML', 5.00);
CREATE TABLE IF NOT EXISTS `itns` (`id` int, `idpro` int, `vu` decimal(10,2));
INSERT INTO `itns` (`id`, `idpro`, `vu`) VALUES
(1, 6114, 5.00),(2, 6114, 5.00),(3, 6114, 5.00),(4, 6114, 5.00),(5, 6114, 5.00),
(6, 999, 5.00),(7, 998, 5.00),(8, 997, 5.00),(9, 996, 5.00),(10, 995, 5.00);
"""


@pytest.fixture
def dump_movimento(tmp_path):
    caminho = tmp_path / "microtec.sql"
    caminho.write_text(DUMP_COM_MOVIMENTO, encoding="utf-8")
    return caminho


def test_varre_o_banco_inteiro_sem_saber_a_tabela(dump_movimento):
    """O usuario nao sabe nome de tabela. Ele tem a ficha do produto — so' isso."""
    r = ad.varrer(dump_movimento, {"descricao": "#ESM.RISQ.CINT.PEROLA BL.8ML"})

    assert r["onde_cada_valor_esta"]["descricao"][0] == {
        "tabela": "pro", "coluna": "dscr", "ocorrencias": 1
    }


def test_valor_raro_vence_valor_repetido_na_escolha_da_tabela(dump_movimento):
    """O preco 5.00 e o codigo 6114 batem em `itns` (movimento) muitas vezes; a
    descricao bate UMA vez em `pro` (cadastro). Contar acertos sem pesar
    raridade elegia a tabela errada — foi o primeiro resultado desta funcao."""
    r = ad.varrer(
        dump_movimento,
        {"codigo": "6114", "descricao": "#ESM.RISQ.CINT.PEROLA BL.8ML", "venda": "5.00"},
    )

    assert r["tabela_mais_provavel"]["tabela"] == "pro"
    # `valores_distintivos` usa um limite ABSOLUTO (50 ocorrencias), util em dump
    # real; nesta fixture de 5 linhas os tres valores ficam abaixo dele. Quem
    # decide a tabela e' o peso continuo 1/ocorrencias, e ele aponta `pro`.
    assert "descricao" in r["tabela_mais_provavel"]["valores_distintivos"]
    # A descricao mora so' no cadastro; o codigo e o preco vazam para movimento.
    assert [x["tabela"] for x in r["onde_cada_valor_esta"]["descricao"]] == ["pro"]
    assert r["onde_cada_valor_esta"]["codigo"][0]["tabela"] == "itns"


def test_valor_inexistente_nao_inventa_tabela(dump_movimento):
    r = ad.varrer(dump_movimento, {"descricao": "PRODUTO QUE NAO EXISTE"})
    assert r["tabela_mais_provavel"] is None
    assert "Nenhum dos valores existe" in r["resumo"]


def test_sem_valores_recusa_em_vez_de_varrer_a_toa(dump_movimento):
    assert ad.varrer(dump_movimento, {})["erro"] == "sem_valores"
