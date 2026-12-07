import pytest

from application.use_cases.mapear_planilha import (
    EntidadeExcelDesconhecida,
    mapear_cabecalhos_planilha,
)


def test_mapear_cabecalhos_planilha_produto_com_nomes_reais():
    # Arrange: cabecalhos parecidos com o PROD-ITENS.xlsx real que gerou o bug original
    cabecalhos = ["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque", "Unidade"]

    # Act
    propostas = {p.campo: p for p in mapear_cabecalhos_planilha("produto", cabecalhos)}

    # Assert: os campos centrais devem casar com score alto (auto-aceito)
    assert propostas["codigo"].coluna_origem == "Codigo"
    assert propostas["descricao"].coluna_origem == "Descricao"
    assert propostas["ncm"].coluna_origem == "NCM"
    assert propostas["preco_venda"].coluna_origem == "Preco Venda"
    assert propostas["estoque"].coluna_origem == "Estoque"
    assert propostas["unidade"].coluna_origem == "Unidade"
    assert propostas["preco_venda"].classificacao == "auto_aceito"


def test_mapear_cabecalhos_planilha_entidade_desconhecida_falha_alto():
    with pytest.raises(EntidadeExcelDesconhecida):
        mapear_cabecalhos_planilha("fornecedor", ["nome"])


def test_mapear_cabecalhos_planilha_cliente():
    cabecalhos = ["Nome", "CPF/CNPJ", "Telefone", "Bairro", "Cidade", "UF"]

    propostas = {p.campo: p for p in mapear_cabecalhos_planilha("cliente", cabecalhos)}

    assert propostas["nome"].coluna_origem == "Nome"
    assert propostas["telefone"].coluna_origem == "Telefone"
    assert propostas["bairro"].coluna_origem == "Bairro"


def test_mapear_cabecalhos_planilha_receber():
    cabecalhos = ["Cliente Codigo", "Valor Parcela", "Data Vencimento", "Documento"]

    propostas = {p.campo: p for p in mapear_cabecalhos_planilha("receber", cabecalhos)}

    assert propostas["cliente_codigo"].coluna_origem == "Cliente Codigo"
    assert propostas["valor"].coluna_origem == "Valor Parcela"
    assert propostas["vencimento"].coluna_origem == "Data Vencimento"
