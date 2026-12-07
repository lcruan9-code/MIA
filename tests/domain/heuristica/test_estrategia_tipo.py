from domain.heuristica.estrategias.tipo import inferir_tipo_por_nome_coluna, score_tipo


def test_infere_inteiro_para_prefixo_id_ou_codigo():
    assert inferir_tipo_por_nome_coluna("id_fornecedor") == "inteiro"
    assert inferir_tipo_por_nome_coluna("codigo_municipio") == "inteiro"
    assert inferir_tipo_por_nome_coluna("cod_cest") == "inteiro"


def test_infere_decimal_para_tokens_monetarios():
    assert inferir_tipo_por_nome_coluna("valor_venda") == "decimal"
    assert inferir_tipo_por_nome_coluna("vlr_conta") == "decimal"
    assert inferir_tipo_por_nome_coluna("aliq_pis_saida") == "decimal"


def test_infere_data_para_prefixo_dt():
    assert inferir_tipo_por_nome_coluna("dt_venc") == "data"


def test_infere_booleano_para_nomes_conhecidos():
    assert inferir_tipo_por_nome_coluna("ativo") == "booleano"
    assert inferir_tipo_por_nome_coluna("status") == "booleano"


def test_infere_texto_como_padrao():
    assert inferir_tipo_por_nome_coluna("bairro") == "texto"


def test_score_tipo_identico_e_um():
    assert score_tipo("texto", "texto") == 1.0


def test_score_tipo_compatibilidade_parcial_documento_texto():
    assert score_tipo("documento", "texto") == 0.7


def test_score_tipo_incompativel_usa_score_baixo_padrao():
    assert score_tipo("data", "texto") == 0.3
