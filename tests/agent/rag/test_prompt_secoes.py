"""O nucleo do prompt e' contrato, nao detalhe de implementacao.

A MIA perdeu duas vezes a instrucao de perguntar por cartoes: o prompt cresceu,
a regra ficou no meio, o modelo escorregou. Estes testes existem para que
encolher o prompt (que e' o objetivo do RAG) nunca possa derrubar uma regra de
comportamento sem quebrar o build.
"""
from __future__ import annotations

import sys
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import loop, prompt_secoes  # noqa: E402


def test_nucleo_traz_a_regra_dos_cartoes():
    nucleo = prompt_secoes.montar_nucleo(loop.IDENTIDADE)
    assert "TODA PERGUNTA DE RESPOSTA FECHADA VAI COMO CARTAO" in nucleo
    assert "mia-opcoes" in nucleo


def test_nucleo_traz_as_duas_perguntas_obrigatorias():
    nucleo = prompt_secoes.montar_nucleo(loop.IDENTIDADE)
    assert "CIDADE E UF" in nucleo
    assert "PRECO DE CUSTO ZERADO" in nucleo


def test_nucleo_traz_a_regra_de_nao_perguntar_o_que_da_para_descobrir():
    assert "NAO PERGUNTE O QUE VOCE CONSEGUE DESCOBRIR" in prompt_secoes.montar_nucleo(
        loop.IDENTIDADE
    )


def test_nucleo_e_bem_menor_que_o_prompt_inteiro():
    """O ganho tem que ser real — senao o RAG so' adicionou complexidade."""
    nucleo = prompt_secoes.montar_nucleo(loop.IDENTIDADE)
    assert len(nucleo) < len(loop.IDENTIDADE) * 0.6


def test_nenhuma_secao_se_perde_na_fatia():
    preambulo, secoes = prompt_secoes.fatiar(loop.IDENTIDADE)
    reconstruido = len(preambulo) + sum(len(s.texto) for s in secoes)
    # Tolerancia para as linhas em branco entre secoes, que a fatia normaliza.
    assert reconstruido > len(loop.IDENTIDADE) * 0.9


def test_identifica_cabecalho_com_parenteses():
    assert prompt_secoes.e_cabecalho("BANCO DE ORIGEM (.fdb/.fbk)")
    assert prompt_secoes.e_cabecalho("COMO VOCE TRABALHA")
    assert not prompt_secoes.e_cabecalho("- Pergunte a UF ao usuario")
    assert not prompt_secoes.e_cabecalho("  INDENTADO NAO E CABECALHO")


def test_nucleo_traz_o_bloco_de_localidade():
    """Cidade/UF viraram combobox; a regra nao pode ficar so' na secao situacional,
    senao a MIA volta a mandar tres cartoes e um 'outra, eu digito'."""
    nucleo = prompt_secoes.montar_nucleo(loop.IDENTIDADE)
    assert "mia-localidade" in nucleo
    assert "combobox" in nucleo


def test_nucleo_nao_se_contradiz_sobre_cartao_de_cidade():
    nucleo = prompt_secoes.montar_nucleo(loop.IDENTIDADE)
    assert "UNICA excecao: cidade e UF nao vao como cartao" in nucleo
