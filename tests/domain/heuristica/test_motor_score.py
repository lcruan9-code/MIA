from domain.entidades.campo import Campo
from domain.heuristica.motor_score import calcular_score, melhor_coluna_para_campo
from domain.heuristica.threshold import classificar, AUTO_ACEITO, DESCARTADO, REVISAO_HUMANA


def test_calcular_score_nome_identico_fica_alto():
    # Arrange
    campo = Campo.de_dict("telefone", {"sinonimos": ["fone", "telefone"], "tipo": "texto"})

    # Act
    resultado = calcular_score(campo, "telefone")

    # Assert
    assert resultado.score >= 0.85
    assert resultado.coluna_origem == "telefone"


def test_calcular_score_nome_sem_relacao_fica_baixo():
    # Arrange
    campo = Campo.de_dict("cnpj_cpf", {"sinonimos": ["cnpj", "cpf"], "tipo": "documento"})

    # Act
    resultado = calcular_score(campo, "bairro")

    # Assert
    assert resultado.score < 0.5


def test_melhor_coluna_para_campo_escolhe_a_de_maior_score():
    # Arrange
    campo = Campo.de_dict("id_cidade", {"sinonimos": ["codigo_municipio"], "tipo": "fk_externa"})
    colunas = ["bairro", "codigo_municipio", "email"]

    # Act
    resultado = melhor_coluna_para_campo(campo, colunas)

    # Assert
    assert resultado is not None
    assert resultado.coluna_origem == "codigo_municipio"


def test_melhor_coluna_para_campo_sem_colunas_devolve_none():
    campo = Campo.de_dict("qualquer", {"tipo": "texto"})
    assert melhor_coluna_para_campo(campo, []) is None


def test_threshold_classifica_conforme_faixas_do_plano():
    assert classificar(0.9) == AUTO_ACEITO
    assert classificar(0.85) == AUTO_ACEITO
    assert classificar(0.6) == REVISAO_HUMANA
    assert classificar(0.5) == REVISAO_HUMANA
    assert classificar(0.2) == DESCARTADO
