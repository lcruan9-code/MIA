"""Motor de Auto-Correcao em Runtime (Self-Healing).

Analisa os logs de jobs que falharam, diagnostica a causa raiz da falha
(truncamento de texto, campo nulo, FK violada, etc.), aplica o patch no codigo
Java gerado em syspdv/gerado/<sistema>, recompila e reaplica a migracao.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from domain.diagnostico.analisador_log_worker import (
    DiagnosticoFalha,
    TipoFalha,
    analisar_logs,
)
from .. import uploads
from . import gerador_java, worker
from infrastructure.drivers.catalogo import WORKER_JAVA_LIB

WORKER_SRC = WORKER_JAVA_LIB.parent / "src"
RAIZ_GERADO = WORKER_SRC / "br" / "com" / "lcsistemas" / "syspdv" / "gerado"


def aplicar_patch_em_arquivo_step(caminho_step: Path, diag: DiagnosticoFalha) -> bool:
    """Aplica patch cirurgico no codigo Java do Step gerado para corrigir a falha."""
    if not caminho_step.exists():
        return False

    conteudo = caminho_step.read_text(encoding="utf-8", errors="replace")
    novo_conteudo = conteudo
    alterou = False

    # 1. Truncamento de texto
    if diag.tipo_falha == TipoFalha.TRUNCAMENTO_TEXTO:
        coluna = diag.coluna_destino
        tam = diag.tamanho_maximo_esperado or 20
        # Ex: pst.setString(1, octets(rs, "coluna")); -> pst.setString(1, fit(octets(rs, "coluna"), 20));
        # Se for telefone: limparTelefone(octets(rs, "coluna"))
        subst = (
            f'limparTelefone(octets(rs, "{coluna}"))'
            if "fone" in coluna or "celular" in coluna or "fax" in coluna
            else f'fit(octets(rs, "{coluna}"), {tam})'
        )
        padrao = re.compile(rf'octets\(\s*rs\s*,\s*"{coluna}"\s*\)', re.IGNORECASE)
        if padrao.search(novo_conteudo):
            novo_conteudo = padrao.sub(subst, novo_conteudo)
            alterou = True

    # 2. Valor nulo
    elif diag.tipo_falha == TipoFalha.VALOR_NULO:
        coluna = diag.coluna_destino
        default_val = diag.acao_sugerida.get("default", "0.000")
        subst = f'(octets(rs, "{coluna}").isEmpty() ? "{default_val}" : octets(rs, "{coluna}"))'
        padrao = re.compile(rf'octets\(\s*rs\s*,\s*"{coluna}"\s*\)', re.IGNORECASE)
        if padrao.search(novo_conteudo):
            novo_conteudo = padrao.sub(subst, novo_conteudo)
            alterou = True

    if alterou:
        # Garante que os helpers fit e limparTelefone existam na classe
        if "protected static String fit(" not in novo_conteudo:
            helper = """
    protected static String fit(String s, int max) {
        if (s == null) return "";
        s = s.trim();
        return s.length() > max ? s.substring(0, max) : s;
    }

    protected static String limparTelefone(String s) {
        if (s == null) return "";
        String n = s.replaceAll("[^0-9]", "");
        return n.length() > 20 ? n.substring(0, 20) : n;
    }
"""
            # Insere antes do fechamento da classe
            idx_fim = novo_conteudo.rfind("}")
            if idx_fim != -1:
                novo_conteudo = novo_conteudo[:idx_fim] + helper + "\n}\n"

        caminho_step.write_text(novo_conteudo, encoding="utf-8")
        return True

    return False


async def tentar_autocorrecao_job(
    job_id: str,
    sistema: str,
    uf: str = "PA",
    cidade: str = "",
    regime: str = "SIMPLES",
) -> dict[str, Any]:
    """Inspeciona o log do job falhado, corrige o step Java gerado, recompila e reinicia."""
    status = await worker.consultar_status(job_id)
    if "erro" in status:
        return status

    logs = status.get("logs") or []
    diagnosticos = analisar_logs(logs)

    if not diagnosticos:
        return {
            "autocorrigido": False,
            "motivo": "Nenhuma falha de runtime padrao (truncamento/nulo/FK) identificada nos logs.",
            "logs_analisados": len(logs),
        }

    sistema_norm = gerador_java._normalizar(sistema)
    pasta_steps = RAIZ_GERADO / sistema_norm / "step"
    if not pasta_steps.exists():
        return {
            "autocorrigido": False,
            "motivo": f"Sistema '{sistema}' nao e um pacote gerado dinamicamente em syspdv/gerado/.",
            "diagnosticos": [d.to_dict() for d in diagnosticos],
        }

    correcoes_aplicadas: list[dict[str, Any]] = []

    for diag in diagnosticos:
        step_file = pasta_steps / f"{sistema_norm.capitalize()}{diag.tabela_destino.capitalize()}Step.java"
        if not step_file.exists():
            # Tenta achar qualquer Step com a tabela
            candidatos = list(pasta_steps.glob(f"*{diag.tabela_destino.capitalize()}Step.java"))
            if candidatos:
                step_file = candidatos[0]

        if step_file.exists() and aplicar_patch_em_arquivo_step(step_file, diag):
            correcoes_aplicadas.append({
                "arquivo": step_file.name,
                "diagnostico": diag.to_dict(),
            })

    if not correcoes_aplicadas:
        return {
            "autocorrigido": False,
            "motivo": "Nao foi possivel aplicar os patches nos arquivos Java existentes.",
            "diagnosticos": [d.to_dict() for d in diagnosticos],
        }

    # Recompila a pasta gerada
    comp = gerador_java._compilar(pasta_steps)
    if not comp.get("compilou"):
        return {
            "autocorrigido": False,
            "motivo": "Falha na recompilacao do Java apos aplicar o patch.",
            "detalhe_compilacao": comp,
            "correcoes_tentadas": correcoes_aplicadas,
        }

    # Reinicia a migracao com o banco staged
    caminho_banco = uploads.localizar_banco(job_id)
    if caminho_banco is None:
        return {
            "autocorrigido": True,
            "recompilado": True,
            "reexecutado": False,
            "correcoes_aplicadas": correcoes_aplicadas,
            "aviso": "Steps corrigidos e compilados com sucesso. Banco original precisa ser reenviado para reexecucao.",
        }

    # Reenvia para o worker
    novo_envio = await worker.enviar_banco(
        arquivo_bytes=caminho_banco.read_bytes(),
        filename=caminho_banco.name,
        sistema=sistema_norm,
        uf=uf,
        cidade=cidade,
        regime=regime,
    )

    return {
        "autocorrigido": True,
        "recompilado": True,
        "reexecutado": True,
        "correcoes_aplicadas": correcoes_aplicadas,
        "novo_job_id": novo_envio.get("jobId"),
        "status_novo_job": novo_envio,
        "mensagem": f"Identifiquei {len(correcoes_aplicadas)} falha(s), corrigi os steps Java, recompilei e disparei novo job {novo_envio.get('jobId')}.",
    }
