"""Golden dataset da Fase 1: garante que base_conhecimento/host.json e' valido
e carrega no formato que domain/entidades espera. Se alguem editar o JSON a
mao e quebrar o formato, o teste falha aqui, antes de virar bug no motor
heuristico.
"""
import json
from pathlib import Path

from domain.entidades.entidade import Entidade

CAMINHO_HOST = Path(__file__).resolve().parent.parent / "base_conhecimento" / "host.json"


def _carregar_host() -> dict:
    with CAMINHO_HOST.open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def test_host_json_existe_e_e_json_valido():
    dados = _carregar_host()
    assert dados["sistema"] == "host"


def test_host_json_tem_as_entidades_do_roadmap():
    # Arrange / Act
    dados = _carregar_host()

    # Assert: as 12 entidades migraveis documentadas no contexto.MD original
    esperadas = {
        "ncm", "cest", "categoria", "fabricante", "unidade", "produto",
        "fornecedor", "cliente", "pagar", "receber",
    }
    assert esperadas.issubset(set(dados["entidades"]))


def test_entidades_com_campos_carregam_via_entidade_de_dict():
    # Arrange
    dados = _carregar_host()

    # Act / Assert: qualquer entidade que declare "campos" deve montar sem erro
    for nome, dados_entidade in dados["entidades"].items():
        if "campos" not in dados_entidade:
            continue
        entidade = Entidade.de_dict(nome, dados_entidade)
        assert entidade.nome == nome
        assert set(entidade.campos) == set(dados_entidade["campos"])


def test_produto_depende_das_entidades_de_apoio_ja_migradas_antes():
    # Arrange / Act
    dados = _carregar_host()

    # Assert: ordem topologica minima documentada no plano (secao 10)
    depende_de = set(dados["entidades"]["produto"]["depende_de"])
    assert {"ncm", "cest", "categoria", "fabricante", "unidade"}.issubset(depende_de)
