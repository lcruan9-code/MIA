"""Identificar o campo pelos VALORES — o que destrava sistema desconhecido.

Nome de coluna abreviado nao se resolve por dicionario. Estes testes usam os
formatos que aparecem de verdade em ERP brasileiro, incluindo os dois enganos
que ja' custaram caro: timestamp do Firebird virando "nome do produto" e NCM
virando CEP.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import perfil_semantico as ps  # noqa: E402


def test_digito_verificador_de_gtin():
    assert ps.gtin_valido("7891000100103")
    assert ps.gtin_valido("7894900011517")
    # Mesmo tamanho, DV errado: e' o que separa codigo de barras de numero solto.
    assert not ps.gtin_valido("7891000100104")
    assert not ps.gtin_valido("1234567890123")


def test_digito_verificador_de_cnpj_e_cpf():
    assert ps.cnpj_valido("11.222.333/0001-81")
    assert not ps.cnpj_valido("11.222.333/0001-82")
    assert not ps.cnpj_valido("11.111.111/1111-11")
    assert ps.cpf_valido("529.982.247-25")
    assert not ps.cpf_valido("529.982.247-26")


def test_coluna_de_barras_e_reconhecida_mesmo_com_nome_opaco():
    perfil = ps.perfilar_coluna(
        "ean", ["7891000100103", "7894900011517", "7896004000336"]
    )
    assert perfil["tipo"] == "codigo_de_barras"
    assert perfil["campo_do_lc_sugerido"] == "codigo_barras"
    assert perfil["confianca"] == 1.0


def test_timestamp_do_firebird_e_data_e_nao_descricao():
    """`2021-08-02 10:59:32.308` sem os milissegundos no regex caia no ramo de
    texto, e a coluna DATACAD foi rotulada como nome do produto."""
    perfil = ps.perfilar_coluna(
        "DATACAD",
        ["2021-08-02 10:59:32.308", "2021-08-02 11:05:31.424", "2021-08-03 09:00:00.001"],
    )
    assert perfil["tipo"] == "data"
    assert "campo_do_lc_sugerido" not in perfil


def test_data_iso_nao_e_confundida_com_cep():
    """Precedencia quebrada no `and/or` fazia 8 digitos de data passarem por CEP."""
    assert not ps._e_cep("2020-05-13")
    assert ps._e_cep("66000-000")
    assert ps._e_cep("66000000")


def _tabela(colunas, linhas):
    return ps.perfilar_tabela(colunas, [list(l) for l in linhas])


def test_oito_digitos_vira_ncm_em_tabela_de_produto():
    r = _tabela(
        ["dscr", "ean", "vlr", "cod8"],
        [
            ["CERVEJA BOHEMIA PURO MALT", "7891000100103", "8.49", "22030000"],
            ["HEINEKEN LONG NECK 330ML", "7894900011517", "12.50", "22030000"],
            ["SKARLOFF ICE LONG NECK 275", "7896004000336", "9.90", "22089000"],
        ],
    )
    assert "produto" in r["parece_ser"]
    assert r["campos_sugeridos"]["ncm"][0]["coluna"] == "cod8"


def test_oito_digitos_vira_cep_em_tabela_de_pessoa():
    r = _tabela(
        ["fn", "cnpj", "fone", "cod8"],
        [
            ["MERCADO CENTRAL LTDA", "11.222.333/0001-81", "(91) 3222-1234", "66000000"],
            ["PADARIA DO JOAO ME", "34.028.316/0001-03", "(91) 3333-4455", "66010000"],
            ["FARMACIA SAO JOSE SA", "45.997.418/0001-53", "(91) 3444-5566", "66020000"],
        ],
    )
    assert "pessoa" in r["parece_ser"]
    assert r["campos_sugeridos"]["cep"][0]["coluna"] == "cod8"


def test_oito_digitos_ambiguo_pede_confirmacao_em_vez_de_chutar():
    r = _tabela(
        ["ref", "cod8"],
        [["ABC", "22030000"], ["DEF", "66000000"], ["GHI", "12345678"]],
    )
    ambiguas = [c for c in r["colunas"] if c.get("precisa_confirmacao")]
    assert [c["coluna"] for c in ambiguas] == ["cod8"]


def test_descricao_com_preco_NAO_basta_para_dizer_que_e_produto():
    """Regra revista em 2026-08-27, depois de um erro na frente do usuario.

    Eu tinha aceitado "descricao + dinheiro" como assinatura de produto, para
    cobrir ERP que guarda o codigo de barras noutra tabela. O efeito colateral
    apareceu na tabela `cli` do MiCROTEC: cliente tem limite de credito e saldo,
    seis colunas de dinheiro — e foi classificada como PRODUTO. Toda tabela de
    ERP tem valor; valor nao distingue nada. O que distingue e' o marcador
    exclusivo: codigo de barras ou NCM.
    """
    r = _tabela(
        ["especi", "vlrvenda"],
        [
            ["CERVEJA BOHEMIA PURO MALT", "8.49"],
            ["HEINEKEN LONG NECK 330ML", "12.50"],
            ["SKARLOFF ICE LONG NECK 275", "9.90"],
        ],
    )
    assert r["parece_ser"] == ["indefinido"]

    # Com o NCM junto, ai' sim: NCM so' aparece em produto.
    com_ncm = _tabela(
        ["especi", "vlrvenda", "cod8"],
        [
            ["CERVEJA BOHEMIA PURO MALT", "8.49", "22030000"],
            ["HEINEKEN LONG NECK 330ML", "12.50", "22030000"],
            ["SKARLOFF ICE LONG NECK 275", "9.90", "22089000"],
        ],
    )
    assert "produto" in com_ncm["parece_ser"]


def test_campo_com_varias_candidatas_ordena_por_preenchimento():
    """`fone`, `fone2`, `cell2`: todas telefone. A principal e' a mais preenchida —
    um dict simples guardava a ULTIMA e elegia a coluna quase vazia."""
    # cell2 precisa de valores suficientes para ser CLASSIFICADA (abaixo de 3
    # a coluna fica "indefinido" e nem entra na disputa) e ainda assim ter
    # menos preenchimento que `fone`.
    r = _tabela(
        ["fone", "cell2"],
        [
            ["(91) 3222-1234", ""],
            ["(91) 3333-4455", ""],
            ["(91) 3444-5566", "(91) 98888-7777"],
            ["(91) 3555-6677", "(91) 97777-6666"],
            ["(91) 3666-7788", "(91) 96666-5555"],
            ["(91) 3777-8899", ""],
        ],
    )
    candidatas = r["campos_sugeridos"]["telefone"]
    assert candidatas[0]["coluna"] == "fone"
    assert candidatas[0]["preenchimento"] > candidatas[1]["preenchimento"]


def test_poucos_valores_nao_viram_conclusao():
    assert ps.perfilar_coluna("x", ["1", ""])["tipo"] == "indefinido"
