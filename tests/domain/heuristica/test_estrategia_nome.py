from domain.heuristica.estrategias.nome import melhor_similaridade, normalizar, similaridade


def test_normalizar_baixa_caixa_e_troca_separadores_por_underscore():
    assert normalizar("Codigo Municipio") == "codigo_municipio"
    assert normalizar("codigo_municipio") == "codigo_municipio"
    assert normalizar("  FONE  ") == "fone"


def test_similaridade_nomes_identicos_e_um():
    assert similaridade("telefone", "telefone") == 1.0


def test_similaridade_nomes_totalmente_diferentes_e_baixa():
    assert similaridade("telefone", "xyzabc") < 0.3


def test_melhor_similaridade_escolhe_o_maior_entre_sinonimos():
    resultado = melhor_similaridade("FONE", ("telefone", "fone", "celular"))
    assert resultado == 1.0


def test_melhor_similaridade_sem_candidatos_e_zero():
    assert melhor_similaridade("qualquer", ()) == 0.0
