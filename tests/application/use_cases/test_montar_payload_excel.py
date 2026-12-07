import pytest

from application.use_cases.montar_payload_excel import (
    PayloadExcelVazio,
    montar_payload,
    montar_registros,
)
from domain.entidades.entidade import Entidade


def test_montar_registros_aplica_mapeamento_campo_para_cabecalho():
    # Arrange
    linhas = [
        {"Codigo": "001", "Descricao": "Parafuso", "Preco Venda": "1,50"},
        {"Codigo": "002", "Descricao": "Porca", "Preco Venda": "0,80"},
    ]
    mapeamento = {"codigo": "Codigo", "descricao": "Descricao", "preco_venda": "Preco Venda"}

    # Act
    registros = montar_registros(linhas, mapeamento)

    # Assert
    assert registros == [
        {"codigo": "001", "descricao": "Parafuso", "preco_venda": "1,50"},
        {"codigo": "002", "descricao": "Porca", "preco_venda": "0,80"},
    ]


def test_montar_registros_converte_numero_para_string():
    # Arrange: openpyxl devolve numero como int/float, worker exige string
    linhas = [{"Estoque": 100, "Preco": 12.5}]
    mapeamento = {"estoque": "Estoque", "preco_venda": "Preco"}

    # Act
    registros = montar_registros(linhas, mapeamento)

    # Assert
    assert registros == [{"estoque": "100", "preco_venda": "12.5"}]


def test_montar_registros_ignora_campo_ausente_ou_vazio_na_linha():
    linhas = [{"Codigo": "001", "NCM": None, "Descricao": ""}]
    mapeamento = {"codigo": "Codigo", "ncm": "NCM", "descricao": "Descricao"}

    registros = montar_registros(linhas, mapeamento)

    assert registros == [{"codigo": "001"}]


def test_montar_registros_ignora_campo_do_mapeamento_sem_cabecalho_correspondente():
    linhas = [{"Codigo": "001"}]
    # "preco_venda" mapeado para um cabecalho que nao existe na linha
    mapeamento = {"codigo": "Codigo", "preco_venda": "Coluna Que Nao Existe"}

    registros = montar_registros(linhas, mapeamento)

    assert registros == [{"codigo": "001"}]


def test_montar_payload_com_apenas_produtos():
    payload = montar_payload(produtos=[{"nome": "x"}])
    assert payload == {"produtos": [{"nome": "x"}]}


def test_montar_payload_com_produtos_e_clientes():
    payload = montar_payload(produtos=[{"nome": "x"}], clientes=[{"nome": "y"}])
    assert set(payload) == {"produtos", "clientes"}


def test_montar_payload_vazio_falha_alto():
    with pytest.raises(PayloadExcelVazio):
        montar_payload()

    with pytest.raises(PayloadExcelVazio):
        montar_payload(produtos=[], clientes=[])


def test_montar_registros_aplica_sanitizacao_declarada_na_entidade():
    # Arrange: entidade com campo "ncm" cuja sanitizacao e' remover_pontuacao
    # e campo "telefone" cuja sanitizacao e' telefone — achado real de code
    # review: sem passar `entidade`, isso ia cru pro worker.
    entidade = Entidade.de_dict(
        "produto",
        {
            "campos": {
                "ncm": {"tipo": "texto", "sanitizacao": "remover_pontuacao"},
                "telefone": {"tipo": "texto", "sanitizacao": "telefone"},
                "nome": {"tipo": "texto"},  # sem sanitizacao — passa direto
            }
        },
    )
    linhas = [{"NCM": "7318.15,00", "Fone": "(75) 91234-5678", "Nome": "Produto X"}]
    mapeamento = {"ncm": "NCM", "telefone": "Fone", "nome": "Nome"}

    # Act
    registros = montar_registros(linhas, mapeamento, entidade=entidade)

    # Assert
    assert registros == [{"ncm": "73181500", "telefone": "75912345678", "nome": "Produto X"}]


def test_montar_registros_sem_entidade_nao_sanitiza_nada():
    # Compatibilidade: entidade e' opcional — comportamento antigo preservado
    linhas = [{"NCM": "7318.15,00"}]
    registros = montar_registros(linhas, {"ncm": "NCM"})
    assert registros == [{"ncm": "7318.15,00"}]
