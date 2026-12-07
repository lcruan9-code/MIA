"""Grava no caderno o que aconteceu quando uma migracao TERMINA.

Por que e' automatico e nao uma instrucao no prompt: em 2026-08-27 a MIA
completou a primeira migracao PostgreSQL de ponta a ponta (lcweb, 383
registros) e o caderno nao ganhou uma linha. A regra de anotar estava escrita
no prompt havia dias. Conhecimento que depende do modelo lembrar de anotar nao
sobrevive a uma conversa longa — e' justamente no fim, com o contexto cheio,
que ele esquece.

Entao a anotacao sai daqui, do codigo, toda vez que um job terminal e' visto
pela primeira vez. Deduplicado por jobId: consultar o status dez vezes durante
o polling nao pode gerar dez licoes iguais.
"""
from __future__ import annotations

import logging
from typing import Any

from .. import caderno

LOG = logging.getLogger(__name__)

TERMINAIS = {"CONCLUIDO", "ERRO", "CANCELADO"}


def _ja_registrado(job_id: str) -> bool:
    marca = f"[job {job_id}]"
    return any(marca in (l.get("texto") or "") for l in caderno.ler_licoes(limite=400))


def registrar_se_terminou(
    job_id: str, status_bruto: dict[str, Any], sistema: str | None = None
) -> dict | None:
    """Anota o desfecho. Devolve a licao gravada, ou None se nao havia o que gravar."""
    estado = str(status_bruto.get("status") or "")
    if estado not in TERMINAIS:
        return None

    digest = status_bruto.get("resumo_dos_steps") or {}
    if not digest and estado == "CONCLUIDO":
        return None  # sem log de steps nao ha' fato para registrar

    if _ja_registrado(job_id):
        return None

    steps = digest.get("steps") or {}
    com_dado = {n: d for n, d in steps.items() if d["inseridos"] or d["ignorados"]}
    detalhe = ", ".join(
        f"{n}={d['inseridos']}" + (f" (descartou {d['ignorados']})" if d["ignorados"] else "")
        for n, d in sorted(com_dado.items())
    )
    perdas = [a["step"] for a in digest.get("alertas") or []]

    texto = (
        f"Migracao {estado} [job {job_id}]"
        + (f" do sistema {sistema}" if sistema else "")
        + f". Veredito: {digest.get('veredito', estado.lower())}. "
        + f"Total inserido: {digest.get('total_inseridos', 0)}. "
        + (f"Por entidade: {detalhe}. " if detalhe else "")
        + (
            f"ENTRARAM VAZIAS (leram registro e inseriram 0): {', '.join(perdas)}. "
            "Investigar antes de repetir esta migracao."
            if perdas
            else "Nenhuma entidade entrou vazia."
        )
    )

    try:
        return caderno.anotar(
            tipo="migracao_concluida" if estado == "CONCLUIDO" else "migracao_falhou",
            texto=texto,
            sistema=sistema,
            fonte="registro_automatico",
        )
    except OSError as erro:  # caderno indisponivel nao pode derrubar a consulta
        LOG.warning("Nao consegui registrar a migracao %s: %s", job_id, erro)
        return None
