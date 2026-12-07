"""Testes para o motor de diagnostico de logs do worker."""
from __future__ import annotations

from domain.diagnostico.analisador_log_worker import (
    TipoFalha,
    analisar_logs,
)


def test_diagnostico_truncamento_telefone():
    logs = [
        "[ClienteStep] Executando migracao de clientes...",
        "[ClienteStep] WARNING: Erro no registro 42: Data truncation: Data too long for column 'telefone' at row 1",
    ]
    diag = analisar_logs(logs)
    assert len(diag) == 1
    d = diag[0]
    assert d.tipo_falha == TipoFalha.TRUNCAMENTO_TEXTO
    assert d.step_afetado == "ClienteStep"
    assert d.tabela_destino == "cliente"
    assert d.coluna_destino == "telefone"
    assert d.tamanho_maximo_esperado == 20
    assert d.acao_sugerida["acao"] == "ajustar_fit"
    assert d.acao_sugerida["metodo"] == "limparTelefone"


def test_diagnostico_coluna_not_null():
    logs = [
        "[ProdutoStep] Executando insercao...",
        "[ProdutoStep] SEVERE: Erro SQL: Column 'preco_custo' cannot be null",
    ]
    diag = analisar_logs(logs)
    assert len(diag) == 1
    d = diag[0]
    assert d.tipo_falha == TipoFalha.VALOR_NULO
    assert d.step_afetado == "ProdutoStep"
    assert d.tabela_destino == "produto"
    assert d.coluna_destino == "preco_custo"
    assert d.acao_sugerida["default"] == "0.000"


def test_diagnostico_foreign_key_fail():
    logs = [
        "[ReceberStep] Iniciando...",
        "[ReceberStep] SEVERE: foreign key constraint fails (`lc_sistemas`.`receber`, CONSTRAINT `fk_receber_cliente` FOREIGN KEY (`id_cliente`))",
    ]
    diag = analisar_logs(logs)
    assert len(diag) == 1
    d = diag[0]
    assert d.tipo_falha == TipoFalha.FOREIGN_KEY
    assert d.tabela_destino == "receber"
    assert d.coluna_destino == "id_cliente"


def test_diagnostico_driver_ausente():
    logs = [
        "Erro ao conectar banco: No suitable driver found for jdbc:firebirdsql://localhost:3050/c:/dados/banco.fdb",
    ]
    diag = analisar_logs(logs)
    assert len(diag) == 1
    assert diag[0].tipo_falha == TipoFalha.FALHA_CONEXAO_DRIVER
