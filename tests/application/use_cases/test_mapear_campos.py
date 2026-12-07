from application.use_cases.mapear_campos import mapear_entidade
from domain.entidades.entidade import Entidade


def test_mapear_entidade_produz_uma_proposta_por_campo():
    # Arrange
    entidade = Entidade.de_dict(
        "categoria",
        {
            "campos": {
                "nome": {"sinonimos": ["grupo"], "tipo": "texto"},
                "comissao": {"tipo": "decimal"},
            }
        },
    )
    colunas_origem = ["id", "grupo"]

    # Act
    propostas = mapear_entidade(entidade, colunas_origem)

    # Assert
    assert len(propostas) == 2
    proposta_nome = next(p for p in propostas if p.campo == "nome")
    assert proposta_nome.coluna_origem == "grupo"
    assert proposta_nome.classificacao == "auto_aceito"


def test_mapear_entidade_sem_colunas_origem_descarta_tudo():
    entidade = Entidade.de_dict("x", {"campos": {"campo1": {"tipo": "texto"}}})

    propostas = mapear_entidade(entidade, [])

    assert propostas[0].classificacao == "descartado"
    assert propostas[0].coluna_origem is None
