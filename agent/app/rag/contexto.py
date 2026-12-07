"""Monta o contexto de cada turno: nucleo fixo + conhecimento recuperado.

Este e' o ponto onde a economia acontece. Antes: 16 mil caracteres de prompt +
resumo do caderno, em TODA rodada de ferramenta. Agora: ~6 mil de nucleo +
apenas os trechos que a pergunta da vez pede.

O indice e' construido uma vez, na subida do agente, e reaproveitado.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .. import config
from .indice import IndiceVetorial
from .trechos import coletar

LOG = logging.getLogger(__name__)

CAMINHO_INDICE = config.CADERNO_DIR / "indice" / "vetores.sqlite"
# Teto de caracteres do bloco recuperado. Existe para o contexto nao voltar a
# crescer sem controle conforme o caderno engorda — que e' exatamente o
# problema que este modulo resolve.
LIMITE_CHARS = 6000
TOP_K = 6

_indice: IndiceVetorial | None = None


def indice() -> IndiceVetorial | None:
    return _indice


def preparar(prompt_identidade: str) -> dict[str, int] | None:
    """Cria/atualiza o indice. Chamado na subida do agente.

    Falha aqui NAO derruba a MIA: sem indice ela volta a operar com o caderno
    resumido, pior porem viva. Indice e' otimizacao, nao requisito.
    """
    global _indice
    try:
        _indice = IndiceVetorial(CAMINHO_INDICE)
        resultado = _indice.reindexar(coletar(prompt_identidade))
        LOG.info("Indice semantico pronto: %s (%s)", resultado, _indice.embedder.nome)
        return resultado
    except Exception as erro:  # noqa: BLE001
        LOG.warning("Indice semantico indisponivel (%s). Seguindo sem RAG.", erro)
        _indice = None
        return None


def recuperar(consulta: str, k: int = TOP_K, limite_chars: int = LIMITE_CHARS) -> str:
    """Bloco de texto com o que for relevante para esta pergunta."""
    if _indice is None or not consulta.strip():
        return ""
    try:
        achados = _indice.buscar(consulta, k=k)
    except Exception as erro:  # noqa: BLE001
        LOG.warning("Busca semantica falhou (%s). Turno segue sem contexto extra.", erro)
        return ""
    if not achados:
        return ""

    partes: list[str] = []
    usado = 0
    for achado in achados:
        texto = achado.trecho.para_prompt
        if usado + len(texto) > limite_chars:
            continue
        partes.append(texto)
        usado += len(texto)
    if not partes:
        return ""
    return (
        "CONTEXTO RECUPERADO DO SEU CADERNO PARA ESTA PERGUNTA\n"
        "(o caderno tem muito mais; isto e' o que casou com o assunto da vez. "
        "Se precisar de algo que nao esta aqui, use uma ferramenta em vez de supor.)\n\n"
        + "\n\n".join(partes)
    )
