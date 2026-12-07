from domain.sanitizacao.estrategias.pontuacao import remover_pontuacao


def test_remove_virgula_e_ponto():
    assert remover_pontuacao("7318.15,00") == "73181500"


def test_aplica_trim():
    assert remover_pontuacao("  73181500  ") == "73181500"


def test_none_vira_string_vazia():
    assert remover_pontuacao(None) == ""


def test_string_vazia_permanece_vazia():
    assert remover_pontuacao("") == ""


def test_sem_pontuacao_passa_direto():
    assert remover_pontuacao("73181500") == "73181500"
