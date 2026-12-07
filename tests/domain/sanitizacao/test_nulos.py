from domain.sanitizacao.estrategias.nulos import aplicar_padrao_nulo


def test_valor_nao_nulo_passa_direto():
    assert aplicar_padrao_nulo(12.5, "monetario") == 12.5


def test_nulo_monetario_vira_zero_ponto_zero():
    # Arrange / Act
    resultado = aplicar_padrao_nulo(None, "monetario")

    # Assert
    assert resultado == 0.0


def test_nulo_inteiro_vira_zero():
    assert aplicar_padrao_nulo(None, "inteiro") == 0


def test_nulo_texto_vira_string_vazia():
    assert aplicar_padrao_nulo(None, "texto") == ""


def test_nulo_de_tipo_desconhecido_fica_none_em_vez_de_inventar_padrao():
    assert aplicar_padrao_nulo(None, "tipo_nao_mapeado") is None


def test_valor_zero_nao_e_tratado_como_nulo():
    # zero e' um valor valido, diferente de None — nao deve ser substituido
    assert aplicar_padrao_nulo(0, "inteiro") == 0
