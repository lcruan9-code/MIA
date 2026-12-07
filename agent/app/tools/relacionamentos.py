"""Descobre que uma coluna aponta para OUTRA TABELA, conferindo os valores.

Sistema legado normaliza: a tabela de cliente nao guarda o endereco, guarda um
`idendr` que aponta para a tabela `endr`. Olhando so' a tabela `cli`, o
perfilador ve uma coluna de inteiros sem sentido — e foi exatamente onde a MIA
parou em 2026-08-27 e pediu print da tela, dizendo que "os nomes estao todos
criptados (idendr, idprf...)".

Nao estavam criptados. Estavam APONTANDO. E dava para provar: se os valores de
`cli.idendr` sao ids que existem em `endr`, a ligacao esta demonstrada — sem
adivinhar por nome de coluna e sem pedir nada ao usuario.

O teste e' de conteudo, nao de nomenclatura: sobreposicao alta dos valores com
os ids da outra tabela. Uma coluna chamada `idendr` que NAO casa com `endr` nao
vira relacionamento aqui, e uma coluna chamada `x7` que casa, vira.
"""
from __future__ import annotations

import re
from typing import Any

# Abaixo disso a sobreposicao pode ser coincidencia entre duas sequencias de
# inteiros pequenos. Acima, os valores estao mesmo apontando para la'.
SOBREPOSICAO_MINIMA = 0.8
# Coluna com poucos valores distintos casa com qualquer sequencia de ids por
# acaso: com 3 valores, `cntrib` (0/1/2) "apontava" para a tabela de aliquotas.
# 10 ja' torna a coincidencia improvavel.
MINIMO_DE_VALORES_DISTINTOS = 10

_INTEIRO = re.compile(r"^\d{1,18}$")


def _ids_da_tabela(colunas: list[str], linhas: list[list[str]]) -> set[str]:
    """Valores da coluna-chave: `id` quando existe, senao a primeira coluna."""
    if not colunas or not linhas:
        return set()
    indice = 0
    for candidata in ("id", "codigo", "cod"):
        if candidata in [c.lower() for c in colunas]:
            indice = [c.lower() for c in colunas].index(candidata)
            break
    return {
        l[indice].strip()
        for l in linhas
        if indice < len(l) and _INTEIRO.match(l[indice].strip() or "x")
    }


def seguir_cadeia(
    tabelas: dict[str, tuple[list[str], list[list[str]]]],
    origem: str,
    profundidade: int = 2,
) -> dict[str, Any]:
    """Segue os relacionamentos alem do primeiro salto, e perfila o destino.

    Legado normaliza em cadeia: `cli.idendr` -> `endr`, e `endr` nao tem
    endereco nenhum — tem `idc`, `idb`, `idr` apontando para cidade, bairro e
    rua em tabelas separadas. Parar no primeiro salto entrega uma tabela de
    inteiros e nenhuma resposta; e' onde a MIA desistiu e pediu print.

    O usuario nao sabe que existe normalizacao em niveis. Nao ha' o que
    perguntar a ele aqui — ha' o que percorrer.
    """
    from . import perfil_semantico  # noqa: PLC0415

    visitadas: set[str] = {origem}
    fila = [(origem, 0)]
    caminhos: list[dict[str, Any]] = []

    while fila:
        atual, nivel = fila.pop(0)
        if nivel >= profundidade:
            continue
        for ligacao in descobrir(tabelas, atual).get("ligacoes", []):
            # Quando ids sao sequenciais, varias tabelas casam com a mesma
            # coluna. Se a primeira ja' foi visitada, seguir para a proxima em
            # vez de abandonar a coluna: `endr.idb` casava com `cli` (ja' vista)
            # E com `bai`, e a tabela de bairro — que era a resposta — nunca era
            # alcancada.
            candidatas = [ligacao] + list(ligacao.get("outras") or [])
            alvo = next(
                (c["aponta_para"] for c in candidatas if c["aponta_para"] not in visitadas),
                None,
            )
            if alvo is None:
                continue
            visitadas.add(alvo)
            colunas, linhas = tabelas.get(alvo, ([], []))
            perfil = perfil_semantico.perfilar_tabela(colunas, linhas) if linhas else {}
            campos = {
                campo: candidatas[0]["coluna"]
                for campo, candidatas in (perfil.get("campos_sugeridos") or {}).items()
                if candidatas
            }
            caminhos.append(
                {
                    "de": atual,
                    "coluna": ligacao["coluna"],
                    "para": alvo,
                    "sobreposicao": ligacao["sobreposicao"],
                    "nivel": nivel + 1,
                    "campos_do_lc_na_tabela_destino": campos,
                    "colunas": colunas[:8],
                }
            )
            fila.append((alvo, nivel + 1))

    uteis = [c for c in caminhos if c["campos_do_lc_na_tabela_destino"]]
    return {
        "origem": origem,
        "caminhos": caminhos,
        "resumo": (
            "Campos encontrados em tabelas ligadas: "
            + "; ".join(
                f"{c['de']}.{c['coluna']} -> {c['para']} tem "
                f"{', '.join(c['campos_do_lc_na_tabela_destino'])}"
                for c in uteis[:6]
            )
            if uteis
            else f"Segui {len(caminhos)} ligacao(oes) a partir de {origem} e nenhuma "
            "tabela destino trouxe campo reconhecivel do LC."
        ),
        "como_usar": (
            "Campo que nao esta na tabela principal costuma estar numa tabela ligada — "
            "endereco quase sempre e' assim. Para migrar, o step precisa fazer JOIN "
            "por essa coluna. Diga isso ao usuario em portugues ('o endereco esta numa "
            "tabela separada, ligada por X'), nao peca print por causa disso."
        ),
    }


def descobrir(
    tabelas: dict[str, tuple[list[str], list[list[str]]]], origem: str
) -> dict[str, Any]:
    """Para cada coluna numerica de `origem`, para qual tabela ela aponta."""
    if origem not in tabelas:
        return {"erro": "tabela_sem_dados", "tabela": origem}

    colunas, linhas = tabelas[origem]
    ids_por_tabela = {
        nome: _ids_da_tabela(cols, ls)
        for nome, (cols, ls) in tabelas.items()
        if nome != origem and ls
    }

    # A propria chave primaria da tabela nao aponta para lugar nenhum — ela e'
    # o destino, nao a origem. Sem excluir, `cli.id` "apontava" para `cest`.
    chave_primaria = next(
        (c for c in ("id", "codigo", "cod") if c in [x.lower() for x in colunas]), None
    )

    ligacoes: list[dict[str, Any]] = []
    for indice, coluna in enumerate(colunas):
        if chave_primaria and coluna.lower() == chave_primaria:
            continue
        valores = {
            l[indice].strip()
            for l in linhas
            if indice < len(l) and _INTEIRO.match(l[indice].strip() or "x")
        }
        valores.discard("0")
        if len(valores) < MINIMO_DE_VALORES_DISTINTOS:
            continue

        melhores = []
        for alvo, ids in ids_por_tabela.items():
            if not ids:
                continue
            cobertos = len(valores & ids) / len(valores)
            if cobertos >= SOBREPOSICAO_MINIMA:
                melhores.append(
                    {
                        "aponta_para": alvo,
                        "sobreposicao": round(cobertos, 2),
                        "valores_conferidos": len(valores),
                    }
                )
        if not melhores:
            continue
        # Nome parecido com a tabela desempata, mas nunca decide sozinho: o que
        # qualifica e' a sobreposicao dos valores.
        melhores.sort(
            key=lambda m: (-m["sobreposicao"], 0 if m["aponta_para"] in coluna.lower() else 1)
        )
        ligacoes.append({"coluna": coluna, **melhores[0], "outras": melhores[1:3]})

    return {
        "tabela": origem,
        "ligacoes": ligacoes,
        "resumo": (
            f"{len(ligacoes)} coluna(s) de {origem} apontam para outra tabela: "
            + ", ".join(f"{l['coluna']} -> {l['aponta_para']}" for l in ligacoes[:6])
            if ligacoes
            else f"Nenhuma coluna de {origem} casa com os ids de outra tabela."
        ),
        "como_usar": (
            "Coluna que aponta para outra tabela NAO e' campo do LC — e' caminho. "
            "Se o endereco do cliente nao esta na tabela dele, provavelmente esta "
            "na tabela apontada: perfile ELA para achar logradouro, bairro e cidade. "
            "Isto e' provado pelos valores, nao pelo nome da coluna."
        ),
    }
