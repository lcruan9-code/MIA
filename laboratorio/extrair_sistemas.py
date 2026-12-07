"""Minera o worker-java e escreve uma semente de caderno por sistema.

Por que mecanico: sao 32 sistemas e 502 arquivos .java. Ler isso num LLM custa
uma fortuna em token e ainda erra. Regex sobre o codigo real acerta mais e sai
de graca. O que o codigo NAO diz (por que uma decisao foi tomada) vem do
dicionario CURADO abaixo, escrito a partir das investigacoes de producao.

Uso: agent/.venv/Scripts/python.exe laboratorio/extrair_sistemas.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ_MIA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_MIA / "agent"))

WORKER = Path(
    r"C:\PROJETOS\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java\src\br\com\lcsistemas"
)
SEMENTE = RAIZ_MIA / "caderno" / "semente"

# Assinatura no codigo -> SGBD de origem.
PISTAS_SGBD = [
    (r"jdbc:firebirdsql|FBManager|org\.firebirdsql", "Firebird"),
    (r"jdbc:sqlserver|SQLServerDriver|\.mdf|\.bak", "SQL Server"),
    (r"jdbc:postgresql|org\.postgresql", "PostgreSQL"),
    (r"jdbc:mysql|com\.mysql", "MySQL"),
    (r"mongo|Mongo|bson", "MongoDB"),
    (r"access-parser|\.mdb|Jackcess", "Access"),
]

# Classe de step -> entidade que ela migra.
ENTIDADES = [
    ("produto", r"Produto"),
    ("cliente", r"Cliente"),
    ("fornecedor", r"Fornecedor"),
    ("estoque", r"Estoque|Saldo"),
    ("receber", r"Receber|ContasReceber"),
    ("pagar", r"Pagar|ContasPagar"),
    ("categoria", r"Categoria|Grupo"),
    ("unidade", r"Unidade"),
    ("fabricante", r"Fabricante|Marca"),
    ("tributacao", r"Tributacao|GrupoTributacao|Cst|Ncm|Cest"),
]

# O que o codigo nao conta: o PORQUE, vindo de investigacao de producao.
# Chave = pasta do sistema no worker.
CURADO: dict[str, dict] = {
    "syspdv/gfil": {
        "armadilha": "Firebird 4 com cadeado de ROLE SYSDBA. Abrir em modo embedded como GFILMASTER, sem GUI e sem senha.",
    },
    "syspdv/athenas": {
        "armadilha": "Firebird 2.5. Tabelas com nome cXXXXXX (DESTAK/INFORTEC) — o numero muda por instalacao, nunca fixar.",
    },
    "syspdv/sief": {
        "armadilha": "Firebird 3.0 (ODS 12) — engine que faltava no worker. Nao tem contas a receber nem a pagar.",
    },
    "syspdv/digisat": {
        "armadilha": "Origem e' dump MongoDB, nao banco relacional. Precisa decode + restore + ETL para MySQL 5.5 antes de migrar.",
    },
    "syspdv/linkpro": {
        "armadilha": "PostgreSQL 9.5, schema public. Telefone e' array[]. Receber/pagar ficam de fora (cliente e' a vista; existe a view vw_contas_pagar_receber).",
    },
    "syspdv/esystem": {
        "armadilha": "SQL Server via .MDF+.LDF. Estoque sai de movest, codigo de barras tem tabela propria. Tem receber, nao tem pagar.",
    },
    "syspdv/hiper": {
        "armadilha": "SQL Server .bak versao 998 (2025). Tem grade/variacao, endereco por IBGE, estoque somado. Sem contas.",
    },
    "syspdv/better": {
        "armadilha": "SQL Server .bak, schema dbo. Endereco por FK; tipopessoa 'Todos' vale para cliente E fornecedor. Tributacao por NCM. Sem receber/pagar.",
    },
    "syspdv/acmil": {
        "armadilha": "Firebird 2.5, tabelas TB_*. EXCLUIDO='*' marca registro apagado. NBM vira ncm sem ponto. CEST vem direto.",
    },
    "syspdv/rm": {
        "armadilha": "SQL Server .MDF+.LDF, tabelas tab_*. Tem receber E pagar. Cidade resolve por IBGE direto.",
    },
    "syspdv/sti3": {
        "armadilha": "Origem e' dump MySQL (.sql), tipo 'mysqldump'. Produto sai de estoque/grade. Pegadinha: o dump vem sem USE, precisa injetar o banco.",
    },
    "syspdv/resulth": {
        "armadilha": "Firebird 2.5 ODS 11.2, dialeto 1. Tributacao por CSOSN. Estoque somado do COMPPROD (grade). Reconhecimento exige fbserver 2.5 em porta propria.",
    },
    "syspdv/supermarket": {
        "armadilha": "Access 97 protegido — lido por python access-parser, com staging em dump MySQL. Moeda multiplicada por 10000. Sem NCM/CEST e sem contas.",
    },
    "syspdv/moderniza": {
        "armadilha": "SQL Server .bak. Entidade unica cli+forn. EXCECAO da regra de regime: a origem nao tem CST, usa tributacao fixa 15/289.",
    },
    "host_hotline": {
        "armadilha": "Pacote isolado e auto-contido. Regime define cst (Normal) ou csosn (Simples). Telefones vao nos campos proprios.",
    },
    "syspdv/excel": {
        "armadilha": "Nao le banco: recebe JSON ja mapeado (produtos/clientes/receber). E' o caminho que a MIA usa para planilha.",
    },
    "syspdv/lcweb": {
        "armadilha": "Saida, nao entrada: exporta exportacaoTabelas.xml no formato JAXB do LC WEB.",
    },
}


# Nome do SGBD citado no texto curado -> serve de fallback quando o codigo de
# conexao mora fora da pasta do sistema (conector compartilhado).
NOMES_SGBD = ["Firebird", "SQL Server", "PostgreSQL", "MySQL", "MongoDB", "Access"]


def sgbd_do_texto(texto: str) -> str | None:
    achados = [n for n in NOMES_SGBD if n.lower() in texto.lower()]
    return " / ".join(achados) if achados else None


def sgbd_de(arquivos: list[Path]) -> str:
    achados = []
    for arq in arquivos:
        try:
            texto = arq.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for padrao, nome in PISTAS_SGBD:
            if re.search(padrao, texto) and nome not in achados:
                achados.append(nome)
    return " / ".join(achados) if achados else "nao detectado no codigo"


def entidades_de(pasta_step: Path) -> list[str]:
    nomes = [p.stem for p in pasta_step.glob("*.java")]
    achadas = []
    for entidade, padrao in ENTIDADES:
        if any(re.search(padrao, n) for n in nomes) and entidade not in achadas:
            achadas.append(entidade)
    return achadas


# Tabelas do DESTINO (LC). Aparecem em FROM/JOIN porque o worker consulta o
# H2 de destino no meio do ETL — se ficarem na lista, a MIA "reconhece" o
# sistema errado, ja que todo sistema teria as mesmas.
DESTINO_LC = {
    "lc_sistemas", "produto", "cliente", "fornecedor", "categoria",
    "subcategoria", "unidade", "ncm", "cest", "cst", "grupotributacao",
    "fabricante", "estoque", "estoquesaldo", "receber", "pagar",
    "ajusteestoque", "empresa",
}


def tabelas_de(arquivos: list[Path], limite: int = 25) -> list[str]:
    """Tabelas de ORIGEM citadas em FROM/JOIN. E' o que a MIA usa para
    reconhecer o sistema olhando o schema de um banco desconhecido."""
    achadas: set[str] = set()
    padrao = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_$]{2,})", re.I)
    for arq in arquivos:
        try:
            texto = arq.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in padrao.finditer(texto):
            nome = m.group(1).lower()
            if nome in {"dual", "select", "where", "inner", "left", "outer", "on"}:
                continue
            if nome in DESTINO_LC:
                continue
            achadas.add(nome)
    return sorted(achadas)[:limite]


def main() -> int:
    SEMENTE.mkdir(parents=True, exist_ok=True)
    pastas = sorted(p.parent for p in WORKER.rglob("step") if p.is_dir())
    escritos, pulados = 0, []

    for pasta in pastas:
        chave = str(pasta.relative_to(WORKER)).replace("\\", "/")
        slug = chave.split("/")[-1]
        arquivos = list(pasta.rglob("*.java"))
        if not arquivos:
            continue

        entidades = entidades_de(pasta / "step")
        if not entidades:
            pulados.append(chave)
            continue

        semente = {
            "sistema": slug,
            "nome_completo": slug.upper().replace("_", " / "),
            "chave_no_portal": slug,
            "pacote_no_worker": f"br.com.lcsistemas.{chave.replace('/', '.')}",
            "origem": {
                "sgbd": sgbd_de(arquivos),
                "observacao": CURADO.get(chave, {}).get(
                    "armadilha", "sem armadilha registrada — confirmar com o usuario na primeira migracao"
                ),
            },
            "estado": "implementado_no_worker",
            "entidades_suportadas": entidades,
            "tabelas_de_origem_conhecidas": tabelas_de(arquivos),
            "steps": sorted(p.stem for p in (pasta / "step").glob("*.java")),
            "fonte": "extraido_do_worker_java",
        }
        if "nao detectado" in semente["origem"]["sgbd"]:
            pelo_texto = sgbd_do_texto(semente["origem"]["observacao"])
            if pelo_texto:
                semente["origem"]["sgbd"] = pelo_texto + " (da nota curada, nao do codigo)"

        if "nao detectado" in semente["origem"]["sgbd"] and "/" in chave:
            # Conector compartilhado: os syspdv/* usam o do pacote pai. Olhar so'
            # os .java soltos na raiz do pai, nunca os de outro sistema irmao.
            pai = pasta.parent
            do_pai = sgbd_de(list(pai.glob("*.java")))
            if "nao detectado" not in do_pai:
                semente["origem"]["sgbd"] = f"{do_pai} (herdado do pacote {pai.name})"

        (SEMENTE / f"{slug}.json").write_text(
            json.dumps(semente, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        escritos += 1

    print(f"sementes escritas: {escritos}")
    if pulados:
        print(f"pulados (sem entidade reconhecida): {pulados}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
