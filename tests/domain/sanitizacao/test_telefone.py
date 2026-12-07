"""Casos reais documentados no worker-java (StepBase.limparTelefone, sistema HOST)."""
from domain.sanitizacao.estrategias.telefone import extrair_numeros, limpar_telefone


def test_extrai_somente_digitos_de_texto_livre():
    # Arrange
    bruto = "(75) 9-1234.5678"

    # Act
    resultado = extrair_numeros(bruto)

    # Assert
    assert resultado == "75912345678"


def test_extrai_numeros_retorna_vazio_para_none():
    assert extrair_numeros(None) == ""


def test_limpar_telefone_retorna_vazio_para_none_ou_vazio():
    assert limpar_telefone(None, 14) == ""
    assert limpar_telefone("", 14) == ""


def test_limpar_telefone_numero_simples_com_ddd():
    # Arrange
    bruto = "(75) 91234-5678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "75912345678"


def test_limpar_telefone_remove_marcador_0xx_entre_parenteses():
    # Arrange: placeholder de "DDD desconhecido" deixado por sistema legado
    bruto = "(0xx)91234-5678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert: sem o marcador, sobra so o numero — sem DDD porque o legado nao tinha
    assert resultado == "912345678"


def test_limpar_telefone_remove_marcador_xx9_com_hifen():
    # Arrange
    bruto = "(XX)9-1234-5678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "12345678"


def test_limpar_telefone_preserva_0800_sem_remover_zero_inicial():
    # Arrange
    bruto = "0800 123 4567"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "08001234567"


def test_limpar_telefone_remove_zero_de_discagem_nacional_antiga():
    # Arrange: 0 + DDD + numero, mais de 10 digitos ao todo
    bruto = "075912345678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "75912345678"


def test_limpar_telefone_remove_ddd_duplicado():
    # Arrange: "7575912345678" -> DDD 75 repetido antes do numero
    bruto = "7575912345678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "75912345678"


def test_limpar_telefone_mantem_apenas_ultimos_onze_digitos_em_excesso():
    # Arrange: numero com lixo extra na frente, sem ser DDD duplicado nem 0800
    bruto = "999975912345678"

    # Act
    resultado = limpar_telefone(bruto, 14)

    # Assert
    assert resultado == "75912345678"
    assert len(resultado) == 11


def test_limpar_telefone_trunca_ao_tamanho_maximo_da_coluna():
    # Arrange
    bruto = "75912345678"

    # Act
    resultado = limpar_telefone(bruto, 8)

    # Assert: nunca estoura o "Data truncation" do MySQL
    assert resultado == "75912345"
    assert len(resultado) == 8
