"""O log do worker e' a unica prova do que entrou no destino."""
from __future__ import annotations

import sys
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app.tools import resumo_migracao  # noqa: E402

# Recorte fiel do log real da migracao lcweb de 2026-08-27 15:09 (CONCLUIDO).
LOG_REAL = [
    "[Step 1/15] CategoriaStep — OK. ins=5 ign=0 err=0",
    "[CategoriaStep] \u2713 ins=5 ign=0 err=0",
    "[ProdutoStep] \u2713 ins=377 ign=0 err=0",
    "[ClienteStep] \u2713 ins=1 ign=0 err=0",
    "[ReceberStep] \u2713 ins=0 ign=10 err=0",
    "[Worker] Migracao concluida com sucesso! 15 steps.",
]


def test_soma_o_que_entrou_de_verdade():
    r = resumo_migracao.resumir(LOG_REAL)
    assert r["total_inseridos"] == 383
    assert r["total_ignorados"] == 10
    assert r["total_erros"] == 0


def test_entidade_que_leu_e_inseriu_zero_vira_alerta():
    """`err=0` fez todo mundo dar a migracao por boa; 10 contas ficaram fora."""
    r = resumo_migracao.resumir(LOG_REAL)
    assert [a["step"] for a in r["alertas"]] == ["ReceberStep"]
    assert r["veredito"] == "concluida_com_perdas"
    assert "AVISE o usuario" in resumo_migracao.frase(r)


def test_step_que_nao_leu_nada_nao_e_alerta():
    """ins=0 ign=0 significa que a origem nao tem a entidade — nao e' perda."""
    r = resumo_migracao.resumir(["[NcmStep] \u2713 ins=0 ign=0 err=0",
                                 "[ProdutoStep] \u2713 ins=10 ign=0 err=0"])
    assert r["alertas"] == []
    assert r["veredito"] == "concluida"


def test_nada_inserido_e_o_pior_caso():
    r = resumo_migracao.resumir(["[ClienteStep] \u2713 ins=0 ign=19 err=0"])
    assert r["veredito"] == "nada_migrado"
    assert "Nao diga que deu certo" in resumo_migracao.frase(r)


def test_descarte_parcial_e_registrado_sem_virar_alerta():
    r = resumo_migracao.resumir(["[ProdutoStep] \u2713 ins=90 ign=10 err=0"])
    assert r["alertas"] == []
    assert r["descartes_parciais"] == [
        {"step": "ProdutoStep", "inseridos": 90, "ignorados": 10}
    ]
    assert r["veredito"] == "concluida"


def test_log_sem_step_devolve_vazio():
    assert resumo_migracao.resumir(["[Upload] Upload concluido"]) == {}
    assert resumo_migracao.frase({}) == ""


def test_registro_automatico_grava_uma_vez_so(monkeypatch, tmp_path):
    """Polling consulta o status varias vezes; nao pode gerar N licoes iguais."""
    from app import caderno, config
    from app.tools import registro_migracao

    monkeypatch.setattr(config, "CADERNO_DIR", tmp_path)
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "aprendido" / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path / "aprendido")

    status = {"status": "CONCLUIDO", "resumo_dos_steps": resumo_migracao.resumir(LOG_REAL)}
    primeiro = registro_migracao.registrar_se_terminou("job-1", status, sistema="lcweb")
    segundo = registro_migracao.registrar_se_terminou("job-1", status, sistema="lcweb")

    assert primeiro is not None
    assert segundo is None
    assert "ENTRARAM VAZIAS" in primeiro["texto"]
    assert "ReceberStep" in primeiro["texto"]


import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_nao_registra_job_que_ainda_roda(tmp_path, monkeypatch):
    from app.tools import registro_migracao

    assert registro_migracao.registrar_se_terminou("j", {"status": "RODANDO"}) is None


def test_taxa_eficiencia_e_origem_vazia():
    r_vazio = resumo_migracao.resumir(["[ProdutoStep] \u2713 ins=0 ign=0 err=0"])
    assert r_vazio["veredito"] == "origem_vazia"
    assert r_vazio["taxa_eficiencia"] == 1.0

    r_parcial = resumo_migracao.resumir(["[ProdutoStep] \u2713 ins=80 ign=20 err=0"])
    assert r_parcial["veredito"] == "concluida"
    assert r_parcial["taxa_eficiencia"] == 0.8


@pytest.mark.anyio
async def test_consultar_resultado_bloqueia_falso_sucesso(monkeypatch):
    from app.tools import registry, worker

    async def mock_consultar_status(job_id):
        return {
            "status": "CONCLUIDO",
            "resumo_dos_steps": {
                "veredito": "nada_migrado",
                "total_inseridos": 0,
                "total_ignorados": 50,
                "taxa_eficiencia": 0.0,
            }
        }

    monkeypatch.setattr(worker, "consultar_status", mock_consultar_status)
    resultado = await registry._consultar_resultado_migracao("job-falho")
    assert resultado["status"] == "BLOQUEADO"
    assert resultado["veredito"] == "nada_migrado"
    assert "Download bloqueado" in resultado["motivo"]


@pytest.mark.anyio
async def test_consultar_resultado_libera_quando_concluido(monkeypatch):
    from app.tools import registry, worker

    async def mock_consultar_status(job_id):
        return {
            "status": "CONCLUIDO",
            "resumo_dos_steps": {
                "veredito": "concluida",
                "total_inseridos": 100,
                "total_ignorados": 0,
                "taxa_eficiencia": 1.0,
            }
        }

    monkeypatch.setattr(worker, "consultar_status", mock_consultar_status)
    resultado = await registry._consultar_resultado_migracao("job-bom")
    assert resultado["status"] == "CONCLUIDO"
    assert "url_download" in resultado




# ── Step que falha: a MIA tem que saber o PORQUE e ter o que oferecer ────────
#
# Job real 944947c0 (syspdv): 42 de 42 produtos recusados, e mesmo assim o
# worker fechou como "Migracao concluida com sucesso". A MIA nao reagiu porque
# so' recebia o contador — a causa morria no console do worker.

LOG_JOB_COM_PRODUTO_QUEBRADO = [
    "[944947c0] [FornecedorStep] ✓ ins=0 ign=0 err=0",
    "[944947c0] [Causa] [ProdutoStep] Erro procod=1: Data conversion error "
    'converting "\'\' (produto: ""trib_icmsaliqsaida"" DOUBLE PRECISION)"',
    "[944947c0] [ProdutoStep] ✗ ins=0 ign=0 err=42",
    "[944947c0] [ClienteStep] ✓ ins=67 ign=0 err=0",
    "[944947c0] [Worker] Migracao concluida com sucesso! 10 steps.",
]


def test_erro_em_step_nao_vira_sucesso_mesmo_com_worker_dizendo_que_deu_certo():
    digest = resumo_migracao.resumir(LOG_JOB_COM_PRODUTO_QUEBRADO)
    assert digest["veredito"] == "com_erros"
    assert digest["total_erros"] == 42


def test_causa_do_erro_chega_ate_a_mia():
    digest = resumo_migracao.resumir(LOG_JOB_COM_PRODUTO_QUEBRADO)
    causas = digest["causas_dos_erros"]
    assert len(causas) == 1
    # O nome do campo culpado precisa sobreviver ate' a MIA: e' com ele que ela
    # explica ao usuario o que deixou de entrar.
    assert "trib_icmsaliqsaida" in causas[0]


def test_frase_de_erro_manda_agir_e_perguntar_nao_so_calar():
    frase = resumo_migracao.frase(resumo_migracao.resumir(LOG_JOB_COM_PRODUTO_QUEBRADO))
    assert "ProdutoStep" in frase and "42 erro(s)" in frase
    assert "trib_icmsaliqsaida" in frase          # a causa, nao so' o numero
    assert "NAO apresente como concluida" in frase
    # O ponto do chamado: ela tem que oferecer saida e perguntar, nao encerrar.
    assert "pergunte" in frase.lower()


def test_step_limpo_nao_ganha_alarme_falso():
    digest = resumo_migracao.resumir(["[ProdutoStep] ✓ ins=377 ign=0 err=0"])
    assert digest["veredito"] == "concluida"
    assert digest["causas_dos_erros"] == []
