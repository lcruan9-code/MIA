import pytest

from domain.entidades.campo import Campo
from domain.entidades.entidade import Entidade


def test_campo_de_dict_aplica_padroes_quando_chave_ausente():
    # Arrange
    dados = {"sinonimos": ["fone", "telefone"], "sanitizacao": "telefone", "peso": 0.7}

    # Act
    campo = Campo.de_dict("telefone", dados)

    # Assert
    assert campo.nome == "telefone"
    assert campo.sinonimos == ("fone", "telefone")
    assert campo.tipo == "texto"  # padrao quando o JSON nao especifica
    assert campo.sanitizacao == "telefone"
    assert campo.peso == 0.7
    assert campo.validacao is None


def test_entidade_de_dict_monta_campos_aninhados():
    # Arrange
    dados = {
        "sinonimos": ["clientes", "cliente"],
        "peso": 1.0,
        "campos": {
            "telefone": {"sinonimos": ["fone"], "sanitizacao": "telefone", "peso": 0.7},
            "documento": {"sinonimos": ["cpf", "cnpj"], "sanitizacao": "documento", "peso": 0.9},
        },
    }

    # Act
    entidade = Entidade.de_dict("cliente", dados)

    # Assert
    assert entidade.nome == "cliente"
    assert set(entidade.campos) == {"telefone", "documento"}
    assert entidade.campos["documento"].sanitizacao == "documento"


def test_entidade_de_dict_sem_campos_fica_vazia():
    entidade = Entidade.de_dict("vazio", {})
    assert entidade.campos == {}
    assert entidade.peso == 1.0


def test_entidade_campos_e_realmente_imutavel_nao_so_o_atributo():
    # Arrange
    entidade = Entidade.de_dict("cliente", {"campos": {"nome": {"tipo": "texto"}}})

    # Act / Assert: frozen=True so bloqueia reatribuir o atributo — um dict
    # comum dentro dele ainda seria mutavel via campos["x"]=... Isso testa
    # que o MappingProxyType fecha essa brecha de verdade.
    with pytest.raises(TypeError):
        entidade.campos["novo"] = Campo.de_dict("novo", {})
