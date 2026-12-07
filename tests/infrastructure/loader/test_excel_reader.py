import pytest
from openpyxl import Workbook

from infrastructure.loader.excel_reader import ArquivoExcelInvalido, LeitorExcel


def _criar_planilha_produtos(caminho) -> None:
    workbook = Workbook()
    aba = workbook.active
    aba.title = "Produtos"
    aba.append(["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque"])
    aba.append(["001", "Parafuso 3mm", "73181500", 1.5, 100])
    aba.append(["002", "Porca 3mm", "73182100", 0.8, 200])
    workbook.save(caminho)


def test_connect_falha_alto_para_arquivo_inexistente(tmp_path):
    leitor = LeitorExcel(tmp_path / "nao_existe.xlsx")
    with pytest.raises(ArquivoExcelInvalido):
        leitor.connect()


def test_connect_falha_alto_para_arquivo_que_nao_e_excel(tmp_path):
    # Arrange: arquivo de texto puro com extensao .xlsx — nao e' um Excel de verdade
    caminho = tmp_path / "nao_e_excel.xlsx"
    caminho.write_text("isso nao e' um xlsx", encoding="utf-8")

    leitor = LeitorExcel(caminho)

    with pytest.raises(ArquivoExcelInvalido):
        leitor.connect()


def test_fluxo_completo_leitura_de_planilha_real(tmp_path):
    # Arrange
    caminho = tmp_path / "produtos.xlsx"
    _criar_planilha_produtos(caminho)
    leitor = LeitorExcel(caminho)
    leitor.connect()

    # Act / Assert: abas
    assert leitor.get_tables() == ["Produtos"]

    # Act / Assert: cabecalho
    colunas = leitor.get_columns("Produtos")
    nomes_coluna = [c["nome"] for c in colunas]
    assert nomes_coluna == ["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque"]

    # Act / Assert: amostra
    amostra = leitor.sample_data("Produtos")
    assert len(amostra) == 2
    assert amostra[0]["Codigo"] == "001"
    assert amostra[0]["Descricao"] == "Parafuso 3mm"
    assert amostra[1]["NCM"] == "73182100"


def test_sample_data_respeita_o_limite(tmp_path):
    # Arrange
    caminho = tmp_path / "muitas_linhas.xlsx"
    workbook = Workbook()
    aba = workbook.active
    aba.append(["codigo"])
    for i in range(50):
        aba.append([str(i)])
    workbook.save(caminho)

    leitor = LeitorExcel(caminho)
    leitor.connect()

    # Act
    amostra = leitor.sample_data("Sheet", limite=5)

    # Assert
    assert len(amostra) == 5


def test_sample_data_pula_linhas_totalmente_vazias(tmp_path):
    # Arrange
    caminho = tmp_path / "com_linha_vazia.xlsx"
    workbook = Workbook()
    aba = workbook.active
    aba.append(["codigo"])
    aba.append(["001"])
    aba.append([None])
    aba.append(["002"])
    workbook.save(caminho)

    leitor = LeitorExcel(caminho)
    leitor.connect()

    # Act
    amostra = leitor.sample_data("Sheet")

    # Assert
    assert len(amostra) == 2
    assert [linha["codigo"] for linha in amostra] == ["001", "002"]


def test_get_columns_de_aba_inexistente_falha_alto(tmp_path):
    caminho = tmp_path / "produtos.xlsx"
    _criar_planilha_produtos(caminho)
    leitor = LeitorExcel(caminho)
    leitor.connect()

    with pytest.raises(ArquivoExcelInvalido):
        leitor.get_columns("AbaQueNaoExiste")


def test_get_tables_antes_de_connect_falha_alto(tmp_path):
    leitor = LeitorExcel(tmp_path / "qualquer.xlsx")
    with pytest.raises(ArquivoExcelInvalido):
        leitor.get_tables()


def test_todas_as_linhas_le_a_planilha_inteira_sem_limite(tmp_path):
    # Arrange
    caminho = tmp_path / "muitas_linhas.xlsx"
    workbook = Workbook()
    aba = workbook.active
    aba.append(["codigo"])
    for i in range(50):
        aba.append([str(i)])
    workbook.save(caminho)

    leitor = LeitorExcel(caminho)
    leitor.connect()

    # Act
    todas = leitor.todas_as_linhas("Sheet")

    # Assert: sem limite nenhum, ao contrario de sample_data
    assert len(todas) == 50


def test_todas_as_linhas_tambem_pula_linhas_vazias(tmp_path):
    caminho = tmp_path / "com_linha_vazia.xlsx"
    workbook = Workbook()
    aba = workbook.active
    aba.append(["codigo"])
    aba.append(["001"])
    aba.append([None])
    aba.append(["002"])
    workbook.save(caminho)

    leitor = LeitorExcel(caminho)
    leitor.connect()

    todas = leitor.todas_as_linhas("Sheet")

    assert [linha["codigo"] for linha in todas] == ["001", "002"]
