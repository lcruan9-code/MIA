"""Sanitizacao de telefone — portada 1:1 de StepBase.limparTelefone (host_hotline).

Regra geral herdada do incidente real de producao (bug do telefone com
`replace` de prefixo hardcoded que truncava dados e quebrava inserts): toda
sanitizacao de texto livre deve ser feita por EXTRACAO POSITIVA (regex de
whitelist), nunca por remocao de padroes conhecidos (blacklist).
"""
from __future__ import annotations

import re

_MARCADORES_LEGACY = [
    re.compile(r"\(\s*XX\s*\)\s*9-?", re.IGNORECASE),  # (XX)9-   ou  (xx)9
    re.compile(r"\(\s*0?xx\s*\)", re.IGNORECASE),  # (0xx) | (XX) | (xx)
    re.compile(r"0xx", re.IGNORECASE),  # 0xx solto
    re.compile(r"xx", re.IGNORECASE),  # xx solto
]

_NAO_DIGITO = re.compile(r"[^0-9]")


def extrair_numeros(texto: str | None) -> str:
    """Extrai somente digitos. Base de toda sanitizacao de texto livre aqui."""
    if not texto:
        return ""
    return _NAO_DIGITO.sub("", texto)


def _remover_marcadores_legacy(bruto: str) -> str:
    """Remove placeholders de 'DDD desconhecido' de sistemas legados.

    Ex: "(0xx)91234-5678", "(XX)9-1234-5678", "0xx75 1234". Sem isso,
    extrair_numeros() geraria digitos espurios (ex: "075" vira prefixo errado).
    """
    resultado = bruto
    for padrao in _MARCADORES_LEGACY:
        resultado = padrao.sub("", resultado)
    return resultado


def limpar_telefone(telefone: str | None, max_len: int) -> str:
    """Limpa um telefone com a mesma heuristica do StepBase.limparTelefone real.

    1. Tira marcadores legacy ("(0xx)", "XX", "(XX)9-", etc);
    2. Extrai apenas digitos;
    3. Remove "0" inicial de discagem nacional antiga (quando len > 10);
    4. Detecta e remove DDD duplicado (ex: "7575912345678" -> "75912345678");
    5. Trunca ao tamanho maximo da coluna destino.

    Preserva 0800 (nao remove o "0" inicial e mantem o formato).
    """
    if not telefone:
        return ""

    sem_marcadores = _remover_marcadores_legacy(telefone)
    digitos = extrair_numeros(sem_marcadores)
    if not digitos:
        return ""

    if digitos.startswith("0800"):
        return digitos[:max_len] if len(digitos) > max_len else digitos

    if digitos.startswith("0") and len(digitos) > 10:
        digitos = digitos[1:]

    if 12 <= len(digitos) <= 13:
        ddd1, ddd2 = digitos[0:2], digitos[2:4]
        if ddd1 == ddd2:
            digitos = digitos[2:]

    if len(digitos) > 11:
        digitos = digitos[-11:]

    return digitos[:max_len] if len(digitos) > max_len else digitos
