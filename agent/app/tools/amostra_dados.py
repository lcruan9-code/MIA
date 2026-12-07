"""Descoberta de coluna pelo VALOR, nao pelo nome.

O nome da coluna as vezes nao diz nada (b, fn, un, qtd). O VALOR diz: uma
coluna que contem "COCA COLA 2L" e' o nome do produto, e nenhuma leitura de
schema prova isso melhor. E' assim que um humano descobre — abre a tabela e
olha o que tem dentro.

Duas funcoes, com papeis diferentes de proposito:

- `amostrar` mostra o FORMATO dos valores, mascarado. Serve para a MIA perceber
  "esta coluna tem texto de 30 caracteres, aquela tem numero com duas casas".
  Nao expoe dado de cliente.
- `procurar` recebe valores que o USUARIO forneceu (de um PDF, de um print,
  digitados) e devolve em QUAL COLUNA eles estao. Nao devolve conteudo da
  tabela — devolve o nome da coluna. E' a prova objetiva do mapeamento: se o
  produto do PDF esta na coluna dsc, entao dsc e' o nome do produto.

Trabalha em streaming: o dump do MiCROTEC tem 112 MB e nao cabe em memoria.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Iterator

# O dump traz `INSERT INTO \`t\` (\`a\`,\`b\`) VALUES` e as tuplas nas linhas
# SEGUINTES, ate o `;`. A lista de colunas vem no proprio INSERT — melhor que
# depender da ordem do CREATE TABLE, que pode divergir.
_INSERT = re.compile(
    r"INSERT INTO\s+`?(?P<tabela>\w+)`?\s*(?:\((?P<colunas>[^)]*)\))?\s*VALUES", re.I
)
# `IF NOT EXISTS` e' opcional e estava engolindo o nome da tabela: sem tratar,
# 112 "tabelas" chamadas IF apareciam no lugar dos nomes reais.
_CREATE = re.compile(r"CREATE TABLE\s+(?:IF NOT EXISTS\s+)?`?(\w+)`?", re.I)
_NOME_COLUNA = re.compile(r"`?(\w+)`?")

LIMITE_BYTES_VARRIDOS = 400 * 1024 * 1024
# Acima disso o valor e' comum demais para provar coisa alguma: "5.00" aparece
# em 20 mil itens de venda. Abaixo, e' um valor que identifica um registro.
LIMITE_DISTINTIVO = 50


def _tuplas(corpo: str) -> Iterator[list[str]]:
    """Quebra (a,'b',NULL),(c,'d',1) em listas de campos.

    Parser proprio porque split(",") quebra em virgula dentro de string, e dump
    legado tem endereco com virgula em quase toda linha.
    """
    atual: list[str] = []
    campo: list[str] = []
    dentro_de_aspas = False
    escapado = False
    aberto = False

    for c in corpo:
        if not aberto:
            if c == "(":
                aberto, atual, campo = True, [], []
            continue
        if escapado:
            campo.append(c)
            escapado = False
            continue
        if c == "\\":
            escapado = True
            continue
        if c == "'":
            dentro_de_aspas = not dentro_de_aspas
            continue
        if dentro_de_aspas:
            campo.append(c)
            continue
        if c == ",":
            atual.append("".join(campo).strip())
            campo = []
            continue
        if c == ")":
            atual.append("".join(campo).strip())
            yield atual
            aberto = False
            continue
        campo.append(c)


def _linhas_da_tabela(
    caminho: Path, tabela: str, limite: int
) -> tuple[list[str], list[list[str]]]:
    """Le em streaming ate juntar `limite` linhas. Devolve (colunas, linhas).

    As colunas saem do proprio INSERT quando ele as declara; se nao declarar,
    volta lista vazia e quem chamou usa a ordem do CREATE TABLE.
    """
    alvo = tabela.lower()
    colunas: list[str] = []
    colhidas: list[list[str]] = []
    lidos = 0
    dentro = False

    with caminho.open("r", encoding="utf-8", errors="ignore") as arquivo:
        for linha in arquivo:
            lidos += len(linha)
            if lidos > LIMITE_BYTES_VARRIDOS:
                break

            if not dentro:
                achado = _INSERT.match(linha.lstrip())
                if achado is None or achado.group("tabela").lower() != alvo:
                    continue
                declaradas = achado.group("colunas")
                if declaradas:
                    colunas = [c for c in _NOME_COLUNA.findall(declaradas) if c]
                dentro = True
                resto = linha.lstrip()[achado.end():]
            else:
                resto = linha

            for tupla in _tuplas(resto):
                colhidas.append(tupla)
                if len(colhidas) >= limite:
                    return colunas, colhidas

            # O statement termina no `;`; depois dele voltamos a procurar INSERT.
            if resto.rstrip().endswith(";"):
                dentro = False

    return colunas, colhidas


def _mascarar(valor: str) -> str:
    """Formato sim, conteudo nao. A MIA trabalha com metadado."""
    v = valor.strip()
    if v in {"", "NULL"}:
        return "(vazio)"
    if re.fullmatch(r"-?\d+", v):
        return f"inteiro de {len(v)} digitos"
    if re.fullmatch(r"-?\d+[.,]\d+", v):
        return "decimal"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v):
        return "data"
    return f"texto de {len(v)} chars, comeca com {v[:3]!r}"


def amostrar(caminho: Path, tabela: str, colunas: list[str], linhas: int = 5) -> dict[str, Any]:
    """Formato dos valores por coluna, mascarado."""
    declaradas, dados = _linhas_da_tabela(caminho, tabela, max(linhas, 3))
    colunas = declaradas or colunas
    if not dados:
        return {
            "tabela": tabela,
            "linhas_encontradas": 0,
            "detalhe": (
                "Nenhuma linha de dados para esta tabela no arquivo. Pode ser tabela "
                "vazia na origem, ou o dump so' tem estrutura."
            ),
        }
    perfil = {
        coluna: [_mascarar(l[i]) for l in dados[:linhas] if i < len(l)]
        for i, coluna in enumerate(colunas)
    }
    return {
        "tabela": tabela,
        "linhas_encontradas": len(dados),
        "formato_por_coluna": perfil,
        "como_usar": (
            "Isto mostra o FORMATO, nao o conteudo. Para PROVAR qual coluna e' qual, "
            "peca ao usuario um registro real (PDF, print ou digitado) e use "
            "procurar_valores_na_tabela — ela diz em que coluna aquele valor esta."
        ),
    }


def _normalizar(valor: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", str(valor))
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "", sem_acento.lower())


def procurar(
    caminho: Path,
    tabela: str,
    colunas: list[str],
    valores: dict[str, str],
    linhas: int = 300,
) -> dict[str, Any]:
    """Em QUAL coluna cada valor informado aparece.

    `valores` e' {rotulo_do_usuario: valor}, ex: {"nome": "COCA COLA 2L",
    "preco": "12,50"}. Devolve so' nome de coluna — nunca conteudo da tabela.
    """
    declaradas, dados = _linhas_da_tabela(caminho, tabela, linhas)
    colunas = declaradas or colunas
    if not dados:
        return {"tabela": tabela, "achados": {}, "detalhe": "Sem linhas de dados nesta tabela."}

    achados: dict[str, Any] = {}
    for rotulo, procurado in valores.items():
        alvo = _normalizar(procurado)
        if not alvo:
            continue
        candidatas: list[dict[str, Any]] = []
        for indice, coluna in enumerate(colunas):
            exatos = parciais = 0
            for linha in dados:
                if indice >= len(linha):
                    continue
                celula = _normalizar(linha[indice])
                if not celula:
                    continue
                if celula == alvo:
                    exatos += 1
                elif alvo in celula or celula in alvo:
                    parciais += 1
            if exatos or parciais:
                candidatas.append(
                    {"coluna": coluna, "batidas_exatas": exatos, "batidas_parciais": parciais}
                )
        candidatas.sort(key=lambda c: (-c["batidas_exatas"], -c["batidas_parciais"]))
        achados[rotulo] = candidatas[:3]

    exatos = [r for r, c in achados.items() if c and c[0]["batidas_exatas"]]
    return {
        "tabela": tabela,
        "linhas_conferidas": len(dados),
        "achados": achados,
        "resumo": (
            f"Casei {len(exatos)} de {len(valores)} valor(es) com coluna exata: "
            + ", ".join(f"{r} -> {achados[r][0]['coluna']}" for r in exatos)
            if exatos
            else "Nenhum valor bateu exato. Confira se o registro que o usuario passou "
            "esta MESMO nesta tabela, ou tente outra candidata."
        ),
        "proximo_passo": (
            "Batida exata e' prova. Chame ensinar_mapeamento para cada par confirmado, "
            "citando o que o usuario informou."
        ),
    }


def tabelas_do_arquivo(caminho: Path) -> list[str]:
    """Todos os CREATE TABLE, em streaming — sem teto de bytes.

    O leitor antigo cortava em 4 MB: no dump de 112 MB do MiCROTEC isso mostrou
    54 tabelas de 136, e a MIA acreditava estar vendo o banco inteiro.
    """
    nomes: list[str] = []
    with caminho.open("r", encoding="utf-8", errors="ignore") as arquivo:
        for linha in arquivo:
            achado = _CREATE.match(linha.lstrip())
            if achado:
                nomes.append(achado.group(1))
    return nomes


def varrer(
    caminho: Path, valores: dict[str, str], teto_por_valor: int = 6
) -> dict[str, Any]:
    """Procura os valores em TODAS as tabelas do arquivo, numa passada so'.

    Esta e' a ferramenta que faltava. `procurar` olha UMA tabela, e para usa-la
    e' preciso saber o nome da tabela — coisa que o usuario nao sabe. Ele sabe
    que quer os produtos, e tem a ficha de um produto na mao. Perguntar a ele
    "qual tabela?" ou "cola os CREATE TABLE no chat" empurra para o usuario um
    trabalho que e' da ferramenta, e foi o que travou o MiCROTEC em 2026-08-27.

    Custo: uma leitura sequencial do arquivo. Antes de pagar o parse de tupla,
    faz um teste barato de substring na linha crua — dump de 112 MB tem milhoes
    de linhas e quase nenhuma contem o valor procurado.
    """
    alvos = {rotulo: _normalizar(v) for rotulo, v in valores.items() if _normalizar(v)}
    if not alvos:
        return {"erro": "sem_valores", "detalhe": "Informe ao menos um valor real."}

    # Para o teste barato: pedaco distintivo do valor, sem normalizar a linha
    # inteira (normalizar 112 MB seria o gargalo).
    cruas = {r: str(v).strip().lower() for r, v in valores.items() if str(v).strip()}

    achados: dict[str, dict[str, dict[str, int]]] = {r: {} for r in alvos}
    tabela_atual = ""
    colunas_atuais: list[str] = []
    dentro = False
    lidos = 0

    with caminho.open("r", encoding="utf-8", errors="ignore") as arquivo:
        for linha in arquivo:
            lidos += len(linha)
            if lidos > LIMITE_BYTES_VARRIDOS:
                break

            if not dentro:
                achado = _INSERT.match(linha.lstrip())
                if achado is None:
                    continue
                tabela_atual = achado.group("tabela")
                declaradas = achado.group("colunas")
                colunas_atuais = (
                    [c for c in _NOME_COLUNA.findall(declaradas) if c] if declaradas else []
                )
                dentro = True
                resto = linha.lstrip()[achado.end():]
            else:
                resto = linha

            if resto.rstrip().endswith(";"):
                dentro_depois = False
            else:
                dentro_depois = True

            baixo = resto.lower()
            interessantes = [r for r, crua in cruas.items() if crua and crua in baixo]
            if interessantes:
                for tupla in _tuplas(resto):
                    for rotulo in interessantes:
                        alvo = alvos[rotulo]
                        for indice, celula in enumerate(tupla):
                            if _normalizar(celula) != alvo:
                                continue
                            coluna = (
                                colunas_atuais[indice]
                                if indice < len(colunas_atuais)
                                else f"coluna_{indice}"
                            )
                            por_tabela = achados[rotulo].setdefault(tabela_atual, {})
                            por_tabela[coluna] = por_tabela.get(coluna, 0) + 1

            dentro = dentro_depois

    # A consolidacao vive em `consolidar_achados` porque a varredura por
    # CONEXAO (Firebird) chega aos mesmos achados por outro caminho e precisa
    # do mesmo criterio de decisao. Duplicar a regra seria garantir que as duas
    # vias divergem com o tempo.
    resumo: dict[str, list[dict[str, Any]]] = {}
    for rotulo, tabelas in achados.items():
        pares = [
            {"tabela": t, "coluna": c, "ocorrencias": n}
            for t, cols in tabelas.items()
            for c, n in cols.items()
        ]
        pares.sort(key=lambda p: -p["ocorrencias"])
        resumo[rotulo] = pares[:teto_por_valor]

    return consolidar_achados(resumo, valores)


def consolidar_achados(
    resumo: dict[str, list[dict[str, Any]]],
    valores: dict[str, str],
    amostrado: bool = False,
) -> dict[str, Any]:
    """Decide QUAL tabela e' a certa a partir dos achados, e explica por que.

    Peso CONTINUO, nao corte binario. Um corte em "<= 50 ocorrencias" ainda
    tratava o codigo 6114 (19 ocorrencias) como tao probatorio quanto uma
    descricao unica, e a tabela de itens de venda vencia a de cadastro por ter
    mais acertos fracos. 1/ocorrencias resolve: valor unico vale 1,0, valor que
    aparece 20 mil vezes vale quase zero.
    """
    total_por_rotulo = {
        rotulo: sum(p["ocorrencias"] for p in pares) for rotulo, pares in resumo.items()
    }
    votos: dict[str, set[str]] = {}
    peso: dict[str, float] = {}
    for rotulo, pares in resumo.items():
        total = total_por_rotulo.get(rotulo, 0)
        if not total:
            continue
        for p in pares:
            votos.setdefault(p["tabela"], set()).add(rotulo)
            peso[p["tabela"]] = peso.get(p["tabela"], 0.0) + 1.0 / total

    distintivos = {r for r, total in total_por_rotulo.items() if 0 < total <= LIMITE_DISTINTIVO}
    ranking = sorted(votos.items(), key=lambda kv: -peso.get(kv[0], 0.0))
    achou = sum(1 for pares in resumo.values() if pares)

    resultado: dict[str, Any] = {
        "onde_cada_valor_esta": resumo,
        "tabela_mais_provavel": (
            {
                "tabela": ranking[0][0],
                "valores_encontrados": sorted(ranking[0][1]),
                "valores_distintivos": sorted(ranking[0][1] & distintivos),
                "peso": round(peso.get(ranking[0][0], 0.0), 3),
                "de_um_total_de": len(valores),
                "por_que": (
                    "Escolhida pelos valores DISTINTIVOS (os que aparecem em poucas "
                    "linhas do banco). Valor repetido — preco, codigo curto — bate em "
                    "tabela de movimento e nao prova onde esta o cadastro."
                ),
            }
            if ranking
            else None
        ),
        "resumo": (
            f"Achei {achou} de {len(valores)} valor(es). Tabela mais provavel: "
            f"{ranking[0][0]} (pelos valores raros: "
            f"{', '.join(sorted(ranking[0][1] & distintivos)) or 'nenhum'})."
            if ranking
            else "Nenhum dos valores existe neste arquivo. Confira se o registro do "
            "documento e' MESMO deste banco, ou se o dump so' tem estrutura."
        ),
        "proximo_passo": (
            "A tabela com os valores RAROS do registro E' a tabela da entidade. "
            "Rode perfilar_colunas nela para mapear o resto sem perguntar. "
            "Confirme com o usuario em UMA pergunta e grave."
        ),
    }
    if amostrado:
        # Honestidade sobre o alcance: por conexao nao varremos a tabela toda.
        resultado["limite_da_busca"] = (
            "Origem lida por conexao: procurei nas primeiras linhas de cada tabela, "
            "nao na tabela inteira. Nao achar aqui NAO prova que o valor nao existe."
        )
    return resultado


# Memo por (arquivo, mtime, limite). Avaliar produto, cliente e fornecedor
# relia o dump inteiro tres vezes; num arquivo de 112 MB isso e' o grosso do
# tempo. O mtime na chave garante que arquivo trocado invalida o cache.
_CACHE_LEITURA: dict[tuple[str, float, int], dict[str, tuple[list[str], list[list[str]]]]] = {}


def linhas_de_todas_as_tabelas(
    caminho: Path, limite_por_tabela: int = 120
) -> dict[str, tuple[list[str], list[list[str]]]]:
    """Amostra de TODAS as tabelas numa unica leitura do arquivo.

    Necessario por custo: avaliar candidatas exige olhar o dado de cada tabela,
    e `_linhas_da_tabela` reabre o arquivo do zero a cada chamada. Em 112
    tabelas isso seria 112 leituras de 112 MB. Aqui e' uma so'.

    Tabela sem INSERT simplesmente nao aparece no resultado — e essa ausencia e'
    informacao: e' o que separa "tabela que existe no schema" de "tabela que
    tem dado". A MIA ofereceu seis candidatas de produto em 2026-08-27 e cinco
    estavam vazias; a resposta certa nem estava na lista.
    """
    try:
        chave = (str(caminho), caminho.stat().st_mtime, limite_por_tabela)
    except OSError:
        chave = None
    if chave is not None and chave in _CACHE_LEITURA:
        return _CACHE_LEITURA[chave]

    coletado: dict[str, tuple[list[str], list[list[str]]]] = {}
    tabela_atual = ""
    dentro = False
    lidos = 0

    with caminho.open("r", encoding="utf-8", errors="ignore") as arquivo:
        for linha in arquivo:
            lidos += len(linha)
            if lidos > LIMITE_BYTES_VARRIDOS:
                break

            if not dentro:
                achado = _INSERT.match(linha.lstrip())
                if achado is None:
                    continue
                tabela_atual = achado.group("tabela")
                declaradas = achado.group("colunas")
                if tabela_atual not in coletado:
                    colunas = (
                        [c for c in _NOME_COLUNA.findall(declaradas) if c]
                        if declaradas
                        else []
                    )
                    coletado[tabela_atual] = (colunas, [])
                dentro = True
                resto = linha.lstrip()[achado.end():]
            else:
                resto = linha

            _colunas, acumuladas = coletado[tabela_atual]
            if len(acumuladas) < limite_por_tabela:
                for tupla in _tuplas(resto):
                    acumuladas.append(tupla)
                    if len(acumuladas) >= limite_por_tabela:
                        break

            if resto.rstrip().endswith(";"):
                dentro = False

    if chave is not None:
        _CACHE_LEITURA[chave] = coletado
    return coletado
