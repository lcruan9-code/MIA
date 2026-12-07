"""Adaptadores de leitura de banco de origem e detecao de SGBD."""
from __future__ import annotations

from .detectar_sgbd import InfoSGBD, detectar
from .firebird_adapter import FirebirdAdapter, LeituraFirebirdErro

__all__ = ["FirebirdAdapter", "InfoSGBD", "LeituraFirebirdErro", "detectar"]
