from domain.sanitizacao.estrategias.encoding import decodificar_legado


def test_string_ja_decodificada_passa_direto():
    assert decodificar_legado("São Paulo") == "São Paulo"


def test_none_vira_string_vazia():
    assert decodificar_legado(None) == ""


def test_decodifica_bytes_cp1252_com_acentuacao():
    # Arrange: "São Paulo" gravado como CP1252 (o Windows legado do Firebird)
    bruto = "São Paulo".encode("cp1252")

    # Act
    resultado = decodificar_legado(bruto)

    # Assert
    assert resultado == "São Paulo"


def test_nunca_lanca_excecao_para_byte_invalido():
    # Arrange: 0xFF isolado nao e' uma sequencia valida em varios encodings
    bruto = b"Rua Teste \xff"

    # Act / Assert: deve decodificar sem lancar, modo leniente
    resultado = decodificar_legado(bruto)
    assert "Rua Teste" in resultado
