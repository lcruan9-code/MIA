"""Descobre o QUE uma coluna guarda olhando os valores dela.

O mapeamento por NOME chega ao fim rapido em sistema legado: `dscr`, `vnd`,
`fra`, `gp`, `ean` nao dizem nada ao dicionario. Mas os VALORES dizem, e a
leitura deles e' mecanica — e' o que uma pessoa faz ao abrir a tabela:

    coluna com 7891000100103  -> codigo de barras (e o digito verificador fecha)
    coluna com 12,50 / 8,49   -> dinheiro
    coluna com 11.222.333/0001-81 -> CNPJ
    coluna com S / N          -> flag
    coluna com texto longo e quase todo distinto -> descricao

Cada deteccao devolve EVIDENCIA (quantos valores casaram, de quantos) em vez de
um rotulo seco. Confianca aqui e' proporcao medida, nao chute — e por isso pode
ser conferida por quem le.

O que este modulo NAO faz: decidir. Ele propoe candidatos com evidencia; quem
aceita e' o mapeador, e campo critico continua passando pelo usuario.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}

_SO_DIGITOS = re.compile(r"\D+")
_DECIMAL = re.compile(r"^-?\d{1,12}[.,]\d{1,4}$")
_INTEIRO = re.compile(r"^-?\d{1,18}$")
# Firebird devolve timestamp com milissegundos: 2021-08-02 10:59:32.308.
# Sem os `(\.\d+)?` a data caia no ramo de texto e a coluna DATACAD foi
# classificada como "nome do produto" — errado de um jeito que passaria batido.
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?(\.\d+)?)?$")
_DATA_BR = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)

# Proporcao minima de valores nao-vazios que precisam casar para o tipo valer.
LIMIAR = 0.7
# Abaixo disso a amostra e' pequena demais para concluir qualquer coisa.
MINIMO_DE_VALORES = 3


def _digitos(valor: str) -> str:
    return _SO_DIGITOS.sub("", valor)


def gtin_valido(valor: str) -> bool:
    """Digito verificador de GTIN-8/12/13/14 (modulo 10, pesos 3 e 1).

    E' a deteccao mais forte que existe aqui: um numero de 13 digitos qualquer
    tem 1 chance em 10 de fechar o DV por acaso. Varios fechando seguidos nao
    e' coincidencia — e' codigo de barras.
    """
    digitos = _digitos(valor)
    if len(digitos) not in (8, 12, 13, 14):
        return False
    corpo, verificador = digitos[:-1], int(digitos[-1])
    soma = 0
    for posicao, caractere in enumerate(reversed(corpo)):
        soma += int(caractere) * (3 if posicao % 2 == 0 else 1)
    return (10 - soma % 10) % 10 == verificador


def cpf_valido(valor: str) -> bool:
    d = _digitos(valor)
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(d[i]) * (tamanho + 1 - i) for i in range(tamanho))
        dv = (soma * 10 % 11) % 10
        if dv != int(d[tamanho]):
            return False
    return True


def cnpj_valido(valor: str) -> bool:
    d = _digitos(valor)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(d[i]) * pesos[i] for i in range(tamanho))
        resto = soma % 11
        dv = 0 if resto < 2 else 11 - resto
        if dv != int(d[tamanho]):
            return False
    return True


def _e_dinheiro(valor: str) -> bool:
    if not _DECIMAL.match(valor):
        return False
    casas = len(re.split(r"[.,]", valor)[-1])
    return casas == 2


def _e_telefone(valor: str) -> bool:
    d = _digitos(valor)
    # 8 a 11 digitos cobre fixo sem DDD ate celular com DDD. Precisa ter algum
    # separador OU comecar com DDD plausivel, senao qualquer id numerico entra.
    return 8 <= len(d) <= 11 and (not valor.isdigit() or d[:2] in {str(x) for x in range(11, 100)})


def _e_cep(valor: str) -> bool:
    """CEP e' 00000-000 ou 8 digitos puros.

    A primeira versao era `len(digitos)==8 and not isdigit() or regex` — o
    `and`/`or` sem parenteses fez `2020-05-13` (8 digitos, tem hifen) passar
    como CEP, e a data de cadastro do produto foi rotulada errado. Agora o
    formato e' explicito, e o detector de data roda ANTES.
    """
    return bool(re.match(r"^\d{5}-?\d{3}$", valor.strip()))


# Prefixos que abrem logradouro no cadastro brasileiro. Uma coluna em que a
# maioria dos valores comeca assim E' o endereco — nao ha' outro campo com esse
# formato.
_INICIO_LOGRADOURO = (
    "rua ", "r ", "r. ", "av ", "av. ", "avenida ", "trav", "travessa ",
    "rod ", "rodovia ", "praca ", "pca ", "alameda ", "al. ", "estrada ",
    "est ", "quadra ", "q ", "conjunto ", "vila ", "passagem ", "psg ",
    "largo ", "beco ", "servidao ",
)


def _sem_acento_maiusculo(valor: str) -> str:
    import unicodedata  # noqa: PLC0415

    return "".join(
        c for c in unicodedata.normalize("NFD", valor) if unicodedata.category(c) != "Mn"
    ).upper().strip()


def _e_logradouro(valor: str) -> bool:
    baixo = _sem_acento_maiusculo(valor).lower()
    return any(baixo.startswith(p) for p in _INICIO_LOGRADOURO)


def _cidades_do_destino() -> frozenset[str]:
    """Nomes de cidade do proprio banco de destino.

    Isto e' prova, nao heuristica: se 90% dos valores de uma coluna sao nomes
    de municipio que existem no destino, a coluna E' cidade. Mesmo tipo de
    evidencia do digito verificador do GTIN — verificavel, nao palpite.
    """
    try:
        from . import localidades  # noqa: PLC0415

        _estados, cidades = localidades._carregar()
        return frozenset(_sem_acento_maiusculo(c["nome"]) for c in cidades)
    except Exception:  # noqa: BLE001 — sem a lista, o detector so' nao dispara
        return frozenset()


_CIDADES: frozenset[str] | None = None


def _cidades() -> frozenset[str]:
    global _CIDADES
    if _CIDADES is None:
        _CIDADES = _cidades_do_destino()
    return _CIDADES


def _e_cidade(valor: str) -> bool:
    return _sem_acento_maiusculo(valor) in _cidades()


def _e_inscricao_estadual(valor: str) -> bool:
    limpo = _sem_acento_maiusculo(valor)
    if limpo in {"ISENTO", "ISENTA", "NAO CONTRIBUINTE"}:
        return True
    digitos = _digitos(valor)
    return 8 <= len(digitos) <= 14 and digitos == valor.strip()


def _e_flag(valores: list[str]) -> bool:
    unicos = {v.strip().upper() for v in valores if v.strip()}
    return 0 < len(unicos) <= 3 and unicos <= {"S", "N", "0", "1", "T", "F", "SIM", "NAO"}


# (nome do tipo, teste por valor, campo do LC que ele sugere)
# (tipo, teste, campo do LC, guarda barata que evita o teste caro)
DETECTORES: list[tuple[str, Any, str | None, Any]] = [
    ("codigo_de_barras", gtin_valido, "codigo_barras",
     lambda f: len(f.digitos) in (8, 12, 13, 14)),
    ("cnpj", cnpj_valido, "cpf_cnpj", lambda f: len(f.digitos) == 14),
    ("cpf", cpf_valido, "cpf_cnpj", lambda f: len(f.digitos) == 11),
    ("email", lambda v: bool(_EMAIL.match(v)), "email", lambda f: f.tem_arroba),
    ("uf", lambda v: v.strip().upper() in UFS, "estado", lambda f: f.tamanho == 2),
    # Data ANTES de cep: as duas tem 8 digitos e a ordem decide o empate.
    ("data", lambda v: bool(_DATA.match(v) or _DATA_BR.match(v)), None,
     lambda f: 8 <= f.tamanho <= 25 and not f.so_digitos),
    # NCM (produto) e CEP (endereco) sao os dois 8 digitos. Isolados sao
    # indistinguiveis, e chutar um deles erra metade das vezes. Marcamos como
    # ambiguo e `perfilar_tabela` desempata pelo CONTEXTO da tabela.
    ("oito_digitos", lambda v: True, None,
     lambda f: len(f.digitos) == 8 and f.so_digitos),
    ("cep", _e_cep, "cep", lambda f: len(f.digitos) == 8),
    ("dinheiro", _e_dinheiro, None, lambda f: not f.so_digitos and f.tamanho <= 18),
    ("telefone", _e_telefone, "telefone", lambda f: 8 <= len(f.digitos) <= 11),
    # Vem DEPOIS dos numericos: sao testes de texto e nao competem com eles.
    # Texto: so' vale a pena testar o que tem letra e tamanho de nome.
    ("cidade", lambda v: _sem_acento_maiusculo(v) in _cidades(), "cidade",
     lambda f: 3 <= f.tamanho <= 45 and not f.so_digitos),
    ("logradouro", _e_logradouro, "logradouro",
     lambda f: f.tamanho >= 5 and not f.so_digitos),
    ("inscricao_estadual", _e_inscricao_estadual, "ie",
     lambda f: 8 <= len(f.digitos) <= 14 or f.maiusculo.startswith("ISENT")),
]


class _Valor:
    """Feicoes de um valor, calculadas UMA vez e reusadas por todo detector.

    Antes, cada um dos 12 detectores refazia o proprio trabalho no mesmo valor:
    tres deles normalizavam unicode, quatro extraiam so' os digitos. Em 74
    tabelas x ~40 colunas x 40 valores isso deu 120 segundos na primeira
    avaliacao — o usuario esperando na tela. As feicoes sao as mesmas; o que
    muda e' calcular uma vez em vez de doze.
    """

    __slots__ = ("bruto", "digitos", "maiusculo", "so_digitos", "tem_arroba", "tamanho")

    def __init__(self, bruto: str) -> None:
        self.bruto = bruto.strip()
        self.digitos = _SO_DIGITOS.sub("", self.bruto)
        self.maiusculo = _sem_acento_maiusculo(self.bruto)
        self.so_digitos = self.bruto.isdigit()
        self.tem_arroba = "@" in self.bruto
        self.tamanho = len(self.bruto)


def perfilar_coluna(nome: str, valores: list[str]) -> dict[str, Any]:
    """Diz o que a coluna parece guardar, com a evidencia que sustenta."""
    uteis = [v for v in valores if v.strip() and v.strip().upper() != "NULL"]
    total = len(uteis)
    base = {
        "coluna": nome,
        "valores_analisados": total,
        "vazios": len(valores) - total,
    }
    if total < MINIMO_DE_VALORES:
        return {**base, "tipo": "indefinido",
                "motivo": "poucos valores nao-vazios para concluir"}

    if _e_flag(uteis):
        return {**base, "tipo": "flag", "confianca": 1.0,
                "evidencia": f"so' assume {len(set(v.upper() for v in uteis))} valores distintos"}

    # Amostra para os testes: 40 valores dizem tanto quanto 150 sobre o TIPO de
    # uma coluna, e cada valor passa por ate' 12 detectores com normalizacao
    # unicode. Com 74 tabelas x 50 colunas isso era a diferenca entre 0,5s e
    # varios minutos — tempo que o usuario espera olhando a tela.
    amostra = uteis[:40]
    # Feicoes calculadas uma vez; o `guarda` descarta o detector sem nem tocar
    # no valor quando ele nao tem a menor chance (email sem arroba, GTIN em
    # texto). E' onde os 120 segundos moravam.
    feicoes = [_Valor(v) for v in amostra]
    for tipo, teste, campo, guarda in DETECTORES:
        casaram = sum(1 for f in feicoes if guarda(f) and teste(f.bruto))
        proporcao = casaram / len(amostra)
        if proporcao >= LIMIAR:
            resultado = {
                **base,
                "tipo": tipo,
                "confianca": round(proporcao, 2),
                "evidencia": f"{casaram} de {len(amostra)} valores passam no teste de {tipo}",
            }
            if campo:
                resultado["campo_do_lc_sugerido"] = campo
            return resultado

    distintos = len({v.lower() for v in uteis})
    if all(_INTEIRO.match(v) for v in uteis):
        # Id sequencial quase sempre e' chave; nao vira campo de negocio.
        parece_id = distintos == total and nome.lower() in {"id", "codigo", "cod", "cd"}
        return {**base, "tipo": "identificador" if parece_id else "numero_inteiro",
                "confianca": 0.6,
                "evidencia": f"{distintos} valores distintos em {total}"}

    tamanho_medio = sum(len(v) for v in uteis) / total
    # 0.7 de valores distintos era sensivel demais ao tamanho da amostra: a
    # mesma coluna `dscr` dava "descritivo" com 60 linhas e "texto curto" com
    # 120, porque catalogo real repete nome de produto. O que caracteriza
    # descricao e' o COMPRIMENTO com variedade razoavel, nao unicidade.
    if tamanho_medio >= 12 and distintos / total >= 0.4:
        return {
            **base,
            "tipo": "texto_descritivo",
            "confianca": round(distintos / total, 2),
            "campo_do_lc_sugerido": "nome",
            "evidencia": (
                f"texto com {tamanho_medio:.0f} chars em media e {distintos} valores "
                f"distintos em {total} — cara de descricao, nao de codigo"
            ),
        }

    return {
        **base,
        "tipo": "texto_curto",
        "confianca": round(distintos / total, 2),
        "evidencia": f"{tamanho_medio:.0f} chars em media, {distintos} distintos",
    }


def _agrupar_candidatas(perfis: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    saida: dict[str, list[dict[str, Any]]] = {}
    for perfil in perfis:
        campo = perfil.get("campo_do_lc_sugerido")
        if not campo:
            continue
        saida.setdefault(campo, []).append(
            {
                "coluna": perfil["coluna"],
                "confianca": perfil.get("confianca"),
                "preenchimento": round(
                    perfil["valores_analisados"]
                    / max(1, perfil["valores_analisados"] + perfil["vazios"]),
                    2,
                ),
                "evidencia": perfil.get("evidencia"),
            }
        )
    for candidatas in saida.values():
        # Confianca desempata primeiro; depois quem tem MENOS vazio, porque
        # coluna de contato secundario costuma vir quase toda em branco.
        candidatas.sort(key=lambda c: (-(c["confianca"] or 0), -c["preenchimento"]))
    return saida


def perfilar_tabela(colunas: list[str], linhas: list[list[str]]) -> dict[str, Any]:
    """Perfil de cada coluna + um palpite de que ENTIDADE a tabela guarda."""
    perfis = []
    for indice, nome in enumerate(colunas):
        valores = [l[indice] for l in linhas if indice < len(l)]
        perfis.append(perfilar_coluna(nome, valores))

    tipos = Counter(p["tipo"] for p in perfis)

    # Desempate do 8-digitos: numa tabela com codigo de barras e descricao, 8
    # digitos e' NCM; numa tabela com CPF/CNPJ e telefone, e' CEP. O contexto
    # decide o que o valor sozinho nao decide.
    # Codigo de barras e' o sinal mais forte, mas nem todo catalogo o guarda na
    # MESMA tabela — varios ERPs tem uma tabela de barras a parte. Descricao +
    # preco na mesma tabela ja' caracteriza catalogo, e exigir barras rejeitava
    # a tabela PRODUTOS de um Firebird real com 5 colunas de dinheiro.
    # DINHEIRO NAO CARACTERIZA PRODUTO. Toda tabela de ERP tem coluna de valor:
    # cliente tem limite de credito e saldo, pedido tem total, caixa tem
    # movimento. Aceitar dinheiro como marca de produto fez a tabela `cli` do
    # MiCROTEC ser classificada como produto por ter 6 colunas de valor
    # (2026-08-27), o que confundiu a MIA na frente do usuario.
    #
    # O que caracteriza cada uma e' o marcador EXCLUSIVO:
    #   produto -> codigo de barras (DV fecha) ou NCM
    #   pessoa  -> CPF/CNPJ (DV fecha), ou o conjunto endereco+contato
    marcador_de_produto = tipos["codigo_de_barras"] > 0 or tipos["ncm"] > 0
    marcador_de_pessoa = (tipos["cnpj"] + tipos["cpf"]) > 0 or (
        tipos["cidade"] + tipos["logradouro"] + tipos["cep"] > 0
        and tipos["telefone"] + tipos["email"] > 0
    )
    parece_produto = marcador_de_produto and tipos["texto_descritivo"] >= 1
    parece_pessoa = marcador_de_pessoa and tipos["texto_descritivo"] >= 1
    # CONTEXTO, nao a assinatura final. A assinatura de produto exige NCM, e o
    # NCM so' existe depois deste desempate — consultar `parece_produto` aqui
    # era circular e nenhum 8-digitos virava NCM nunca.
    contexto_de_produto = tipos["codigo_de_barras"] > 0 or (
        tipos["texto_descritivo"] >= 1 and tipos["dinheiro"] >= 1
    )
    contexto_de_pessoa = (tipos["cnpj"] + tipos["cpf"]) > 0 or (
        tipos["telefone"] + tipos["email"] + tipos["cidade"] + tipos["logradouro"]
    ) >= 2

    for perfil in perfis:
        if perfil["tipo"] != "oito_digitos":
            continue
        if contexto_de_produto and not contexto_de_pessoa:
            perfil["tipo"] = "ncm"
            perfil["campo_do_lc_sugerido"] = "ncm"
            perfil["evidencia"] = (
                f"{perfil['evidencia']}; a tabela tem codigo de barras e descricao, "
                "entao 8 digitos aqui e' NCM e nao CEP"
            )
        elif contexto_de_pessoa and not contexto_de_produto:
            perfil["tipo"] = "cep"
            perfil["campo_do_lc_sugerido"] = "cep"
            perfil["evidencia"] = (
                f"{perfil['evidencia']}; a tabela tem CPF/CNPJ e contato, entao 8 "
                "digitos aqui e' CEP e nao NCM"
            )
        else:
            perfil["precisa_confirmacao"] = (
                "8 digitos pode ser NCM (produto) ou CEP (endereco) e a tabela nao "
                "desempata. Pergunte ao usuario antes de usar."
            )
    # Recalcula DEPOIS do desempate: `parece_produto` foi computado com o
    # contador antigo, quando o NCM ainda era "oito_digitos". Sem refazer, a
    # tabela ganhava o campo `ncm` e continuava marcada como indefinida.
    tipos = Counter(p["tipo"] for p in perfis)
    marcador_de_produto = tipos["codigo_de_barras"] > 0 or tipos["ncm"] > 0
    marcador_de_pessoa = (tipos["cnpj"] + tipos["cpf"]) > 0 or (
        tipos["cidade"] + tipos["logradouro"] + tipos["cep"] > 0
        and tipos["telefone"] + tipos["email"] > 0
    )
    parece_produto = marcador_de_produto and tipos["texto_descritivo"] >= 1
    parece_pessoa = marcador_de_pessoa and tipos["texto_descritivo"] >= 1

    # Assinatura de entidade: nao e' o nome da tabela, e' o que ela contem.
    # Preco NAO entra: em ERP legado o catalogo fica numa tabela e os precos
    # noutra (no MiCROTEC, `pro` nao tem uma coluna de dinheiro sequer), e
    # cliente tem limite de credito — dinheiro nao distingue nada.
    pistas = {
        "produto": parece_produto,
        "pessoa": parece_pessoa,
    }
    return {
        "colunas": perfis,
        "tipos_encontrados": dict(tipos),
        "parece_ser": [k for k, v in pistas.items() if v] or ["indefinido"],
        # LISTA de candidatas por campo, nao uma so'. Um cadastro tem `fone`,
        # `fone2`, `cell`, `cell2` — todas telefone. Um dict simples guardava a
        # ULTIMA que apareceu, e `cell2` virava "o telefone do cliente" so' por
        # estar mais embaixo na tabela. Ordenadas por confianca; quem escolhe e'
        # o mapeador (ou o usuario), com a evidencia na mao.
        "campos_sugeridos": _agrupar_candidatas(perfis),
        "como_ler": (
            "Cada coluna traz a EVIDENCIA que sustenta o tipo (quantos valores "
            "passaram no teste). Codigo de barras e' a deteccao mais forte porque o "
            "digito verificador fecha. 'parece_ser' e' assinatura de conteudo, nao o "
            "nome da tabela — confirme com o usuario antes de gerar step."
        ),
    }
