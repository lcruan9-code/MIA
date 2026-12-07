"""Encoding legado (ISO-8859-1/Windows-1252) em dumps Firebird do Windows.

Nunca assumir UTF-8 em texto de origem legada — o mesmo erro documentado em
producao (Firebird ISC 335544565 "Cannot transliterate") acontece quando o
driver tenta decodificar como UTF-8 um texto que foi gravado em CP1252/Latin-1
pelo Windows. A leitura correta e' byte a byte, com charset explicito e modo
leniente (nunca lancar excecao por causa de um caractere legado sujo).
"""
from __future__ import annotations

_ENCODING_LEGADO = "cp1252"


def decodificar_legado(bruto: bytes | str | None, encoding: str = _ENCODING_LEGADO) -> str:
    """Decodifica bytes de origem legada. Str ja decodificada passa direto."""
    if bruto is None:
        return ""
    if isinstance(bruto, str):
        return bruto
    return bruto.decode(encoding, errors="replace")
