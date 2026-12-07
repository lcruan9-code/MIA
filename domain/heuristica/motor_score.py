"""Motor heuristico: para um campo destino e uma coluna de origem candidata,
combina as estrategias (nome, tipo, estrutural — conteudo ainda neutro, ver
estrategias/conteudo.py) num score unico e explicavel.

Explicabilidade e' requisito do plano (secao 7): o resultado sempre carrega
qual estrategia mais pesou na decisao, para dar pra debugar por que o motor
errou.
"""
from __future__ import annotations

from dataclasses import dataclass

from domain.entidades.campo import Campo

from .estrategias import estrutural as estrategia_estrutural
from .estrategias import nome as estrategia_nome
from .estrategias import tipo as estrategia_tipo

# Nome pesa mais porque e' o unico sinal com correspondencia direta ao
# dicionario (sinonimos cadastrados); tipo e estrutural so desempatam ou
# corrigem um nome ambiguo. Calibrado observando o golden dataset do HOST
# (tests/test_golden_dataset_host.py) — sem essa preponderancia de nome,
# colisoes como produto.codigo vs cliente.numero_cartao (ambos "parecem" com
# id_produto/id_cliente por prefixo) ficam piores, nao melhores. Nao ha
# validacao estatistica formal ainda: revisar se a Fase 2 trouxer amostra de
# dados reais (estrategia de conteudo deixa de ser neutra).
PESO_NOME = 0.6
PESO_TIPO = 0.25
PESO_ESTRUTURAL = 0.15


@dataclass(frozen=True)
class ResultadoScore:
    campo: str
    coluna_origem: str
    score: float
    estrategia_vencedora: str


def calcular_score(campo: Campo, coluna_origem: str) -> ResultadoScore:
    candidatos_nome = (campo.nome, *campo.sinonimos)
    contribuicao_nome = estrategia_nome.melhor_similaridade(coluna_origem, candidatos_nome) * PESO_NOME

    tipo_inferido = estrategia_tipo.inferir_tipo_por_nome_coluna(coluna_origem)
    contribuicao_tipo = estrategia_tipo.score_tipo(campo.tipo, tipo_inferido) * PESO_TIPO

    contribuicao_estrutural = (
        estrategia_estrutural.score_estrutural(campo.tipo, coluna_origem) * PESO_ESTRUTURAL
    )

    contribuicoes = {
        "nome": contribuicao_nome,
        "tipo": contribuicao_tipo,
        "estrutural": contribuicao_estrutural,
    }
    estrategia_vencedora = max(contribuicoes, key=lambda chave: contribuicoes[chave])
    score_total = round(sum(contribuicoes.values()), 4)

    return ResultadoScore(campo.nome, coluna_origem, score_total, estrategia_vencedora)


def melhor_coluna_para_campo(campo: Campo, colunas_origem: list[str]) -> ResultadoScore | None:
    """Dentre as colunas candidatas, devolve a de maior score para este campo."""
    if not colunas_origem:
        return None
    resultados = [calcular_score(campo, coluna) for coluna in colunas_origem]
    return max(resultados, key=lambda resultado: resultado.score)
