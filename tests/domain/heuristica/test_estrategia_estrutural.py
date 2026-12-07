from domain.heuristica.estrategias.estrutural import score_estrutural


def test_campo_fk_com_coluna_com_cara_de_fk_pontua_alto():
    assert score_estrutural("fk_externa", "codigo_municipio") == 1.0


def test_campo_fk_com_coluna_sem_cara_de_fk_pontua_baixo():
    assert score_estrutural("fk_interna", "nome_produto") == 0.3


def test_campo_comum_com_coluna_com_cara_de_fk_penaliza_um_pouco():
    assert score_estrutural("texto", "id_produto") == 0.4


def test_campo_comum_com_coluna_comum_e_neutro():
    assert score_estrutural("texto", "bairro") == 0.7
