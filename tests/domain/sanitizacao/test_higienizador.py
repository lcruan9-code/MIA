import pytest

from domain.sanitizacao.higienizador import EstrategiaDesconhecida, sanitizar


def test_sem_estrategia_devolve_valor_como_veio():
    assert sanitizar("qualquer coisa", None) == "qualquer coisa"


def test_estrategia_telefone_aplica_limpar_telefone():
    resultado = sanitizar("(75) 91234-5678", "telefone")
    assert resultado == "75912345678"


def test_estrategia_desconhecida_falha_alto_em_vez_de_passar_dado_sujo():
    with pytest.raises(EstrategiaDesconhecida):
        sanitizar("qualquer coisa", "estrategia_que_nao_existe")
