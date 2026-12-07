"""Implementacao concreta de SourceAdapter para planilhas Excel (.xlsx/.xls).

Primeira implementacao REAL do contrato `domain.contratos.source_adapter`
(ate aqui so existia o Protocol, sem nenhuma classe concreta) — Excel foi
escolhido para comecar por nao depender de driver de banco (Firebird/MySQL),
so leitura de arquivo local com `openpyxl`.

Cada aba da planilha e' tratada como uma "tabela": `get_tables()` devolve os
nomes das abas, `get_columns()` devolve o cabeçalho (primeira linha
nao-vazia), `sample_data()` devolve poucas linhas — nunca a planilha
inteira, pela regra de ouro do projeto (o motor so trabalha com schema e
amostra, nunca com a base de dados do cliente inteira).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

LIMITE_AMOSTRA_PADRAO = 20


class ArquivoExcelInvalido(ValueError):
    """Erro explicito quando o arquivo nao abre como planilha — falha alto,
    nunca finge que leu algo."""


class LeitorExcel:
    """SourceAdapter concreto para arquivos .xlsx/.xls locais."""

    def __init__(self, caminho: str | Path):
        self._caminho = Path(caminho)
        self._workbook = None

    def connect(self) -> None:
        if not self._caminho.exists():
            raise ArquivoExcelInvalido(f"Arquivo nao encontrado: {self._caminho}")
        try:
            self._workbook = load_workbook(self._caminho, read_only=True, data_only=True)
        except Exception as erro:  # openpyxl lanca varios tipos conforme o problema do arquivo
            raise ArquivoExcelInvalido(f"Nao consegui abrir '{self._caminho.name}' como Excel: {erro}") from erro

    def _planilha(self, nome_aba: str) -> Worksheet:
        if self._workbook is None:
            raise ArquivoExcelInvalido("connect() precisa rodar antes de ler a planilha")
        try:
            return self._workbook[nome_aba]
        except KeyError:
            raise ArquivoExcelInvalido(f"Aba '{nome_aba}' nao existe neste arquivo") from None

    def get_tables(self) -> list[str]:
        if self._workbook is None:
            raise ArquivoExcelInvalido("connect() precisa rodar antes de listar abas")
        return list(self._workbook.sheetnames)

    def get_columns(self, tabela: str) -> list[dict[str, Any]]:
        """Cabecalho = primeira linha nao totalmente vazia da aba."""
        planilha = self._planilha(tabela)
        for linha in planilha.iter_rows(min_row=1, max_row=1, values_only=True):
            cabecalhos = [str(valor).strip() for valor in linha if valor is not None and str(valor).strip()]
            return [{"nome": cabecalho, "tipo": "texto"} for cabecalho in cabecalhos]
        return []

    def _ler_linhas(self, tabela: str, limite: int | None) -> list[dict[str, Any]]:
        """Le linhas de dado (pula o cabecalho e linhas totalmente vazias).
        `limite=None` le a planilha inteira — so' `todas_as_linhas()` usa isso,
        de proposito explicito, nunca como default silencioso."""
        planilha = self._planilha(tabela)
        linhas = planilha.iter_rows(values_only=True)
        try:
            cabecalhos = [str(valor).strip() if valor is not None else "" for valor in next(linhas)]
        except StopIteration:
            return []

        resultado: list[dict[str, Any]] = []
        for linha in linhas:
            if limite is not None and len(resultado) >= limite:
                break
            if all(valor is None for valor in linha):
                continue  # linha totalmente vazia — nao conta
            resultado.append(dict(zip(cabecalhos, linha)))
        return resultado

    def sample_data(self, tabela: str, limite: int = LIMITE_AMOSTRA_PADRAO) -> list[dict[str, Any]]:
        """Amostra pequena — regra de ouro do projeto, nunca a planilha inteira."""
        return self._ler_linhas(tabela, limite)

    def todas_as_linhas(self, tabela: str) -> list[dict[str, Any]]:
        """Le a planilha INTEIRA — uso deliberado e explicito, reservado para
        montar o payload real de migracao (nao para mostrar ao LLM: ali o
        limite continua sendo sample_data)."""
        return self._ler_linhas(tabela, limite=None)
