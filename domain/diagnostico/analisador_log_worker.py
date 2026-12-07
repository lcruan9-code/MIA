"""Analisador e extrator de causas raizes de erros em logs do worker-java."""
from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class TipoFalha(str, enum.Enum):
    TRUNCAMENTO_TEXTO = "truncamento_texto"
    VALOR_NULO = "valor_nulo"
    FOREIGN_KEY = "foreign_key"
    COLUNA_INEXISTENTE = "coluna_inexistente"
    OVERFLOW_NUMERICO = "overflow_numerico"
    DUPLICIDADE = "duplicidade"
    ERRO_SINTAXE_SQL = "erro_sintaxe_sql"
    DESCARTE_TOTAL = "descarte_total"
    FALHA_CONEXAO_DRIVER = "falha_conexao_driver"
    DESCONHECIDO = "desconhecido"


# Tamanhos padrao conhecidos das colunas no schema lc_sistemas (banco_novo.sql)
TAMANHOS_PADRAO_COLUNAS: dict[str, dict[str, int]] = {
    "cliente": {
        "telefone": 20,
        "telefone2": 20,
        "celular": 20,
        "celular2": 20,
        "fax": 20,
        "nome": 100,
        "fantasia": 100,
        "cnpj_cpf": 20,
        "rg_ie": 20,
        "endereco": 100,
        "numero": 20,
        "bairro": 60,
        "cep": 10,
        "email": 100,
        "cidade": 60,
        "estado": 2,
    },
    "fornecedores": {
        "telefone": 20,
        "telefone2": 20,
        "fax": 20,
        "nome": 100,
        "fantasia": 100,
        "cnpj_cpf": 20,
        "rg_ie": 20,
        "endereco": 100,
        "bairro": 60,
        "cep": 10,
        "email": 100,
    },
    "produto": {
        "nome": 100,
        "referencia": 60,
        "codigo_barras": 20,
        "ncm": 10,
        "cest": 7,
        "unidade": 6,
    },
}

VALORES_DEFAULT_NULOS: dict[str, str] = {
    "preco_custo": "0.000",
    "preco_venda": "0.000",
    "estoque": "0.000",
    "id_empresa": "1",
    "id_cidade": "1",
    "id_estado": "1",
    "id_cst": "15",
    "id_cfop": "289",
}

# Regexes para diagnostico de logs JDBC do H2/MySQL
_RE_TRUNCATION = re.compile(
    r"Data truncation:\s*Data too long for column '(?P<coluna>\w+)' at row (?P<row>\d+)",
    re.IGNORECASE,
)
_RE_NOT_NULL = re.compile(
    r"Column '(?P<coluna>\w+)' cannot be null",
    re.IGNORECASE,
)
_RE_FOREIGN_KEY = re.compile(
    r"foreign key constraint fails \(`.*?`\.`(?P<tabela>\w+)`, CONSTRAINT `(?P<fk>\w+)` FOREIGN KEY \(`(?P<coluna>\w+)\`\)",
    re.IGNORECASE,
)
_RE_UNKNOWN_COLUMN = re.compile(
    r"Unknown column '(?P<coluna>\w+)' in '(?P<contexto>[^']+)'",
    re.IGNORECASE,
)
_RE_NUMERIC_RANGE = re.compile(
    r"Numeric value out of range.*?for column '(?P<coluna>\w+)'",
    re.IGNORECASE,
)
_RE_DUPLICATE = re.compile(
    r"Duplicate entry '(?P<valor>[^']+)' for key '(?P<key>[^']+)'",
    re.IGNORECASE,
)
_RE_DRIVER_NOT_FOUND = re.compile(
    r"No suitable driver found for (?P<url>[^\s]+)",
    re.IGNORECASE,
)
_RE_STEP_TAG = re.compile(r"\[(?P<step>\w+Step)\]", re.IGNORECASE)


@dataclass
class DiagnosticoFalha:
    tipo_falha: TipoFalha
    step_afetado: str = ""
    tabela_destino: str = ""
    coluna_destino: str = ""
    tamanho_maximo_esperado: int | None = None
    mensagem_erro: str = ""
    linha_log: str = ""
    acao_sugerida: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tipo_falha": self.tipo_falha.value,
            "step_afetado": self.step_afetado,
            "tabela_destino": self.tabela_destino,
            "coluna_destino": self.coluna_destino,
            "tamanho_maximo_esperado": self.tamanho_maximo_esperado,
            "mensagem_erro": self.mensagem_erro,
            "linha_log": self.linha_log,
            "acao_sugerida": self.acao_sugerida,
        }


def _inferir_tabela_do_step(step_nome: str) -> str:
    s = step_nome.lower()
    if "cliente" in s:
        return "cliente"
    if "produto" in s:
        return "produto"
    if "fornecedor" in s:
        return "fornecedores"
    if "receber" in s:
        return "receber"
    if "pagar" in s:
        return "pagar"
    if "categoria" in s:
        return "categoria"
    if "unidade" in s:
        return "unidade"
    if "ncm" in s:
        return "ncm"
    if "cest" in s:
        return "cest"
    return ""


def analisar_logs(linhas_log: list[str]) -> list[DiagnosticoFalha]:
    """Analisa lista de linhas de log do worker e extrai diagnosticos estruturados."""
    diagnosticos: list[DiagnosticoFalha] = []
    step_atual = ""
    for linha in linhas_log:
        linha_str = str(linha).strip()
        m_step = _RE_STEP_TAG.search(linha_str)
        if m_step:
            step_atual = m_step.group("step")

        # 1. Truncamento de dados
        m_trunc = _RE_TRUNCATION.search(linha_str)
        if m_trunc:
            coluna = m_trunc.group("coluna").lower()
            tabela = _inferir_tabela_do_step(step_atual)
            tam_max = TAMANHOS_PADRAO_COLUNAS.get(tabela, {}).get(coluna, 20)
            acao = {
                "acao": "ajustar_fit",
                "coluna": coluna,
                "tamanho": tam_max,
                "metodo": "limparTelefone" if "fone" in coluna or "celular" in coluna else f"fit({tam_max})",
            }
            diagnosticos.append(
                DiagnosticoFalha(
                    tipo_falha=TipoFalha.TRUNCAMENTO_TEXTO,
                    step_afetado=step_atual,
                    tabela_destino=tabela,
                    coluna_destino=coluna,
                    tamanho_maximo_esperado=tam_max,
                    mensagem_erro=linha_str,
                    linha_log=linha_str,
                    acao_sugerida=acao,
                )
            )
            continue

        # 2. Coluna NOT NULL
        m_null = _RE_NOT_NULL.search(linha_str)
        if m_null:
            coluna = m_null.group("coluna").lower()
            tabela = _inferir_tabela_do_step(step_atual)
            default_val = VALORES_DEFAULT_NULOS.get(coluna, "")
            acao = {
                "acao": "adicionar_fallback_nulo",
                "coluna": coluna,
                "default": default_val,
            }
            diagnosticos.append(
                DiagnosticoFalha(
                    tipo_falha=TipoFalha.VALOR_NULO,
                    step_afetado=step_atual,
                    tabela_destino=tabela,
                    coluna_destino=coluna,
                    mensagem_erro=linha_str,
                    linha_log=linha_str,
                    acao_sugerida=acao,
                )
            )
            continue

        # 3. Foreign Key Constraint Failure
        m_fk = _RE_FOREIGN_KEY.search(linha_str)
        if m_fk:
            tabela = m_fk.group("tabela").lower()
            coluna = m_fk.group("coluna").lower()
            acao = {
                "acao": "validar_fk_ou_ordem",
                "tabela": tabela,
                "coluna": coluna,
            }
            diagnosticos.append(
                DiagnosticoFalha(
                    tipo_falha=TipoFalha.FOREIGN_KEY,
                    step_afetado=step_atual,
                    tabela_destino=tabela,
                    coluna_destino=coluna,
                    mensagem_erro=linha_str,
                    linha_log=linha_str,
                    acao_sugerida=acao,
                )
            )
            continue

        # 4. Unknown column
        m_col = _RE_UNKNOWN_COLUMN.search(linha_str)
        if m_col:
            coluna = m_col.group("coluna").lower()
            tabela = _inferir_tabela_do_step(step_atual)
            acao = {"acao": "remover_ou_renomear_coluna", "coluna": coluna}
            diagnosticos.append(
                DiagnosticoFalha(
                    tipo_falha=TipoFalha.COLUNA_INEXISTENTE,
                    step_afetado=step_atual,
                    tabela_destino=tabela,
                    coluna_destino=coluna,
                    mensagem_erro=linha_str,
                    linha_log=linha_str,
                    acao_sugerida=acao,
                )
            )
            continue

        # 5. Driver JDBC faltando
        m_driver = _RE_DRIVER_NOT_FOUND.search(linha_str)
        if m_driver:
            url = m_driver.group("url")
            acao = {"acao": "adicionar_jar_classpath", "url": url}
            diagnosticos.append(
                DiagnosticoFalha(
                    tipo_falha=TipoFalha.FALHA_CONEXAO_DRIVER,
                    step_afetado=step_atual,
                    mensagem_erro=linha_str,
                    linha_log=linha_str,
                    acao_sugerida=acao,
                )
            )
            continue

    return diagnosticos


def analisar_arquivo_log(caminho_log: Path | str) -> list[DiagnosticoFalha]:
    """Carrega arquivo de log em disco e extrai diagnosticos."""
    p = Path(caminho_log)
    if not p.exists():
        return []
    texto = p.read_text(encoding="utf-8", errors="replace")
    return analisar_logs(texto.splitlines())
