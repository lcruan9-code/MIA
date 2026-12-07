"""Testes para o motor de self-healing (auto-correcao em runtime)."""
from __future__ import annotations

import sys
from pathlib import Path
import pytest

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from domain.diagnostico.analisador_log_worker import DiagnosticoFalha, TipoFalha
from app.tools import self_healing


def test_aplicar_patch_truncamento(tmp_path):
    java_file = tmp_path / "TesteClienteStep.java"
    java_file.write_text("""package br.com.lcsistemas.syspdv.gerado.teste.step;
import br.com.lcsistemas.syspdv.step.StepBase;

public class TesteClienteStep extends StepBase {
    public void execute() {
        pst.setString(1, octets(rs, "telefone"));
        pst.setString(2, octets(rs, "nome"));
    }
}
""", encoding="utf-8")

    diag = DiagnosticoFalha(
        tipo_falha=TipoFalha.TRUNCAMENTO_TEXTO,
        step_afetado="TesteClienteStep",
        tabela_destino="cliente",
        coluna_destino="telefone",
        tamanho_maximo_esperado=20,
        acao_sugerida={"acao": "ajustar_fit", "metodo": "limparTelefone"}
    )

    alterou = self_healing.aplicar_patch_em_arquivo_step(java_file, diag)
    assert alterou is True
    novo = java_file.read_text(encoding="utf-8")
    assert 'limparTelefone(octets(rs, "telefone"))' in novo
    assert 'protected static String limparTelefone(' in novo


def test_aplicar_patch_valor_nulo(tmp_path):
    java_file = tmp_path / "TesteProdutoStep.java"
    java_file.write_text("""package br.com.lcsistemas.syspdv.gerado.teste.step;
import br.com.lcsistemas.syspdv.step.StepBase;

public class TesteProdutoStep extends StepBase {
    public void execute() {
        pst.setString(1, octets(rs, "preco_custo"));
    }
}
""", encoding="utf-8")

    diag = DiagnosticoFalha(
        tipo_falha=TipoFalha.VALOR_NULO,
        step_afetado="TesteProdutoStep",
        tabela_destino="produto",
        coluna_destino="preco_custo",
        acao_sugerida={"acao": "adicionar_fallback_nulo", "default": "0.000"}
    )

    alterou = self_healing.aplicar_patch_em_arquivo_step(java_file, diag)
    assert alterou is True
    novo = java_file.read_text(encoding="utf-8")
    assert '(octets(rs, "preco_custo").isEmpty() ? "0.000" : octets(rs, "preco_custo"))' in novo
