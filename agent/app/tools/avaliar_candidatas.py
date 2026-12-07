"""Qual tabela REALMENTE guarda a entidade — por evidencia, nao por nome.

Incidente que motivou (2026-08-27): perguntada onde estavam os produtos, a MIA
ofereceu seis cartoes — `produtos`, `prod`, `cmpitns`, `itns`, `kardex`,
`prodaux` — ordenados por quantidade de campos do schema. Cinco delas nao tinham
uma unica linha de dado, e a tabela certa (`pro`) nem aparecia na lista. O
usuario escolheu uma vazia, a MIA aceitou, e o mapeamento seguiu para uma tabela
que migraria zero produtos.

Contar coluna do CREATE TABLE nao diz nada. O que decide:

1. TEM DADO? Tabela sem linha nao e' candidata, e' ruido.
2. Os valores parecem da entidade? (assinatura do perfil_semantico)
3. Quantos campos do LC dao para preencher a partir dela?
4. Esses campos estao preenchidos, ou sao colunas vazias?

O resultado traz a evidencia de cada item para a MIA MOSTRAR ao usuario — e para
poder discordar dele com fato na mao quando ele escolher a tabela errada.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

# Campos que caracterizam cada entidade no destino. Presenca deles nos DADOS e'
# o que vale; o nome da tabela nao entra na conta.
# Campo com PESO, nao lista plana. Contar campos iguala evidencia forte com
# evidencia fraca: a tabela IBPT (tributacao por NCM) tem `ncm` e descricao e
# venceu a tabela de produto de verdade, que tem CODIGO DE BARRAS — o sinal
# mais conclusivo que existe, porque o digito verificador fecha. Peso alto para
# o que quase so' aparece na entidade; peso baixo para o que aparece em toda
# tabela do banco (nome/descricao esta em qualquer cadastro).
PESOS = {
    "produto": {"codigo_barras": 3.0, "ncm": 1.0, "nome": 1.0},
    "cliente": {
        "cpf_cnpj": 3.0, "telefone": 1.5, "email": 1.5,
        "cep": 1.0, "estado": 0.5, "nome": 1.0,
    },
}
PESOS["fornecedor"] = PESOS["cliente"]
ESPERADOS = {entidade: tuple(pesos) for entidade, pesos in PESOS.items()}
ASSINATURA = {"produto": "produto", "cliente": "pessoa", "fornecedor": "pessoa"}


def _pontuar(entidade: str, perfil: dict[str, Any], linhas: int) -> dict[str, Any]:
    esperados = ESPERADOS.get(entidade, ())
    sugeridos = perfil.get("campos_sugeridos") or {}
    encontrados = {c: v for c, v in sugeridos.items() if c in esperados}

    # Media de preenchimento dos campos que interessam: coluna existente porem
    # vazia nao ajuda a migrar nada.
    preenchimentos = [
        candidatas[0]["preenchimento"] for candidatas in encontrados.values() if candidatas
    ]
    preenchimento_medio = sum(preenchimentos) / len(preenchimentos) if preenchimentos else 0.0

    bate_assinatura = ASSINATURA.get(entidade, "") in (perfil.get("parece_ser") or [])

    pesos = PESOS.get(entidade, {})
    total_possivel = sum(pesos.values()) or 1.0
    cobertura = sum(pesos.get(c, 0.0) for c in encontrados) / total_possivel

    # Cobertura PONDERADA manda, assinatura confirma, preenchimento desempata.
    pontos = cobertura * 3 + (1.0 if bate_assinatura else 0.0) + preenchimento_medio

    return {
        "linhas_com_dado": linhas,
        "campos_do_lc_encontrados": sorted(encontrados),
        "cobertura": round(cobertura, 2),
        "bate_assinatura_de_" + entidade: bate_assinatura,
        "preenchimento_medio": round(preenchimento_medio, 2),
        "pontos": round(pontos, 3),
        "colunas_por_campo": {
            campo: candidatas[0]["coluna"] for campo, candidatas in encontrados.items() if candidatas
        },
    }


# Perfil de tabela por (arquivo, mtime, tabela). Sem isto, avaliar produto,
# cliente e fornecedor perfilava as 74 tabelas TRES vezes: 74 tabelas x ~40
# colunas x 40 valores x 12 detectores, cada um normalizando unicode. Deu mais
# de dois minutos por chamada — tempo que o usuario espera olhando a tela.
_CACHE_PERFIL: dict[tuple[str, float, str], dict[str, Any]] = {}


def _perfil_da_tabela(
    caminho: Path, tabela: str, colunas: list[str], linhas: list[list[str]]
) -> dict[str, Any]:
    from . import perfil_semantico  # noqa: PLC0415

    try:
        chave = (str(caminho), caminho.stat().st_mtime, tabela)
    except OSError:
        chave = None
    if chave is not None and chave in _CACHE_PERFIL:
        return _CACHE_PERFIL[chave]

    perfil = perfil_semantico.perfilar_tabela(colunas, linhas)
    if chave is not None:
        _CACHE_PERFIL[chave] = perfil
    return perfil


def avaliar(
    caminho: Path, entidade: str, teto: int = 5, linhas_por_tabela: int = 120
) -> dict[str, Any]:
    """Ranqueia as tabelas COM DADO pela evidencia de guardarem a entidade."""
    from . import amostra_dados, perfil_semantico  # noqa: PLC0415

    if entidade not in ESPERADOS:
        return {
            "erro": "entidade_desconhecida",
            "detalhe": f"'{entidade}' nao e' produto, cliente nem fornecedor.",
        }

    com_dado = amostra_dados.linhas_de_todas_as_tabelas(caminho, linhas_por_tabela)
    if not com_dado:
        return {
            "erro": "nenhuma_tabela_com_dado",
            "detalhe": (
                "Nenhuma tabela deste arquivo tem linhas. O dump provavelmente traz "
                "so' a estrutura — peca ao usuario um dump COM dados."
            ),
        }

    avaliadas = []
    for tabela, (colunas, linhas) in com_dado.items():
        if not linhas:
            continue
        perfil = _perfil_da_tabela(caminho, tabela, colunas, linhas)
        nota = _pontuar(entidade, perfil, len(linhas))
        if nota["cobertura"] == 0:
            continue  # nenhum campo da entidade aparece: nao e' candidata
        avaliadas.append({"tabela": tabela, **nota})

    avaliadas.sort(key=lambda a: -a["pontos"])

    # Tabela sem NENHUM insert nao aparece em `com_dado` — some do resultado em
    # vez de ser sinalizada. E' justamente o caso de `produtos` no MiCROTEC: a
    # MIA a ofereceu porque estava no CREATE TABLE. Comparar schema x dados e'
    # o que transforma "nao sei dela" em "existe e esta vazia".
    todas = set(amostra_dados.tabelas_do_arquivo(caminho))
    com_linha = {t for t, (_c, l) in com_dado.items() if l}
    vazias = sorted(todas - com_linha)

    return {
        "entidade": entidade,
        "tabelas_com_dado": len(com_dado),
        "candidatas": avaliadas[:teto],
        "existem_no_schema_mas_estao_vazias": vazias[:25],
        "aviso_das_vazias": (
            f"{len(vazias)} tabela(s) existem no schema e nao tem uma linha. "
            "NAO ofereca nenhuma delas: o step geraria e a migracao entregaria "
            "zero registro sem erro nenhum."
            if vazias
            else None
        ),
        "resumo": (
            f"Melhor candidata: {avaliadas[0]['tabela']} — "
            f"{avaliadas[0]['linhas_com_dado']} linhas, campos do LC encontrados: "
            f"{', '.join(avaliadas[0]['campos_do_lc_encontrados'])}."
            if avaliadas
            else f"Nenhuma tabela deste arquivo tem cara de {entidade}. Peca ao "
            "usuario a ficha de um registro real e use procurar_valores_no_banco."
        ),
        "limite_honesto": (
            "Cliente e fornecedor tem a MESMA assinatura de dados (nome, CNPJ, "
            "telefone, email): nenhum valor no banco distingue os dois. Esta e' a "
            "UNICA pergunta que realmente precisa do usuario — as demais voce "
            "responde olhando o dado."
            if entidade in {"cliente", "fornecedor"}
            else None
        ),
        "como_apresentar": (
            "Ofereca SO' as candidatas desta lista, e diga por que cada uma esta ai "
            "(linhas e campos encontrados). Nao ofereca tabela sem dado: migrar dela "
            "entrega zero registro sem erro nenhum. Se o usuario escolher outra, "
            "CONFIRA antes de aceitar — ele nao ve o banco, voce ve."
        ),
    }


def conferir_escolha(caminho: Path, entidade: str, tabela: str) -> dict[str, Any]:
    """O usuario escolheu esta tabela. Ela se sustenta nos dados?

    Existe porque o usuario nao ve o banco: ele escolhe pelo nome que faz
    sentido para ele. Aceitar sem conferir foi o que quase fez a MIA mapear
    produto numa tabela vazia. Aqui ela ganha o fato para discordar com educacao.
    """
    from . import amostra_dados, perfil_semantico  # noqa: PLC0415

    colunas, linhas = amostra_dados._linhas_da_tabela(caminho, tabela, 120)
    if not linhas:
        melhor = avaliar(caminho, entidade, teto=3)
        return {
            "tabela": tabela,
            "confirmada": False,
            "motivo": "sem_dados",
            "detalhe": (
                f"'{tabela}' nao tem nenhuma linha neste arquivo. Gerar o step dela "
                "faria a migracao rodar sem erro e entregar ZERO registro."
            ),
            "sugestao": melhor.get("candidatas", [])[:3],
            "o_que_dizer_ao_usuario": (
                f"Conferi '{tabela}' no arquivo e ela esta vazia — nenhuma linha. "
                f"{melhor.get('resumo', '')} Confirma essa outra?"
            ),
        }

    perfil = perfil_semantico.perfilar_tabela(colunas, linhas)
    nota = _pontuar(entidade, perfil, len(linhas))
    ok = nota["cobertura"] > 0 and nota[f"bate_assinatura_de_{entidade}"]

    resultado = {
        "tabela": tabela,
        "confirmada": ok,
        **nota,
        "colunas_totais": len(colunas),
    }
    if not ok:
        melhor = avaliar(caminho, entidade, teto=3)
        resultado["sugestao"] = melhor.get("candidatas", [])[:3]
        resultado["o_que_dizer_ao_usuario"] = (
            f"'{tabela}' tem {len(linhas)} linhas, mas os valores nao tem cara de "
            f"{entidade}: encontrei {nota['campos_do_lc_encontrados'] or 'nenhum'} "
            f"dos campos que o LC precisa. {melhor.get('resumo', '')}"
        )
    else:
        resultado["o_que_dizer_ao_usuario"] = (
            f"Conferido: '{tabela}' tem {len(linhas)} linhas e os campos "
            f"{', '.join(nota['campos_do_lc_encontrados'])} — bate com {entidade}."
        )
    return resultado
