"""Leitura de schema de um banco staged — UMA porta de entrada para todos.

Existia em dois lugares com regras diferentes, e isso quebrou uma migracao
real em 2026-08-27 (MiCROTEC): `analisar_banco_enviado` ramificava por SGBD e
leu o dump MySQL certinho (54 tabelas), enquanto `criar_pacote_sistema_novo`
tinha `FirebirdAdapter` cravado no codigo e tentou abrir o mesmo `.sql` como
Firebird. A MIA viu as duas respostas, concluiu (corretamente) que o bloqueio
era do lado do worker e abriu chamado — para um bug que estava aqui.

Duas ferramentas que leem o mesmo arquivo nao podem discordar sobre o que ele
e'. Por isso a deteccao e o roteamento moram aqui, e ninguem mais escolhe
adapter por conta propria.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from infrastructure.database.detectar_sgbd import detectar


def ler(caminho: Path) -> dict[str, Any]:
    """Devolve {tabelas: [{nome, colunas:[{nome,tipo}]}], sgbd, conectado, ...}.

    Nunca levanta: quem chama precisa poder explicar a falha ao usuario.
    """
    from infrastructure.database.firebird_adapter import (  # noqa: PLC0415
        FirebirdAdapter,
        LeituraFirebirdErro,
    )
    from .banco import _tabelas_de_dump  # noqa: PLC0415

    info = detectar(caminho)
    resultado: dict[str, Any] = {
        "sgbd": info.sgbd,
        "versao": info.versao,
        "tabelas": [],
        "conectado": False,
    }

    if info.sgbd == "firebird":
        try:
            adapter = FirebirdAdapter(caminho)
            adapter.connect()
            resultado["tabelas"] = [
                {"nome": t, "colunas": adapter.get_columns(t), "total_linhas": "desconhecido"}
                for t in adapter.get_tables()
            ]
            resultado["conectado"] = True
        except LeituraFirebirdErro as erro:
            resultado["erro_conexao"] = str(erro)
        return resultado

    if info.sgbd in {"dump_sql", "mysql", "mysqldump"}:
        # Dump nao precisa de conexao: os CREATE TABLE estao no proprio texto.
        # Restaurar so' para ler o schema levaria minutos e exigiria servidor.
        #
        # `_tabelas_de_dump` le so' os primeiros 4 MB — suficiente para dump
        # pequeno, mentiroso para dump grande: no MiCROTEC (112 MB) mostrava 54
        # tabelas de 112, e a tabela de produto (`pro`) ficava fora. A MIA
        # trabalhava achando que via o banco inteiro. Quando o corte esconde
        # tabela, completamos a lista lendo o arquivo todo em streaming.
        resultado["tabelas"] = _tabelas_de_dump(caminho)
        resultado["tabelas"] = _completar_tabelas_truncadas(caminho, resultado["tabelas"])
        resultado["conectado"] = bool(resultado["tabelas"])
        if not resultado["tabelas"]:
            resultado["erro_conexao"] = "Nenhum CREATE TABLE encontrado no dump."
        return resultado

    resultado["erro_conexao"] = (
        f"Leitura de schema para '{info.sgbd}' ainda nao implementada. "
        + (
            "Backup PostgreSQL precisa de pg_restore num container — o worker faz "
            "isso na migracao, mas a MIA nao le o schema antes."
            if info.sgbd == "postgres"
            else "Restaure a origem e mande um dump .sql, ou informe o sistema."
        )
    )
    return resultado


def _completar_tabelas_truncadas(
    caminho: Path, lidas: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Acrescenta as tabelas que ficaram fora do corte de leitura do dump."""
    from . import amostra_dados  # noqa: PLC0415

    try:
        todas = amostra_dados.tabelas_do_arquivo(caminho)
    except OSError:
        return lidas

    ja_vistas = {str(t.get("nome") or "").lower() for t in lidas}
    faltantes = [n for n in todas if n.lower() not in ja_vistas]
    if not faltantes:
        return lidas

    # Sem colunas: o CREATE dessas ficou alem do corte. O nome ja' basta para a
    # MIA saber que a tabela EXISTE e pedir amostra dela.
    return lidas + [
        {
            "nome": nome,
            "colunas": [],
            "total_linhas": "desconhecido",
            "observacao": "colunas nao lidas (dump grande) — use amostrar_tabela",
        }
        for nome in faltantes
    ]


def colunas_por_tabela(schema: dict[str, Any]) -> dict[str, list[str]]:
    """Achata o schema para {TABELA: [COLUNA, ...]}, que e' o que o mapeador usa."""
    saida: dict[str, list[str]] = {}
    for tabela in schema.get("tabelas") or []:
        nome = str(tabela.get("nome") or "")
        if not nome:
            continue
        colunas = []
        for coluna in tabela.get("colunas") or []:
            if isinstance(coluna, dict):
                bruto = coluna.get("nome")
            else:
                bruto = coluna
            if bruto:
                colunas.append(str(bruto))
        saida[nome] = colunas
    return saida
