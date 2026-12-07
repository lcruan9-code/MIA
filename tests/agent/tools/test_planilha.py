"""Testa as ferramentas de planilha (agent/app/tools/planilha.py) fim a fim:
gera um .xlsx real, faz staging via uploads.py, le, propoe mapeamento e
monta a migracao — so' a chamada final ao worker e' mockada (nao precisa de
worker de verdade rodando)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import uploads  # noqa: E402
from app.tools import planilha  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _staging_isolado(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path / "uploads")


def _criar_e_staged_planilha_produtos(job_id: str) -> Path:
    workbook = Workbook()
    aba = workbook.active
    aba.title = "Produtos"
    aba.append(["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque"])
    aba.append(["001", "Parafuso 3mm", "73181500", "1,50", "100"])
    aba.append(["002", "Porca 3mm", "73182100", "0,80", "200"])

    import io

    buffer = io.BytesIO()
    workbook.save(buffer)
    return uploads.salvar_planilha(job_id, "produtos.xlsx", buffer.getvalue())


def _criar_e_staged_planilha_clientes(job_id: str, com_cidade: bool = False) -> Path:
    """Planilha de clientes SEM colunas cidade/estado (caso real mais comum).
    Se com_cidade=True, adiciona as colunas pra testar que nao sobrescreve."""
    workbook = Workbook()
    aba = workbook.active
    aba.title = "Clientes"
    if com_cidade:
        aba.append(["Nome", "CPF", "Telefone", "Cidade", "UF"])
        aba.append(["Jose Silva", "12345678901", "(91) 99999-0001", "Belem", "PA"])
        aba.append(["Maria Santos", "98765432109", "(91) 99999-0002", "", ""])
    else:
        aba.append(["Nome", "CPF", "Telefone"])
        aba.append(["Jose Silva", "12345678901", "(91) 99999-0001"])
        aba.append(["Maria Santos", "98765432109", "(91) 99999-0002"])

    import io

    buffer = io.BytesIO()
    workbook.save(buffer)
    return uploads.salvar_planilha(job_id, "clientes.xlsx", buffer.getvalue())


def _criar_e_staged_planilha_produtos_com_custo(job_id: str) -> Path:
    workbook = Workbook()
    aba = workbook.active
    aba.title = "Produtos"
    aba.append(["Codigo", "Descricao", "NCM", "Preco Custo", "Preco Venda", "Estoque"])
    aba.append(["001", "Parafuso 3mm", "73181500", "10,00", "15,00", "100"])
    aba.append(["002", "Porca 3mm", "73182100", "20,00", "25,00", "200"])

    import io

    buffer = io.BytesIO()
    workbook.save(buffer)
    return uploads.salvar_planilha(job_id, "produtos.xlsx", buffer.getvalue())


def _criar_e_staged_planilha_produtos_sem_custo(job_id: str) -> Path:
    workbook = Workbook()
    aba = workbook.active
    aba.title = "Produtos"
    aba.append(["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque"])
    aba.append(["001", "Parafuso 3mm", "73181500", "15,00", "100"])

    import io

    buffer = io.BytesIO()
    workbook.save(buffer)
    return uploads.salvar_planilha(job_id, "produtos.xlsx", buffer.getvalue())


@pytest.mark.anyio
async def test_ler_planilha_enviada_planilha_inexistente_propaga_erro():
    from infrastructure.loader.excel_reader import ArquivoExcelInvalido

    with pytest.raises(ArquivoExcelInvalido):
        await planilha.ler_planilha_enviada("job-que-nao-existe")


@pytest.mark.anyio
async def test_ler_planilha_enviada_devolve_colunas_e_amostra():
    _criar_e_staged_planilha_produtos("11111111-1111-1111-1111-111111111111")

    resultado = await planilha.ler_planilha_enviada("11111111-1111-1111-1111-111111111111")

    assert resultado["abas_disponiveis"] == ["Produtos"]
    assert resultado["colunas"] == ["Codigo", "Descricao", "NCM", "Preco Venda", "Estoque"]
    assert len(resultado["amostra"]) == 2


@pytest.mark.anyio
async def test_propor_mapeamento_planilha_produto_classifica_por_confianca():
    _criar_e_staged_planilha_produtos("22222222-2222-2222-2222-222222222222")

    resultado = await planilha.propor_mapeamento_planilha("22222222-2222-2222-2222-222222222222", "produto")

    campos_auto = {c["campo"] for c in resultado["mapeamento_auto_aceito"]}
    assert "codigo" in campos_auto
    assert "descricao" in campos_auto
    assert "ncm" in campos_auto


@pytest.mark.anyio
async def test_propor_mapeamento_planilha_entidade_invalida():
    _criar_e_staged_planilha_produtos("33333333-3333-3333-3333-333333333333")

    resultado = await planilha.propor_mapeamento_planilha("33333333-3333-3333-3333-333333333333", "fornecedor")

    assert resultado["erro"] == "entidade_desconhecida"


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_entidade_invalida_falha_sem_chamar_worker(monkeypatch):
    _criar_e_staged_planilha_produtos("44444444-4444-4444-4444-444444444444")

    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr("app.tools.worker.enviar_planilha_excel", _worker_fake)

    resultado = await planilha.iniciar_migracao_planilha(
        "44444444-4444-4444-4444-444444444444", "fornecedor", {"nome": "Descricao"}, uf="PA"
    )

    assert resultado["erro"] == "entidade_invalida"
    assert chamou_worker is False


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_chave_de_mapeamento_invalida_falha_sem_chamar_worker(monkeypatch):
    """Trava o bug real de producao: 'preco'/'custo' (abreviados) em vez de
    'preco_venda'/'preco_custo' (chaves reais do dicionario) precisam ser
    recusados ANTES de qualquer registro ir pro worker — senao o dado sai
    zerado em silencio."""
    _criar_e_staged_planilha_produtos("66666666-6666-6666-6666-666666666666")

    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"codigo": "Codigo", "preco": "Preco Venda", "custo": "Custo"}

    resultado = await planilha.iniciar_migracao_planilha(
        "66666666-6666-6666-6666-666666666666", "produto", mapeamento, uf="PA"
    )

    assert resultado["erro"] == "chaves_de_mapeamento_invalidas"
    assert set(resultado["chaves_invalidas"]) == {"preco", "custo"}
    assert "preco_venda" in resultado["campos_validos_desta_entidade"]
    assert "preco_custo" in resultado["campos_validos_desta_entidade"]
    assert chamou_worker is False


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_monta_payload_e_chama_worker(monkeypatch):
    _criar_e_staged_planilha_produtos("55555555-5555-5555-5555-555555555555")

    payload_recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        payload_recebido.update(payload)
        return {"jobId": "job-worker-novo", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"codigo": "Codigo", "descricao": "Descricao", "preco_venda": "Preco Venda"}

    resultado = await planilha.iniciar_migracao_planilha("55555555-5555-5555-5555-555555555555", "produto", mapeamento, uf="PA")

    assert resultado["jobId"] == "job-worker-novo"
    assert resultado["total_registros_enviados"] == 2
    assert payload_recebido["produtos"] == [
        {"codigo": "001", "descricao": "Parafuso 3mm", "preco_venda": "1.50"},
        {"codigo": "002", "descricao": "Porca 3mm", "preco_venda": "0.80"},
    ]


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_cliente_injeta_cidade_estado_quando_ausentes(monkeypatch):
    """Bug real (2026-08-26, Belem/PA): planilha sem colunas cidade/estado
    fazia id_cidade/id_estado sairem como 0. A correcao injeta cidade e uf
    em cada registro antes de enviar pro worker — assim o ExcelClienteStep
    resolve pelo nome via ReferenceData."""
    _criar_e_staged_planilha_clientes("77777777-7777-7777-7777-777777777777")

    payload_recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        payload_recebido.update(payload)
        return {"jobId": "job-cliente-ok", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"nome": "Nome", "cpf_cnpj": "CPF", "telefone": "Telefone"}

    resultado = await planilha.iniciar_migracao_planilha(
        "77777777-7777-7777-7777-777777777777",
        "cliente", mapeamento, uf="PA", cidade="Belem",
    )

    assert resultado["jobId"] == "job-cliente-ok"
    assert resultado["total_registros_enviados"] == 2
    # Todos os registros devem ter cidade e estado injetados
    for registro in payload_recebido["clientes"]:
        assert registro["cidade"] == "Belem"
        assert registro["estado"] == "PA"


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_cliente_nao_sobrescreve_cidade_estado_existente(monkeypatch):
    """Se a planilha JA tem cidade/estado preenchidos, a injecao NAO
    sobrescreve — so preenche os vazios."""
    _criar_e_staged_planilha_clientes("88888888-8888-8888-8888-888888888888", com_cidade=True)

    payload_recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        payload_recebido.update(payload)
        return {"jobId": "job-cliente-ok2", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"nome": "Nome", "cpf_cnpj": "CPF", "telefone": "Telefone", "cidade": "Cidade", "estado": "UF"}

    resultado = await planilha.iniciar_migracao_planilha(
        "88888888-8888-8888-8888-888888888888",
        "cliente", mapeamento, uf="PA", cidade="Belem",
    )

    assert resultado["jobId"] == "job-cliente-ok2"
    clientes = payload_recebido["clientes"]
    # Primeiro registro: tinha "Belem"/"PA" — preserva
    assert clientes[0]["cidade"] == "Belem"
    assert clientes[0]["estado"] == "PA"
    # Segundo registro: cidade e estado estavam vazios — injeta o default
    assert clientes[1]["cidade"] == "Belem"
    assert clientes[1]["estado"] == "PA"


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_aplica_regras_markup_preco_venda(monkeypatch):
    """Regra dinamica: preco_venda = preco_custo * 1.30, sobrescrevendo a
    coluna original da planilha."""
    _criar_e_staged_planilha_produtos_com_custo("99999999-9999-9999-9999-999999999999")

    payload_recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        payload_recebido.update(payload)
        return {"jobId": "job-regras-ok", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {
        "codigo": "Codigo",
        "descricao": "Descricao",
        "ncm": "NCM",
        "preco_custo": "Preco Custo",
        "preco_venda": "Preco Venda",
        "estoque": "Estoque",
    }
    regras_execucao = {
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
        ]
    }

    resultado = await planilha.iniciar_migracao_planilha(
        "99999999-9999-9999-9999-999999999999",
        "produto", mapeamento, uf="PA", regras_execucao=regras_execucao,
    )

    assert resultado["jobId"] == "job-regras-ok"
    produtos = payload_recebido["produtos"]
    assert produtos[0]["preco_venda"] == "13.0"
    assert produtos[1]["preco_venda"] == "26.0"


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_aplica_default_quando_custo_ausente(monkeypatch):
    """Se a planilha nao tem preco_custo, a regra de default preenche antes
    da transformacao de markup."""
    _criar_e_staged_planilha_produtos_sem_custo("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")

    payload_recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        payload_recebido.update(payload)
        return {"jobId": "job-default-ok", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {
        "codigo": "Codigo",
        "descricao": "Descricao",
        "ncm": "NCM",
        "preco_venda": "Preco Venda",
        "estoque": "Estoque",
    }
    regras_execucao = {
        "defaults": [
            {"campo": "preco_custo", "valor": "10.00"},
        ],
        "transformacoes": [
            {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
        ],
    }

    resultado = await planilha.iniciar_migracao_planilha(
        "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "produto", mapeamento, uf="PA", regras_execucao=regras_execucao,
    )

    assert resultado["jobId"] == "job-default-ok"
    produtos = payload_recebido["produtos"]
    assert produtos[0]["preco_custo"] == "10.00"
    assert produtos[0]["preco_venda"] == "13.0"


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_validacao_falha_sem_chamar_worker(monkeypatch):
    _criar_e_staged_planilha_produtos("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")

    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"codigo": "Codigo", "descricao": "Descricao"}
    regras_execucao = {
        "validacoes": [
            {"campo": "preco_venda", "condicao": "preco_venda != ''", "mensagem": "Preco venda obrigatorio"}
        ]
    }

    resultado = await planilha.iniciar_migracao_planilha(
        "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "produto", mapeamento, uf="PA", regras_execucao=regras_execucao,
    )

    assert resultado["erro"] == "validacao_falhou"
    assert "Preco venda obrigatorio" in resultado["detalhe"]
    assert chamou_worker is False


@pytest.mark.anyio
async def test_iniciar_migracao_planilha_entidade_incoerente_com_regras(monkeypatch):
    _criar_e_staged_planilha_produtos("cccccccc-cccc-cccc-cccc-cccccccccccc")

    chamou_worker = False

    async def _worker_fake(*a, **kw):
        nonlocal chamou_worker
        chamou_worker = True
        return {"jobId": "x"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    mapeamento = {"codigo": "Codigo", "descricao": "Descricao"}
    regras_execucao = {"entidades": ["cliente"]}

    resultado = await planilha.iniciar_migracao_planilha(
        "cccccccc-cccc-cccc-cccc-cccccccccccc",
        "produto", mapeamento, uf="PA", regras_execucao=regras_execucao,
    )

    assert resultado["erro"] == "entidade_incoerente_com_regras"
    assert chamou_worker is False


@pytest.mark.anyio
async def test_recusa_mapeamento_de_cliente_sem_nome():
    """Bug real (job febf8e16, 2026-08-26): mapeamento sem `nome` passava, o
    worker lia 19 clientes, ignorava os 19 e ainda marcava o step como OK.
    Falhar aqui e' barato; falhar la' custa uma migracao inteira em silencio."""
    job = "99999999-9999-9999-9999-999999999999"
    _criar_e_staged_planilha_clientes(job)

    resultado = await planilha.iniciar_migracao_planilha(
        job_id=job,
        entidade="cliente",
        mapeamento={"telefone": "Telefone", "cpf_cnpj": "CPF"},
        uf="PA",
        cidade="Belem",
    )

    assert resultado["erro"] == "campo_essencial_nao_mapeado"
    assert resultado["campo_essencial"] == "nome"
    assert "nome" in resultado["campos_validos_desta_entidade"]


@pytest.mark.anyio
async def test_razao_social_nao_e_campo_valido_de_cliente():
    """`razao_social` e' nome de COLUNA DE ORIGEM, nunca de campo destino."""
    job = "99999999-9999-9999-9999-999999999998"
    _criar_e_staged_planilha_clientes(job)

    resultado = await planilha.iniciar_migracao_planilha(
        job_id=job,
        entidade="cliente",
        mapeamento={"razao_social": "Nome"},
        uf="PA",
        cidade="Belem",
    )

    assert resultado["erro"] == "chaves_de_mapeamento_invalidas"
    assert resultado["chaves_invalidas"] == ["razao_social"]


@pytest.mark.anyio
async def test_migracao_de_cliente_seleciona_so_a_tabela_cliente(monkeypatch):
    """Bug real (job febf8e16): sem `tabelas`, `temSelecao()` do worker da falso
    e o dump final sai com DROP TABLE + CREATE TABLE de 16 tabelas, inclusive
    produto/estoque/receber/pagar. Importar isso apagava o que ja existia."""
    job = "99999999-9999-9999-9999-999999999997"
    _criar_e_staged_planilha_clientes(job)

    recebido = {}

    async def _worker_fake(payload, uf, cidade="", regime="SIMPLES", cnpj_destino="", tabelas=None):
        recebido["tabelas"] = tabelas
        return {"jobId": "job-worker-novo", "status": "FILA"}

    monkeypatch.setattr(planilha.worker, "enviar_planilha_excel", _worker_fake)

    await planilha.iniciar_migracao_planilha(
        job_id=job,
        entidade="cliente",
        mapeamento={"nome": "Nome", "cpf_cnpj": "CPF", "telefone": "Telefone"},
        uf="PA",
        cidade="Belem",
    )

    assert recebido["tabelas"] == ["CLIENTE"]
