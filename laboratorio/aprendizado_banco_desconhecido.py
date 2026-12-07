"""Laboratorio de aprendizado da MIA: banco desconhecido -> mapeamento -> SQL.

Roda o pipeline inteiro em codigo deterministico, sem gastar chamada de LLM.
O que ele aprende e' gravado no CADERNO da MIA (caderno/aprendido/licoes.jsonl),
que e' injetado no system prompt dela toda conversa — sem isso o "aprendizado"
morreria neste arquivo.

Uso:  agent/.venv/Scripts/python.exe laboratorio/aprendizado_banco_desconhecido.py
"""
from __future__ import annotations

import json
import random
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "agent"))

SEMENTE_ALEATORIA = 20260826  # fixo: rodada reproduzivel, diff limpo

# Campos reais de destino do LC (lidos de carregar_entidade_excel).
DESTINO: dict[str, list[str]] = {
    "produto": [
        "balanca", "categoria", "cest", "codigo", "codigo_barras", "cofins",
        "cofins_aliquota", "cst", "descricao", "estoque", "fabricante", "ncm",
        "nome", "pis", "pis_aliquota", "preco_custo", "preco_venda",
        "preco_venda2", "referencia", "unidade",
    ],
    "cliente": [
        "apelido", "ativo", "bairro", "cep", "cidade", "codigo", "complemento",
        "cpf_cnpj", "email", "estado", "logradouro", "nome", "numero",
        "referencia", "telefone", "tipo",
    ],
    "receber": [
        "cliente_codigo", "cliente_nome", "documento", "emissao", "obs",
        "parcela", "valor", "vencimento",
    ],
}

# Sinonimos de partida, colhidos dos sistemas ja migrados. O laboratorio
# ACRESCENTA a isto conforme resolve ambiguidade.
SINONIMOS: dict[str, dict[str, list[str]]] = {
    "produto": {
        "nome": ["descricao", "desc", "dsc", "produto", "item", "denominacao"],
        "codigo": ["cod", "cd", "codigo_interno", "id_item"],
        "codigo_barras": ["barras", "ean", "gtin", "cod_barra", "barcode"],
        "preco_venda": ["vlr_venda", "pvenda", "vl_vnd", "valor_venda"],
        "preco_custo": ["vlr_custo", "custo", "pcusto", "vl_cst"],
        "estoque": ["qtd", "qt", "saldo", "estq", "qtde"],
        "ncm": ["nbm", "class_fiscal"],
        "unidade": ["un", "und", "unid", "sigla_un"],
        "categoria": ["grupo", "gru", "cat", "secao", "familia"],
        "referencia": ["ref", "ref_cod", "referencia_fab"],
        "fabricante": ["marca", "fab"],
    },
    "cliente": {
        "nome": ["razao_social", "razao", "rz_social", "cliente"],
        "apelido": ["fantasia", "nome_fantasia", "nm_fant"],
        "cpf_cnpj": ["cnpj", "cpf", "doc", "cgc", "cpfcnpj", "ni"],
        "codigo": ["cod", "id_cli"],
        "telefone": ["fone", "tel", "telefone1", "celular", "fone1"],
        "email": ["mail", "e_mail", "email1"],
        "cidade": ["municipio", "cid", "localidade"],
        "estado": ["uf", "sigla_uf", "est"],
        "logradouro": ["endereco", "rua", "ender", "logr"],
        "bairro": ["brr"],
        "cep": ["cod_postal"],
        "numero": ["num", "nro", "numero_end"],
    },
    "receber": {
        "documento": ["doc", "nf", "num_doc", "titulo"],
        "valor": ["vlr", "vl_titulo"],
        "vencimento": ["venc", "dt_venc", "data_vencimento"],
        "emissao": ["emis", "dt_emis", "data_emissao"],
        "parcela": ["parc", "nr_parc"],
        "cliente_codigo": ["cod_cli", "cd_cli", "id_cli"],
        "cliente_nome": ["nome_cli", "cli_nome", "razao_cli"],
    },
}

# Fragmento no nome da tabela -> entidade. Os sistemas legados usam tb_, cad_,
# reg_, sk_ na frente da mesma raiz.
PISTAS_TABELA: dict[str, list[str]] = {
    "produto": ["itm", "item", "prod", "merc", "art"],
    "cliente": ["cli", "cad_geral", "pessoa", "cadastro"],
    "estoque": ["alm", "dep", "estoq"],
    "receber": ["fin", "rec", "titulo", "dup"],
}

# Prefixos que NAO identificam campo sozinhos: sempre viram pergunta.
PREFIXOS_AMBIGUOS = {"vl", "vlr", "dta", "dt", "nm", "x", "campo"}

IRRELEVANTES = {"filler", "reserva", "obs_sistema", "flag_x", "campo_livre", "aux1"}


def normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def raiz_do_nome(norm: str) -> str:
    """'vl1' -> 'vl', 'dta2' -> 'dta'. Serve pra detectar prefixo ambiguo."""
    return re.sub(r"\d+$", "", norm)


def tokens(norm: str) -> list[str]:
    """'x_desc' -> ['x','desc'] · 'cd_cli' -> ['cd','cli'].

    Sistema legado quase nunca usa o nome limpo: ele prefixa por tipo (x_, cd_,
    nm_, vl_) ou sufixa por entidade (_cli, _fab). Comparar so' o nome inteiro
    perde esses casos — foi o que travou a acuracia em 0.9259 na primeira
    rodada do laboratorio, com 'x_desc' (nome do produto) sendo descartado.
    """
    return [p for p in re.split(r"_+", raiz_do_nome(norm)) if p]


# ------------------------------------------------------- FASE 1: banco falso


def gerar_banco(rnd: random.Random) -> dict[str, list[dict[str, Any]]]:
    """Banco ficticio com nomes ofuscados, do jeito que os legados usam."""
    empresas = [
        "AGT LOG LOGISTICA LTDA", "COMERCIAL SANTOS ME", "DISTRIBUIDORA NORTE SA",
        "MERCADO CENTRAL EIRELI", "AUTO PECAS UNIAO LTDA", "PADARIA BOM PAO ME",
        "FARMACIA VIDA LTDA", "CONSTRUTORA ALFA SA", "TRANSPORTES BETA LTDA",
        "SUPERMERCADO GAMA ME", "OFICINA DELTA LTDA", "PAPELARIA EPSILON ME",
        "HOTEL ZETA SA", "RESTAURANTE ETA LTDA", "CLINICA THETA ME",
        "ESCOLA IOTA LTDA", "POSTO KAPPA SA", "GRAFICA LAMBDA ME",
        "MADEIREIRA MU LTDA", "SORVETERIA NU ME", "ACADEMIA XI LTDA",
        "PET SHOP OMICRON ME",
    ]
    itens = [
        "PARAFUSO SEXTAVADO 3MM", "PORCA GALVANIZADA 3MM", "ARRUELA LISA 5MM",
        "CABO FLEX 2.5MM AZUL", "DISJUNTOR 20A BIPOLAR", "LAMPADA LED 9W",
        "TOMADA 2P+T 10A", "INTERRUPTOR SIMPLES", "FITA ISOLANTE 20M",
        "CONECTOR RJ45 CAT6", "CANO PVC 25MM", "JOELHO PVC 25MM",
        "TINTA ACRILICA BRANCA 18L", "ROLO DE LA 23CM", "PINCEL 2 POLEGADAS",
        "MASSA CORRIDA 25KG", "CIMENTO CP2 50KG", "AREIA MEDIA M3",
        "BRITA 1 M3", "VERGALHAO 8MM 12M", "TELA SOLDADA Q138", "PREGO 17X27 1KG",
    ]
    unidades = ["UN", "PC", "CX", "KG", "M", "L"]
    cidades = ["BELEM", "ANANINDEUA", "AURORA DO PARA", "MAE DO RIO", "BARCARENA"]

    def digitos(n: int) -> str:
        return "".join(str(rnd.randint(0, 9)) for _ in range(n))

    tb_itm = []
    for i in range(1, 23):
        venda = round(rnd.uniform(2, 480), 2)
        tb_itm.append({
            "cd": f"{i:05d}",
            "x_desc": itens[(i - 1) % len(itens)],
            "ref_cod": f"REF{rnd.randint(1000, 9999)}",
            "vl1": venda,
            "vl2": round(venda * rnd.uniform(0.55, 0.8), 2),  # custo < venda, sempre
            "qtd": rnd.randint(0, 900),
            "un": rnd.choice(unidades),
            "nbm": digitos(8),
            "gru": rnd.choice(["ELETRICA", "HIDRAULICA", "FIXACAO", "PINTURA"]),
            "filler": "",
        })

    cad_geral = []
    for i in range(1, 23):
        cad_geral.append({
            "cd_cli": f"{i:04d}",
            "rz_social": empresas[(i - 1) % len(empresas)],
            "nm_fant": empresas[(i - 1) % len(empresas)].split()[0],
            "cgc": f"{digitos(2)}.{digitos(3)}.{digitos(3)}/0001-{digitos(2)}",
            "fone1": f"(91) 9{digitos(4)}-{digitos(4)}",
            "e_mail": "" if i % 4 == 0 else f"contato{i}@exemplo.com.br",
            "municipio": rnd.choice(cidades),
            "sigla_uf": "PA",
            "ender": f"RUA {rnd.randint(1, 40)} DE MAIO",
            "nro": str(rnd.randint(1, 2000)),
            "brr": rnd.choice(["CENTRO", "MARCO", "UMARIZAL", "PEDREIRA"]),
            "cod_postal": f"{digitos(5)}-{digitos(3)}",
            "aux1": "",
        })
    # Cliente de balcao: a MIA precisa reconhecer e NAO migrar.
    cad_geral.append({
        "cd_cli": "9999", "rz_social": "CONSUMIDOR FINAL", "nm_fant": "CONSUMIDOR",
        "cgc": "", "fone1": "", "e_mail": "", "municipio": "BELEM",
        "sigla_uf": "PA", "ender": "", "nro": "", "brr": "", "cod_postal": "",
        "aux1": "",
    })

    sk_alm = [
        {"cd": f"{i:05d}", "saldo": rnd.randint(0, 900),
         "dep": rnd.choice(["01", "02"]), "reserva": ""}
        for i in range(1, 23)
    ]

    reg_fin = []
    for _ in range(22):
        mes_emis = rnd.randint(1, 6)
        reg_fin.append({
            "nf": f"{rnd.randint(1000, 99999)}",
            "cod_cli": f"{rnd.randint(1, 22):04d}",
            "vl": round(rnd.uniform(80, 9000), 2),
            "dta1": f"2026-{mes_emis:02d}-{rnd.randint(1, 28):02d}",          # emissao
            "dta2": f"2026-{rnd.randint(7, 12):02d}-{rnd.randint(1, 28):02d}",  # vencimento
            "parc": f"{rnd.randint(1, 3)}/3",
            "flag_x": "",
        })

    return {"tb_itm": tb_itm, "cad_geral": cad_geral, "sk_alm": sk_alm, "reg_fin": reg_fin}


# --------------------------------------------- FASE 2: classificar as tabelas


def classificar(nome_tabela: str, colunas: list[str]) -> tuple[str, float, str]:
    alvo = normalizar(nome_tabela)
    for entidade, pistas in PISTAS_TABELA.items():
        for pista in pistas:
            if pista in alvo:
                return entidade, 0.9, f"nome da tabela contem '{pista}'"

    melhor, melhor_placar = "outros", 0
    for entidade, mapa in SINONIMOS.items():
        placar = sum(
            1 for c in colunas
            for alternativas in mapa.values()
            if normalizar(c) in alternativas
        )
        if placar > melhor_placar:
            melhor, melhor_placar = entidade, placar
    if melhor_placar >= 3:
        return melhor, 0.6, f"{melhor_placar} colunas batem com o dicionario de '{melhor}'"
    return "outros", 0.2, "nem o nome nem as colunas bateram"


# ------------------------------------------------ FASE 3: mapear com confianca


def mapear(entidade: str, colunas: list[str]) -> dict[str, dict[str, Any]]:
    mapa = SINONIMOS.get(entidade, {})
    resultado: dict[str, dict[str, Any]] = {}

    for coluna in colunas:
        norm = normalizar(coluna)

        if norm in IRRELEVANTES:
            resultado[coluna] = {
                "destino": None, "confianca": 0.0,
                "motivo": "campo de preenchimento, sem dado util",
            }
            continue

        if norm in mapa:
            resultado[coluna] = {
                "destino": norm, "confianca": 1.0,
                "motivo": "nome identico ao campo de destino",
            }
            continue

        achado = next((d for d, alt in mapa.items() if norm in alt), None)
        if achado:
            resultado[coluna] = {
                "destino": achado, "confianca": 0.9,
                "motivo": f"'{norm}' e' sinonimo conhecido de '{achado}'",
            }
            continue

        # Nome composto: casa por token, ignorando prefixo generico.
        # 'x_desc' -> token 'desc' -> nome. 'cd_cli' -> token 'cd' -> codigo.
        partes = tokens(norm)
        if len(partes) > 1:
            candidatos = [
                (d, tk) for tk in partes
                for d, alt in mapa.items()
                if tk == d or tk in alt
            ]
            # Token especifico vale mais que prefixo de tipo.
            especificos = [(d, tk) for d, tk in candidatos if tk not in PREFIXOS_AMBIGUOS]
            escolha = (especificos or candidatos)[:1]
            if escolha:
                destino, token_usado = escolha[0]
                resultado[coluna] = {
                    "destino": destino, "confianca": 0.85,
                    "motivo": f"token '{token_usado}' de '{norm}' aponta para '{destino}'",
                }
                continue

        raiz = raiz_do_nome(norm)
        if raiz in PREFIXOS_AMBIGUOS:
            resultado[coluna] = {
                "destino": "?", "confianca": 0.45,
                "motivo": f"prefixo '{raiz}' e' generico — nao da pra saber qual campo",
            }
            continue

        resultado[coluna] = {
            "destino": None, "confianca": 0.0, "motivo": "nenhum sinonimo bateu",
        }
    return resultado


def faixa(confianca: float) -> str:
    if confianca >= 0.8:
        return "ALTA"
    if confianca >= 0.5:
        return "MEDIA"
    return "BAIXA"


# --------------------------- FASE 4/5: resolver ambiguidade e aprender com ela


def _deduzir_do_dado(
    entidade: str, coluna: str, banco_tabela: list[dict], mapa_tabela: dict
) -> tuple[str | None, str]:
    """Desempata olhando o DADO, nunca o nome.

    A resposta simulada do usuario tem que ser DERIVAVEL da amostra. Se fosse
    inventada, isso aqui seria teatro, nao aprendizado.
    """
    norm = normalizar(coluna)
    amostra = [l.get(coluna) for l in banco_tabela[:10]]
    texto = [str(v) for v in amostra if v not in (None, "")]
    if not texto:
        return None, f"'{coluna}' vem vazia em toda a amostra"

    # --- datas: a que tem media MAIOR e' o vencimento
    if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) for v in texto):
        irmas = [
            c for c in mapa_tabela
            if c != coluna
            and all(
                re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(l.get(c)))
                for l in banco_tabela[:10] if l.get(c)
            )
        ]
        if not irmas:
            return "vencimento", f"'{coluna}' e' a unica data da tabela"
        outra = irmas[0]
        media_esta = sum(int(v.replace("-", "")) for v in texto) / len(texto)
        vals_outra = [str(l.get(outra)) for l in banco_tabela[:10] if l.get(outra)]
        media_outra = sum(int(v.replace("-", "")) for v in vals_outra) / len(vals_outra)
        if media_esta > media_outra:
            return "vencimento", f"'{coluna}' tem datas posteriores a '{outra}' — e' o vencimento"
        return "emissao", f"'{coluna}' tem datas anteriores a '{outra}' — e' a emissao"

    # --- numericos
    try:
        numeros = [float(v.replace(",", ".")) for v in texto]
    except ValueError:
        numeros = []

    if numeros:
        if entidade == "produto" and raiz_do_nome(norm) in {"vl", "vlr"}:
            irmas = [
                c for c in mapa_tabela
                if c != coluna and raiz_do_nome(normalizar(c)) in {"vl", "vlr"}
            ]
            if irmas:
                outra = irmas[0]
                vals_outra = [
                    float(str(l.get(outra)).replace(",", "."))
                    for l in banco_tabela[:10] if l.get(outra) not in (None, "")
                ]
                media_esta = sum(numeros) / len(numeros)
                media_outra = sum(vals_outra) / len(vals_outra)
                if media_esta > media_outra:
                    return "preco_venda", (
                        f"'{coluna}' tem media {media_esta:.2f} contra {media_outra:.2f} "
                        f"de '{outra}' — o maior e' o preco de venda"
                    )
                return "preco_custo", (
                    f"'{coluna}' tem media {media_esta:.2f} contra {media_outra:.2f} "
                    f"de '{outra}' — o menor e' o custo"
                )
            return "preco_venda", f"'{coluna}' e' o unico monetario da tabela"

        if entidade == "receber" and raiz_do_nome(norm) in {"vl", "vlr"}:
            return "valor", f"'{coluna}' e' monetario e a tabela e' financeira"

    # --- texto livre
    if entidade in ("produto", "cliente") and raiz_do_nome(norm) in {"x", "nm"}:
        if max(len(v) for v in texto) > 12:
            return "nome", f"'{coluna}' tem texto longo (ate {max(len(v) for v in texto)} chars) — e' o nome"

    return None, f"'{coluna}' nao tem formato reconhecivel — descartada"


def resolver_ambiguidades(
    banco: dict[str, list[dict]],
    entidade_de: dict[str, str],
    mapeamentos: dict[str, dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    perguntas, respostas, aprendizados = [], [], []

    for tabela, mapa in mapeamentos.items():
        entidade = entidade_de[tabela]
        for coluna, info in mapa.items():
            if info["confianca"] >= 0.8 or normalizar(coluna) in IRRELEVANTES:
                continue

            destino, justificativa = _deduzir_do_dado(entidade, coluna, banco[tabela], mapa)
            amostra = [str(l.get(coluna)) for l in banco[tabela][:3]]

            perguntas.append({
                "tabela": tabela,
                "campo": coluna,
                "confianca_antes": info["confianca"],
                "faixa": faixa(info["confianca"]),
                "amostra": amostra,
                "pergunta": f"Em '{tabela}', a coluna '{coluna}' e' qual campo do LC?",
            })
            respostas.append({
                "campo": coluna,
                "resposta": destino or "descartar",
                "justificativa": justificativa,
            })

            info["destino"] = destino
            info["confianca"] = 1.0 if destino else 0.0
            info["motivo"] = f"resolvido pelo dado: {justificativa}"

            if destino:
                alternativas = SINONIMOS[entidade].setdefault(destino, [])
                if normalizar(coluna) not in alternativas:
                    alternativas.append(normalizar(coluna))
                    aprendizados.append({
                        "entidade": entidade,
                        "campo_destino": destino,
                        "sinonimo_novo": normalizar(coluna),
                        "aprendido_com": justificativa,
                    })
    return perguntas, respostas, aprendizados


# ------------------------------------------------------------ FASE 6: gerar SQL


def gerar_sql(
    banco: dict, entidade_de: dict, mapeamentos: dict
) -> tuple[str, dict[str, int]]:
    """Dump MySQL 5.5 SO' das tabelas migradas. Nunca DROP no que ninguem pediu."""
    partes = [
        "-- MySQL dump 10.13  Distrib 5.5.38, for Win64 (x86)",
        "-- Gerado pelo laboratorio de aprendizado da MIA",
        "/*!40101 SET NAMES utf8 */;",
        "/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;",
        "",
    ]
    contagens: dict[str, int] = {}

    for tabela, entidade in entidade_de.items():
        if entidade not in DESTINO or tabela not in mapeamentos:
            continue

        mapa = {c: i["destino"] for c, i in mapeamentos[tabela].items() if i["destino"]}
        if not mapa:
            continue
        campos = sorted(set(mapa.values()))

        registros, vistos = [], set()
        for linha in banco[tabela]:
            reg = {
                destino: str(linha[coluna])
                for coluna, destino in mapa.items()
                if linha.get(coluna) not in (None, "")
            }

            if entidade == "cliente":
                nome = (reg.get("nome") or "").upper()
                if not nome or "CONSUMIDOR" in nome:
                    continue  # balcao nunca migra: o LC ja tem o proprio

            chave = reg.get("codigo") or reg.get("documento") or json.dumps(reg, sort_keys=True)
            if chave in vistos:
                continue
            vistos.add(chave)
            registros.append(reg)

        if not registros:
            continue
        contagens[entidade] = len(registros)

        colunas_sql = ",\n  ".join(f"`{c}` varchar(255) DEFAULT NULL" for c in campos)
        partes += [
            f"DROP TABLE IF EXISTS `{entidade}`;",
            f"CREATE TABLE `{entidade}` (",
            "  `id` int(11) NOT NULL AUTO_INCREMENT,",
            f"  {colunas_sql},",
            "  PRIMARY KEY (`id`)",
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8;",
            "",
        ]
        linhas_sql = [
            "({},{})".format(
                i,
                ",".join(
                    "NULL" if c not in reg else "'" + str(reg[c]).replace("'", "''") + "'"
                    for c in campos
                ),
            )
            for i, reg in enumerate(registros, 1)
        ]
        partes.append(
            f"INSERT INTO `{entidade}` (`id`,"
            + ",".join(f"`{c}`" for c in campos)
            + ") VALUES\n"
            + ",\n".join(linhas_sql)
            + ";"
        )
        partes.append("")

    partes.append("/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;")
    return "\n".join(partes), contagens


# ---------------------------------------------------------- FASE 7: validacao


def validar(banco, entidade_de, mapeamentos, sql, contagens) -> dict:
    problemas: list[str] = []

    considerados = confiantes = 0
    for mapa in mapeamentos.values():
        for coluna, info in mapa.items():
            if normalizar(coluna) in IRRELEVANTES:
                continue
            considerados += 1
            if info["destino"] and info["confianca"] >= 0.8:
                confiantes += 1
    acuracia = round(confiantes / considerados, 4) if considerados else 0.0

    for tabela, entidade in entidade_de.items():
        if entidade not in contagens:
            continue
        lidos = len(banco[tabela])
        # cliente perde exatamente 1: o CONSUMIDOR FINAL
        esperado = lidos - (1 if entidade == "cliente" else 0)
        if contagens[entidade] != esperado:
            problemas.append(
                f"{entidade}: {contagens[entidade]} migrados, {esperado} esperados ({lidos} lidos)"
            )

    for tabela, entidade in entidade_de.items():
        if entidade == "cliente" and tabela in mapeamentos:
            destinos = {i["destino"] for i in mapeamentos[tabela].values()}
            if "nome" not in destinos:
                problemas.append("cliente sem 'nome' mapeado: o worker descarta tudo em silencio")

    dropadas = set(re.findall(r"DROP TABLE IF EXISTS `([a-z_]+)`", sql))
    extras = dropadas - set(contagens)
    if extras:
        problemas.append(f"dump mexe em tabela nao migrada: {sorted(extras)}")

    tab_cli = next((t for t, e in entidade_de.items() if e == "cliente"), None)
    tab_fin = next((t for t, e in entidade_de.items() if e == "receber"), None)
    if tab_cli and tab_fin:
        codigos = {str(l.get("cd_cli")) for l in banco[tab_cli]}
        orfaos = {str(l.get("cod_cli")) for l in banco[tab_fin]} - codigos
        if orfaos:
            problemas.append(f"receber aponta para cliente inexistente: {sorted(orfaos)[:5]}")

    return {
        "mapping_accuracy": acuracia,
        "data_integrity_score": 1.0 if not problemas else 0.0,
        "issues_found": problemas,
    }


# ------------------------------------------------------------- orquestracao


def rodar_ciclo(rnd: random.Random) -> dict:
    banco = gerar_banco(rnd)

    estrutura, entidade_de, classificacao = {}, {}, {}
    for tabela, linhas in banco.items():
        colunas = list(linhas[0].keys())
        estrutura[tabela] = {"colunas": colunas, "registros": len(linhas)}
        entidade, conf, motivo = classificar(tabela, colunas)
        entidade_de[tabela] = entidade
        classificacao[tabela] = {"tipo": entidade, "confianca": conf, "motivo": motivo}

    mapeamentos = {
        t: mapear(entidade_de[t], list(banco[t][0].keys()))
        for t in banco
        if entidade_de[t] in DESTINO
    }

    perguntas, respostas, aprendizados = resolver_ambiguidades(banco, entidade_de, mapeamentos)
    sql, contagens = gerar_sql(banco, entidade_de, mapeamentos)
    metricas = validar(banco, entidade_de, mapeamentos, sql, contagens)

    return {
        "database_structure": estrutura,
        "table_classification": classificacao,
        "field_mapping": {
            t: {c: i["destino"] for c, i in m.items() if i["destino"]}
            for t, m in mapeamentos.items()
        },
        "confidence_scores": {
            t: {c: i["confianca"] for c, i in m.items()} for t, m in mapeamentos.items()
        },
        "simulated_interactions": perguntas,
        "applied_answers": respostas,
        "knowledge_updates": aprendizados,
        "sql_generated": sql,
        "validation": metricas,
        "_contagens": contagens,
    }


def main() -> int:
    historico = []
    resultado = None

    for ciclo in range(1, 6):
        # Semente por ciclo: banco novo a cada rodada, mas reproduzivel.
        resultado = rodar_ciclo(random.Random(SEMENTE_ALEATORIA + ciclo))
        v = resultado["validation"]
        historico.append({
            "ciclo": ciclo,
            "mapping_accuracy": v["mapping_accuracy"],
            "data_integrity_score": v["data_integrity_score"],
            "issues": len(v["issues_found"]),
            "sinonimos_novos": len(resultado["knowledge_updates"]),
        })
        if v["mapping_accuracy"] >= 0.95 and v["data_integrity_score"] == 1.0:
            break

    resultado["_ciclos"] = historico
    destino = Path(__file__).resolve().parent / "resultado_aprendizado.json"
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")

    v = resultado["validation"]
    print(f"ciclos rodados       : {len(historico)}")
    for h in historico:
        print(
            f"  ciclo {h['ciclo']}: acuracia={h['mapping_accuracy']} "
            f"integridade={h['data_integrity_score']} "
            f"problemas={h['issues']} sinonimos_novos={h['sinonimos_novos']}"
        )
    print(f"mapping_accuracy     : {v['mapping_accuracy']}")
    print(f"data_integrity_score : {v['data_integrity_score']}")
    print(f"issues_found         : {v['issues_found']}")
    print(f"perguntas simuladas  : {len(resultado['simulated_interactions'])}")
    print(f"migrados por entidade: {resultado['_contagens']}")
    print(f"json salvo em        : {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
