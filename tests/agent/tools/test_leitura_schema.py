"""Uma porta so' para ler schema — a analise e o gerador nao podem discordar.

Incidente MiCROTEC (2026-08-27): `analisar_banco_enviado` leu um dump MySQL com
54 tabelas; `criar_pacote_sistema_novo`, com FirebirdAdapter cravado, tentou
abrir o MESMO arquivo como Firebird e falhou. A MIA relatou corretamente que o
bloqueio nao era do arquivo — e abriu chamado para um bug nosso.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import leitura_schema  # noqa: E402

DUMP_MYSQL = """-- MySQL dump 10.13
CREATE TABLE `produtos` (
  `codigo` int(11) NOT NULL,
  `descricao` varchar(120) DEFAULT NULL,
  PRIMARY KEY (`codigo`)
);
CREATE TABLE `clientes` (
  `id` int(11) NOT NULL,
  `razao` varchar(200) DEFAULT NULL
);
"""


@pytest.fixture
def dump(tmp_path):
    caminho = tmp_path / "microtec.sql"
    caminho.write_text(DUMP_MYSQL, encoding="utf-8")
    return caminho


def test_dump_sql_e_lido_sem_tentar_firebird(dump):
    r = leitura_schema.ler(dump)
    assert r["sgbd"] == "dump_sql"
    assert r["conectado"] is True
    assert {t["nome"] for t in r["tabelas"]} == {"produtos", "clientes"}


def test_achata_para_o_formato_que_o_mapeador_espera(dump):
    tabelas = leitura_schema.colunas_por_tabela(leitura_schema.ler(dump))
    assert tabelas["produtos"] == ["codigo", "descricao"]


def test_postgres_explica_o_limite_em_vez_de_falhar_seco(tmp_path):
    caminho = tmp_path / "base.backup"
    caminho.write_bytes(b"PGDMP" + b"\x00" * 64)

    r = leitura_schema.ler(caminho)

    assert r["sgbd"] == "postgres"
    assert r["conectado"] is False
    assert "pg_restore" in r["erro_conexao"]


def test_gerador_e_analise_leem_o_mesmo_arquivo_do_mesmo_jeito(dump):
    """O contrato que faltava: uma porta so'."""
    import inspect

    from app.tools import banco, gerador_java

    for fonte in (
        inspect.getsource(gerador_java.criar_pacote_sistema_novo),
        inspect.getsource(banco.analisar_banco_enviado),
    ):
        assert "leitura_schema" in fonte
        assert "FirebirdAdapter(" not in fonte, "adapter cravado voltou"


DUMP_ABREVIADO = """
CREATE TABLE `cli` (
  `id` int(11) NOT NULL,
  `nome` varchar(60) DEFAULT NULL,
  `cnpj` varchar(18) DEFAULT NULL,
  `fone` varchar(15) DEFAULT NULL
);
CREATE TABLE `frn` (
  `id` int(11) NOT NULL,
  `nome` varchar(60) DEFAULT NULL,
  `cnpj` varchar(18) DEFAULT NULL
);
CREATE TABLE `bai` (`id` int(11) NOT NULL, `b` varchar(40) DEFAULT NULL);
"""


@pytest.fixture
def dump_abreviado(tmp_path, monkeypatch):
    """Dicionario ISOLADO: sem isso o teste depende do que a MIA aprendeu em
    producao. Ele quebrou quando `cli` e `produtos` entraram no dicionario real
    durante uma conversa — o cenario "nenhuma tabela reconhecida" deixou de
    existir e o teste passou a medir o caderno, nao o codigo."""
    from app import dicionario, uploads
    from app.tools import gerador_java

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic-isolado.json")
    if hasattr(dicionario.carregar, "cache_clear"):
        dicionario.carregar.cache_clear()

    caminho = tmp_path / "11111111-1111-1111-1111-111111111111.sql"
    caminho.write_text(DUMP_ABREVIADO, encoding="utf-8")
    monkeypatch.setattr(uploads, "DIR_UPLOADS", tmp_path)
    monkeypatch.setattr(gerador_java, "RAIZ_GERADO", tmp_path / "gerado")
    return "11111111-1111-1111-1111-111111111111"


@pytest.mark.anyio
async def test_tabela_abreviada_gera_pergunta_em_vez_de_silencio(dump_abreviado):
    """MiCROTEC: `cli`/`frn` nao casam com pista nenhuma. Antes o gerador
    devolvia arquivos_gerados=[] sem uma palavra, e a MIA concluiu que o
    problema era o formato do arquivo — e abriu chamado."""
    from app.tools import gerador_java

    r = await gerador_java.criar_pacote_sistema_novo(dump_abreviado, "microtec")

    assert r["erro"] == "nenhuma_tabela_reconhecida"
    assert r["tabelas_lidas"] == 3
    assert "cli" in r["todas_as_tabelas"]
    # Tem que sugerir onde procurar, senao a pergunta fica vaga.
    candidatas = r["candidatas_por_entidade"]
    assert "cli" in [c["tabela"] for c in candidatas["cliente"]]
    assert "ensinar_tabela_da_entidade" in r["o_que_dizer_ao_usuario"]


@pytest.mark.anyio
async def test_depois_de_ensinar_a_tabela_o_pacote_sai(dump_abreviado, monkeypatch, tmp_path):
    """A resposta do usuario tem que valer para a proxima chamada."""
    from app import dicionario
    from app.tools import gerador_java

    # ISOLAR OS DOIS destinos, nao so' o dicionario. Na primeira versao deste
    # teste eu isolei `dicionario.ARQ` e esqueci que ensinar_tabela_da_entidade
    # tambem chama `caderno.anotar` — o teste gravou no caderno REAL uma licao
    # dizendo "a tabela cli guarda cliente, confirmado pelo usuario". Nao foi:
    # foi o teste. Na conversa seguinte a MIA repetiu isso como se o usuario
    # tivesse ensinado. Teste que escreve na memoria de producao contamina o
    # produto — e conhecimento falso e' pior que conhecimento faltando.
    from app import caderno

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dicionario.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)
    if hasattr(dicionario.carregar, "cache_clear"):
        dicionario.carregar.cache_clear()

    await gerador_java.ensinar_tabela_da_entidade("cliente", "cli", "cli e o cadastro de clientes")

    r = await gerador_java.criar_pacote_sistema_novo(dump_abreviado, "microtec", ["cliente"])

    assert r.get("erro") != "nenhuma_tabela_reconhecida"
    assert r["arquivos_gerados"], "deveria gerar o step de cliente"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_ensinar_tabela_nao_escreve_fora_do_isolamento(tmp_path, monkeypatch):
    """Guarda contra a contaminacao de 2026-08-27.

    `ensinar_tabela_da_entidade` grava em DOIS lugares — dicionario e caderno.
    Um teste que isola so' um dos dois escreve conhecimento falso na memoria de
    producao, e a MIA passa a citar isso como se o usuario tivesse dito.
    """
    from app import caderno, dicionario
    from app.tools import gerador_java

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)
    if hasattr(dicionario.carregar, "cache_clear"):
        dicionario.carregar.cache_clear()

    await gerador_java.ensinar_tabela_da_entidade("cliente", "tabela_de_teste", "e essa ai")

    escrito = (tmp_path / "licoes.jsonl").read_text(encoding="utf-8")
    assert "tabela_de_teste" in escrito, "deveria gravar no caderno ISOLADO"
    assert (tmp_path / "dic.json").exists(), "deveria gravar no dicionario ISOLADO"


@pytest.mark.anyio
async def test_recusa_gravar_pista_sem_o_usuario_ter_falado(tmp_path, monkeypatch):
    """A MIA chamou isto 3x seguidas com palpite proprio (2026-08-27) e o caderno
    passou a afirmar como confirmado o que ninguem confirmou."""
    from app import caderno, dicionario
    from app.tools import gerador_java

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)

    r = await gerador_java.ensinar_tabela_da_entidade("cliente", "cli", "")

    assert r["erro"] == "sem_confirmacao_do_usuario"
    assert not (tmp_path / "licoes.jsonl").exists(), "nao pode gravar nada"


@pytest.mark.anyio
async def test_grava_citando_o_usuario(tmp_path, monkeypatch):
    from app import caderno, dicionario
    from app.tools import gerador_java

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)
    if hasattr(dicionario.carregar, "cache_clear"):
        dicionario.carregar.cache_clear()

    await gerador_java.ensinar_tabela_da_entidade(
        "cliente", "cli", "sim, cli e a tabela de clientes"
    )

    escrito = (tmp_path / "licoes.jsonl").read_text(encoding="utf-8")
    assert "Usuario disse" in escrito
    assert "cli e a tabela de clientes" in escrito


@pytest.mark.anyio
async def test_citacao_inventada_nao_grava_nada(tmp_path, monkeypatch):
    """A MIA fabricou `Usuario disse: "A tabela cli guarda os clientes"` para
    satisfazer o campo obrigatorio (2026-08-27). Exigir citacao nao basta —
    a citacao precisa ser CONFERIDA contra o que o usuario digitou."""
    from app import caderno, dicionario
    from app.tools import registry

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)
    registry.definir_falas_do_usuario(["quero migrar o sistema novo"])

    r = await registry._ensinar_tabela_da_entidade(
        "cliente", "cli", "A tabela cli guarda os clientes"
    )

    assert r["erro"] == "usuario_nao_mencionou_essa_tabela"
    assert not (tmp_path / "licoes.jsonl").exists()


@pytest.mark.anyio
async def test_grava_quando_o_usuario_realmente_escreveu(tmp_path, monkeypatch):
    from app import caderno, dicionario
    from app.tools import registry

    monkeypatch.setattr(dicionario, "ARQ", tmp_path / "dic.json")
    monkeypatch.setattr(caderno, "ARQ_LICOES", tmp_path / "licoes.jsonl")
    monkeypatch.setattr(caderno, "APRENDIDO", tmp_path)
    registry.definir_falas_do_usuario(["pode usar, a CLI e o cadastro de clientes"])

    r = await registry._ensinar_tabela_da_entidade("cliente", "cli", "usuario confirmou")

    assert "erro" not in r
    assert "cli" in (tmp_path / "licoes.jsonl").read_text(encoding="utf-8")
