"""score_conteudo ainda e' um stub neutro — Fase 2 depende de SourceAdapter.sample_data()
real para virar estrategia de verdade. Este teste so trava o contrato atual
(sempre neutro) para nao virar codigo morto sem nenhuma verificacao."""
from domain.heuristica.estrategias.conteudo import NEUTRO, score_conteudo


def test_score_conteudo_e_sempre_neutro_sem_amostra():
    assert score_conteudo(None, []) == NEUTRO


def test_score_conteudo_e_sempre_neutro_mesmo_com_amostra_por_enquanto():
    # Fase 1: a estrategia ainda nao interpreta a amostra — isso muda na Fase 2
    assert score_conteudo("length_exata_8_digitos", ["12345678", "87654321"]) == NEUTRO
