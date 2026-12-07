"""Remove pontuacao de codigos fiscais (NCM, CEST, etc).

Port fiel da transformacao usada no worker-java real para NCM:
`TRIM(ncm)`, `REPLACE(',','')`, `REPLACE('.','')` (ver
base_conhecimento/host.json, campo produto.trib_genero / ncm.codigo, e
contexto.MD original: "Correcao de NCM: replace(replace(ncm,',',''),'.','')
aplicado antes da insercao").
"""
from __future__ import annotations


def remover_pontuacao(valor: str | None) -> str:
    if not valor:
        return ""
    return valor.strip().replace(",", "").replace(".", "")
