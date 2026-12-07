"""Motor de regras de execucao adaptativa.

Implementa o conceito central do guia de aprendizado adaptativo: a MIA nao
executa migracao com regras fixas, mas constroi REGRAS_EXECUCAO a partir da
intencao do usuario e as aplica no momento da montagem dos dados.

Estrutura das regras:
{
    "entidades": ["produto", "cliente"],          # selecao de entidades
    "transformacoes": [
        {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
        {"campo": "estoque", "expressao": "max(0, estoque)"}
    ],
    "defaults": [
        {"campo": "preco_custo", "valor": "10.00"}
    ],
    "validacoes": [
        {"campo": "nome", "condicao": "nome != ''", "mensagem": "Nome obrigatorio"}
    ]
}

A avaliacao de expressoes e' segura (AST restrita): so' operacoes
aritmeticas, comparacoes e funcoes permitidas explicitamente.
"""
from __future__ import annotations

import ast
import operator
from dataclasses import dataclass, field
from typing import Any, Callable


class ExpressaoInvalida(ValueError):
    """Expressao de transformacao/validacao nao e' segura ou nao pode ser avaliada."""


class ValidacaoFalhou(ValueError):
    """Uma regra de validacao falhou para um registro especifico."""


_OPERADORES_BINARIOS: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_OPERADORES_UNARIOS: dict[type, Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_OPERADORES_COMPARACAO: dict[type, Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

_FUNCOES_PERMITIDAS: dict[str, Callable[..., Any]] = {
    "max": max,
    "min": min,
    "abs": abs,
    "round": round,
}


def _converter_numero(valor: str) -> int | float | str:
    """Tenta converter string para int/float; se nao der, retorna a string."""
    try:
        if "." in valor or "," in valor:
            return float(valor.replace(",", "."))
        return int(valor)
    except (ValueError, TypeError):
        return valor


def _validar_no_ast(no: ast.AST) -> None:
    """Garante que o no AST so' usa construcoes permitidas.

    Levanta ExpressaoInvalida se encontrar operador, funcao ou no nao
    autorizado. Nao avalia valores — so' rejeita codigo inseguro.
    """
    if isinstance(no, ast.Expression):
        _validar_no_ast(no.body)
        return

    if isinstance(no, (ast.Constant, ast.Name)):
        return

    if isinstance(no, ast.BinOp):
        if type(no.op) not in _OPERADORES_BINARIOS:
            raise ExpressaoInvalida(f"Operador nao permitido: {type(no.op).__name__}")
        _validar_no_ast(no.left)
        _validar_no_ast(no.right)
        return

    if isinstance(no, ast.UnaryOp):
        if type(no.op) not in _OPERADORES_UNARIOS:
            raise ExpressaoInvalida(f"Operador unario nao permitido: {type(no.op).__name__}")
        _validar_no_ast(no.operand)
        return

    if isinstance(no, ast.Compare):
        if any(type(op) not in _OPERADORES_COMPARACAO for op in no.ops):
            raise ExpressaoInvalida("Comparador nao permitido")
        _validar_no_ast(no.left)
        for comparador in no.comparators:
            _validar_no_ast(comparador)
        return

    if isinstance(no, ast.BoolOp):
        if not isinstance(no.op, (ast.And, ast.Or)):
            raise ExpressaoInvalida("Operador booleano nao permitido")
        for valor in no.values:
            _validar_no_ast(valor)
        return

    if isinstance(no, ast.Call):
        if not isinstance(no.func, ast.Name):
            raise ExpressaoInvalida("Apenas chamadas de funcoes simples sao permitidas")
        if no.func.id not in _FUNCOES_PERMITIDAS:
            raise ExpressaoInvalida(f"Funcao '{no.func.id}' nao permitida")
        for arg in no.args:
            _validar_no_ast(arg)
        return

    raise ExpressaoInvalida(f"No AST nao permitido: {type(no).__name__}")


def _validar_expressao(expressao: str) -> None:
    """Valida sintaxe e seguranca de uma expressao sem avalia-la."""
    try:
        arvore = ast.parse(expressao, mode="eval")
    except SyntaxError as erro:
        raise ExpressaoInvalida(f"Sintaxe invalida em '{expressao}': {erro}") from erro
    _validar_no_ast(arvore)


def _avaliar_expressao(expressao: str, registro: dict[str, str]) -> Any:
    """Avalia uma expressao simples de forma segura usando AST.

    Suporta: numeros, operadores + - * / // % **, comparacoes, parenteses,
    variaveis (nomes de campos do registro), e as funcoes max/min/abs/round.
    """
    try:
        arvore = ast.parse(expressao, mode="eval")
    except SyntaxError as erro:
        raise ExpressaoInvalida(f"Sintaxe invalida em '{expressao}': {erro}") from erro

    def _avaliar_no(no: ast.AST) -> Any:
        if isinstance(no, ast.Expression):
            return _avaliar_no(no.body)

        if isinstance(no, ast.Constant):
            return no.value

        if isinstance(no, ast.Name):
            if no.id in _FUNCOES_PERMITIDAS:
                return _FUNCOES_PERMITIDAS[no.id]
            return _converter_numero(registro.get(no.id, ""))

        if isinstance(no, ast.BinOp):
            esq = _avaliar_no(no.left)
            dir_ = _avaliar_no(no.right)
            op_type = type(no.op)
            if op_type not in _OPERADORES_BINARIOS:
                raise ExpressaoInvalida(f"Operador nao permitido: {op_type.__name__}")
            return _OPERADORES_BINARIOS[op_type](esq, dir_)

        if isinstance(no, ast.UnaryOp):
            valor = _avaliar_no(no.operand)
            op_type = type(no.op)
            if op_type not in _OPERADORES_UNARIOS:
                raise ExpressaoInvalida(f"Operador unario nao permitido: {op_type.__name__}")
            return _OPERADORES_UNARIOS[op_type](valor)

        if isinstance(no, ast.Compare):
            esq = _avaliar_no(no.left)
            for operador, comparador in zip(no.ops, no.comparators):
                op_type = type(operador)
                if op_type not in _OPERADORES_COMPARACAO:
                    raise ExpressaoInvalida(f"Comparador nao permitido: {op_type.__name__}")
                dir_ = _avaliar_no(comparador)
                if not _OPERADORES_COMPARACAO[op_type](esq, dir_):
                    return False
                esq = dir_
            return True

        if isinstance(no, ast.BoolOp):
            valores = [_avaliar_no(v) for v in no.values]
            if isinstance(no.op, ast.And):
                return all(valores)
            if isinstance(no.op, ast.Or):
                return any(valores)
            raise ExpressaoInvalida("Operador booleano nao permitido")

        if isinstance(no, ast.Call):
            if not isinstance(no.func, ast.Name):
                raise ExpressaoInvalida("Apenas chamadas de funcoes simples sao permitidas")
            func = _avaliar_no(no.func)
            if func not in _FUNCOES_PERMITIDAS.values():
                raise ExpressaoInvalida(f"Funcao '{no.func.id}' nao permitida")
            args = [_avaliar_no(a) for a in no.args]
            return func(*args)

        raise ExpressaoInvalida(f"No AST nao permitido: {type(no).__name__}")

    return _avaliar_no(arvore)


@dataclass(frozen=True)
class RegrasExecucao:
    """Regras dinamicas construidas a partir da intencao do usuario."""

    entidades: tuple[str, ...] = ()
    transformacoes: tuple[dict[str, str], ...] = ()
    defaults: tuple[dict[str, str], ...] = ()
    validacoes: tuple[dict[str, str], ...] = ()

    @classmethod
    def a_partir_de_dict(cls, dados: dict[str, Any] | None) -> "RegrasExecucao":
        if not dados:
            return cls()
        instancia = cls(
            entidades=tuple(dados.get("entidades", [])),
            transformacoes=tuple(dados.get("transformacoes", [])),
            defaults=tuple(dados.get("defaults", [])),
            validacoes=tuple(dados.get("validacoes", [])),
        )
        instancia.validar()
        return instancia

    def validar(self) -> None:
        """Valida sintaxe e seguranca de todas as expressoes sem avalia-las.

        Levanta ExpressaoInvalida se alguma transformacao ou validacao usar
        operador/funcao/no nao permitido.
        """
        for transf in self.transformacoes:
            expressao = transf.get("expressao", "")
            if expressao:
                _validar_expressao(expressao)
        for val in self.validacoes:
            condicao = val.get("condicao", "")
            if condicao:
                _validar_expressao(condicao)

    def aplicar(self, registros: list[dict[str, str]]) -> list[dict[str, str]]:
        """Aplica defaults, transformacoes e validacoes nos registros."""
        resultado: list[dict[str, str]] = []
        for registro in registros:
            novo = dict(registro)

            # Defaults primeiro: preenche campos ausentes/vazios
            for def_ in self.defaults:
                campo = def_["campo"]
                if not novo.get(campo):
                    novo[campo] = str(def_["valor"])

            # Transformacoes: calculam novos valores a partir de expressoes
            for transf in self.transformacoes:
                campo = transf["campo"]
                expressao = transf["expressao"]
                try:
                    valor = _avaliar_expressao(expressao, novo)
                except ExpressaoInvalida:
                    raise
                except Exception as erro:
                    raise ExpressaoInvalida(
                        f"Erro ao avaliar '{expressao}' para campo '{campo}': {erro}"
                    ) from erro
                novo[campo] = str(valor)

            # Validacoes: falha alto se condicao nao for atendida
            for val in self.validacoes:
                campo = val["campo"]
                condicao = val["condicao"]
                mensagem = val.get("mensagem", f"Validacao falhou para '{campo}'")
                try:
                    ok = bool(_avaliar_expressao(condicao, novo))
                except Exception as erro:
                    raise ExpressaoInvalida(
                        f"Erro ao avaliar validacao '{condicao}': {erro}"
                    ) from erro
                if not ok:
                    raise ValidacaoFalhou(mensagem)

            resultado.append(novo)
        return resultado
