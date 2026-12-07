"""Dicionario de mapeamento que MORA NO CADERNO, nao no codigo.

Enquanto os sinonimos estavam escritos no .py, quem aprendia era o arquivo:
para ensinar 'especi' era preciso editar codigo. Aqui o dicionario e' DADO —
a MIA le no inicio e escreve de volta quando o usuario confirma uma coluna.
Banco novo com nome nunca visto vira uma pergunta, a resposta vira sinonimo, e
o proximo banco parecido passa sozinho.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agent"))

from app import config  # noqa: E402

ARQ = Path(config.CADERNO_DIR) / "aprendido" / "dicionario.json"

# Base minima. Tudo que vier depois entra por confirmacao do usuario.
BASE: dict[str, Any] = {
    "sinonimos": {
        "cliente": {
            "nome": ["nome", "cliente", "razao", "razao_social"],
            "apelido": ["fantasia", "nome_fantasia", "apelido"],
            "cpf_cnpj": ["cnpj", "cpf", "cgc", "documento"],
            "codigo": ["codigo", "cod"],
            "telefone": ["fone", "tel", "telefone", "celular"],
            "email": ["email", "mail"],
            "cidade": ["cidade", "municipio"],
            "estado": ["uf", "estado"],
            "logradouro": ["endereco", "rua", "logradouro"],
            "bairro": ["bairro"],
            "cep": ["cep"],
            "numero": ["numero", "num", "nro"],
            "complemento": ["complemento", "compl"],
        },
        "fornecedor": {
            "nome": ["nome", "fornecedor", "razao", "razao_social"],
            "apelido": ["fantasia", "nome_fantasia", "apelido"],
            "cpf_cnpj": ["cnpj", "cpf", "cgc", "documento"],
            "codigo": ["codigo", "cod"],
            "telefone": ["fone", "tel", "telefone"],
            "email": ["email", "mail"],
            "cidade": ["cidade", "municipio"],
            "estado": ["uf", "estado"],
            "logradouro": ["endereco", "rua", "logradouro"],
            "bairro": ["bairro"],
            "cep": ["cep"],
            "numero": ["numero", "num", "nro"],
        },
        "produto": {
            "nome": ["nome", "descricao", "desc", "produto"],
            "codigo": ["codigo", "cod"],
            "codigo_barras": ["barras", "ean", "gtin", "codbarra"],
            "preco_venda": ["preco_venda", "prvenda", "vlvenda", "venda"],
            "preco_custo": ["preco_custo", "prcusto", "vlcusto", "custo"],
            "estoque": ["estoque", "qtd", "qtde", "saldo"],
            "ncm": ["ncm", "nbm"],
            "unidade": ["unidade", "un", "und"],
            "categoria": ["categoria", "grupo", "cat"],
            "fabricante": ["fabricante", "marca"],
            "referencia": ["referencia", "ref"],
        },
    },
    "pistas_tabela": {
        "cliente": ["cliente", "clie"],
        "fornecedor": ["fornecedor", "fornec"],
        "produto": ["produto", "prod", "merc", "item"],
    },
    "nao_e_cadastro": [
        "composi", "itens", "item_", "_item", "movim", "hist", "grupo",
        "_ant", "_exclu", "log", "temp", "aux", "ordemserv", "delivery", "backup",
    ],
    # Token que so' repete a entidade da tabela: LOCAL_PRODUTO e' prateleira.
    "token_inutil": ["produto", "prod", "cliente", "clie", "fornecedor", "merc", "item"],
    "genericos": ["cd", "cod", "id", "vl", "vlr", "nm", "ds", "dsc", "tp", "nr", "dt", "dta"],
}


def normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def carregar() -> dict[str, Any]:
    """Base + o que ja foi aprendido. Cria o arquivo na primeira vez."""
    if not ARQ.exists():
        ARQ.parent.mkdir(parents=True, exist_ok=True)
        ARQ.write_text(json.dumps(BASE, ensure_ascii=False, indent=2), encoding="utf-8")
        return json.loads(json.dumps(BASE))

    dados = json.loads(ARQ.read_text(encoding="utf-8"))
    # Merge com a BASE: chave nova no codigo entra sem apagar o aprendido.
    for entidade, campos in BASE["sinonimos"].items():
        alvo = dados.setdefault("sinonimos", {}).setdefault(entidade, {})
        for campo, alternativas in campos.items():
            atual = alvo.setdefault(campo, [])
            for alt in alternativas:
                if alt not in atual:
                    atual.append(alt)
    for chave in ("pistas_tabela", "nao_e_cadastro", "token_inutil", "genericos"):
        if chave not in dados:
            dados[chave] = BASE[chave]
    return dados


def aprender_sinonimo(
    entidade: str, campo_lc: str, coluna: str, quem_confirmou: str = "usuario"
) -> bool:
    """Grava a resposta do usuario. Devolve False se ja sabia."""
    dados = carregar()
    alvo = dados.setdefault("sinonimos", {}).setdefault(entidade, {}).setdefault(campo_lc, [])
    novo = normalizar(coluna)
    if novo in alvo:
        return False
    alvo.append(novo)
    dados.setdefault("historico", []).append(
        {"entidade": entidade, "campo_lc": campo_lc, "sinonimo": novo, "fonte": quem_confirmou}
    )
    ARQ.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def aprender_pista_tabela(entidade: str, fragmento: str) -> bool:
    """Ensina que tabela com esse fragmento no nome e' dessa entidade."""
    dados = carregar()
    alvo = dados.setdefault("pistas_tabela", {}).setdefault(entidade, [])
    frag = normalizar(fragmento)
    if frag in alvo:
        return False
    alvo.append(frag)
    ARQ.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


if __name__ == "__main__":
    d = carregar()
    print(f"dicionario em: {ARQ}")
    for ent, campos in d["sinonimos"].items():
        print(f"  {ent:12} {len(campos)} campos, {sum(len(v) for v in campos.values())} sinonimos")
    print(f"  historico de aprendizado: {len(d.get('historico', []))}")
