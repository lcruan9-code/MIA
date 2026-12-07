"""Camada 1 do protocolo do orquestrador, sobre o schema real de destino."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
for caminho in (RAIZ, RAIZ / "agent"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.tools import validacao_estrutural as ve  # noqa: E402


def test_le_o_schema_real_do_destino():
    schema = ve.schema_do_destino()
    assert len(schema) > 200, "banco_novo.sql tem 235 tabelas"
    assert "cpf_cnpj" in schema["cliente"]


def test_aprova_insert_com_colunas_que_existem():
    r = ve.validar_sql("INSERT INTO `cliente` (`id`,`cpf_cnpj`,`ie`) VALUES (1,'x','y');")
    assert r["aprovado"] is True
    assert r["problemas"] == []


def test_bloqueia_coluna_inexistente():
    """Nao quebra a geracao do dump — quebra o import, no cliente, depois."""
    r = ve.validar_sql("INSERT INTO `cliente` (`id`,`nao_existe_no_lc`) VALUES (1,'x');")
    assert r["aprovado"] is False
    assert r["problemas"][0]["colunas_inexistentes"] == ["nao_existe_no_lc"]
    assert r["problemas"][0]["tipo"] == "estrutura"
    assert "BLOQUEADO" in r["veredito"]


def test_bloqueia_tabela_inexistente():
    r = ve.validar_sql("INSERT INTO `tabela_que_nao_existe` (`id`) VALUES (1);")
    assert r["aprovado"] is False
    assert "nao existe em banco_novo.sql" in r["problemas"][0]["erro"]


def test_erro_repetido_em_milhares_de_insert_vira_uma_linha():
    """Dump real repete o mesmo INSERT por linha; sem dedup a resposta estoura."""
    sql = "INSERT INTO `cliente` (`id`,`fantasma`) VALUES (1,'x');\n" * 500
    r = ve.validar_sql(sql)
    assert len(r["problemas"]) == 1


def test_dump_sem_insert_e_aprovado_e_declara_o_limite():
    r = ve.validar_sql("-- so comentarios\nDROP TABLE `x`;")
    assert r["aprovado"] is True
    assert "origem x destino" in r["fora_do_escopo"]


@pytest.mark.parametrize("sql", [
    "insert into cliente (id, cpf_cnpj) values (1,'x');",   # minusculo, sem crase
    "INSERT INTO `cliente`(`id`,`cpf_cnpj`) VALUES (1,'x');",  # sem espaco
])
def test_reconhece_variacoes_de_escrita_do_insert(sql):
    assert ve.validar_sql(sql)["tabelas_no_dump"] == ["cliente"]
