"""Ensina a MIA a OPERAR o motor: engines, Firebird por ODS, Docker, skills.

Complementa as sementes por sistema (extrair_sistemas.py). Aqui vai o que vale
para qualquer migracao — o que ela precisa saber para desatar no e' de um
sistema especifico.

Uso: agent/.venv/Scripts/python.exe laboratorio/ensinar_operacao.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agent"))

from app import caderno  # noqa: E402

FONTE = "worker_java_migrador_web_local"

# Regras transversais: entram no _geral.json e aparecem SEMPRE no prompt dela.
REGRAS_GERAIS = [
    {
        "assunto": "engines_por_formato",
        "regra": (
            "O formato do arquivo decide o gerenciador: .FDB/.FBK -> GerenciadorFirebird; "
            ".BAK/.MDF+.LDF -> GerenciadorSqlServer; dump .sql do MySQL -> GerenciadorMysqlDump; "
            "PostgreSQL -> GerenciadorPostgres; dump MongoDB -> GerenciadorDigisat; "
            ".MDB (Access) -> staging via python access-parser."
        ),
        "detalhe": (
            "Se o usuario mandar um arquivo cujo formato voce nao reconhece, PERGUNTE. "
            "Nao chute o gerenciador: escolher errado da erro de conexao que parece "
            "'worker parado' e manda o suporte cacar problema no lugar errado."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "firebird_versao_por_ods",
        "regra": (
            "Firebird nao abre banco de ODS mais novo que a engine. O worker detecta o ODS "
            "pelo erro isc_wrong_ods (335544379) e TROCA de versao sozinho "
            "(GerenciadorFirebird.trocarParaVersao). Versoes disponiveis: 2.5.9, 3.0.14, 4.0.6, 5.0.3."
        ),
        "detalhe": (
            "ODS 10.x = FB 1.x -> usar FB25. ODS 11.0 = FB 2.0 -> FB25. ODS 11.1 = FB 2.1 -> FB25. "
            "ODS 11.2 = FB 2.5 -> FB25. ODS 12 = FB 3.0 -> FB30. ODS 13 = FB 4.0 -> FB40. "
            "Quando precisa subir de ODS 11.2 para 12.2, o caminho e' gbak (backup/restore), "
            "nao troca de engine. Se o erro for de ODS, NAO diga que o banco esta corrompido."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "firebird_porta_e_docker",
        "regra": (
            "Firebird escuta na 3050. Em Docker o entrypoint sobe o firebird3.0 e confere "
            "com 'nc -z localhost 3050' antes de seguir; se o init.d falhar, tenta "
            "start-stop-daemon. Local, o worker usa modo embedded quando possivel."
        ),
        "detalhe": (
            "Reconhecimento de sistema que exige servidor proprio (ex: RESULTH, que precisa "
            "de fbserver 2.5) usa porta separada para nao brigar com a instalacao do usuario. "
            "Se a conexao falhar, confira se a porta responde ANTES de culpar o arquivo."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "cadeado_de_role",
        "regra": (
            "Alguns bancos vem com ROLE SYSDBA bloqueada (GFIL, SYMAC). Nao adianta insistir "
            "com SYSDBA/masterkey: abra em modo embedded com o usuario da aplicacao "
            "(GFIL -> GFILMASTER; SYMAC -> usuario SYMAC do security2.fdb local)."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "transliteracao_firebird",
        "regra": (
            "Erro ISC 335544565 (Cannot transliterate) em texto legado se resolve com "
            "CAST da coluna para CHARACTER SET OCTETS e leitura leniente em WIN-1252 "
            "(StepBase.octets). Nao e' corrupcao do banco."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "leitura_numerica",
        "regra": (
            "Nunca ler numero direto da origem com getInt/getDouble. Use StepBase.toIntOrNull "
            "para codigo/codigo de barras e numBR para valor em formato brasileiro. "
            "Origem legada guarda numero como texto sujo e o driver estoura ou trunca."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "isolamento_por_sistema",
        "regra": (
            "Cada sistema de origem tem pasta e steps proprios no worker. Reusar so' o "
            "StepBase e o nucleo. Nunca alterar o step de um sistema para atender outro: "
            "quebra migracao que ja estava validada em producao."
        ),
        "confianca": 1.0,
        "fonte": FONTE,
    },
    {
        "assunto": "selecao_de_tabelas",
        "regra": (
            "Sempre informe as tabelas selecionadas ao worker. Selecao vazia faz "
            "temSelecao() dar falso e o dump final sai com o schema INTEIRO — importar "
            "esse .sql apaga produto/estoque/receber do cliente numa migracao so' de cliente."
        ),
        "detalhe": "Algumas entidades ligam outras: RECEBER liga CLIENTE, PAGAR liga FORNECEDORES. Avise o usuario quando isso acontecer.",
        "confianca": 1.0,
        "fonte": FONTE,
    },
]

# Skills do worker: blocos de conhecimento que o time ja documentou.
SKILLS = [
    ("ARQUITETURA_ETL", "Como o ETL do worker e' montado: engine -> strategy por sistema -> steps na ordem, com H2 de destino no meio e dump MySQL 5.5 no fim."),
    ("PARSER_JDBC", "Leitura de schema por JDBC: e' assim que o worker descobre tabelas e colunas de um banco desconhecido."),
    ("GRUPOTRIBUTACAO", "Montagem do grupo de tributacao no destino. Depende do regime (SIMPLES/NORMAL) escolhido pelo usuario."),
    ("TELEFONE", "Normalizacao de telefone: vai sempre para os campos proprios do cliente/fornecedor, nunca so' na observacao."),
    ("CORRECAONULOO", "Tratamento de nulo/vazio na origem antes de gravar no destino."),
    ("UI_NETBEANS", "A interface desktop do worker (NetBeans). Nao e' o caminho do portal nem o da MIA."),
]


def main() -> int:
    # 1) regras gerais: append no _geral.json, sem perder o que ja existe
    arq_geral = RAIZ / "caderno" / "semente" / "_geral.json"
    geral = json.loads(arq_geral.read_text(encoding="utf-8"))
    existentes = {r.get("assunto") for r in geral.get("regras", [])}
    novas = [r for r in REGRAS_GERAIS if r["assunto"] not in existentes]
    geral["regras"] = geral.get("regras", []) + novas
    arq_geral.write_text(json.dumps(geral, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) skills como licoes
    for nome, resumo in SKILLS:
        caderno.anotar(
            tipo="skill_do_worker",
            texto=f"SKILL {nome}: {resumo}",
            fonte=FONTE,
        )

    # 3) inventario dos sistemas conhecidos
    sistemas = caderno.sistemas_conhecidos()
    caderno.anotar(
        tipo="inventario",
        texto=(
            f"O worker implementa {len(sistemas)} sistemas de origem. Antes de perguntar "
            "'qual e' o sistema?', consulte a semente do caderno: ela traz SGBD, entidades "
            "suportadas, tabelas de origem conhecidas e a armadilha de cada um. Para "
            "identificar um banco desconhecido, compare as tabelas dele com "
            "'tabelas_de_origem_conhecidas' de cada semente."
        ),
        fonte=FONTE,
    )

    print(f"regras gerais novas : {len(novas)} (total {len(geral['regras'])})")
    print(f"skills gravadas     : {len(SKILLS)}")
    print(f"sistemas na semente : {len(sistemas)}")
    print(f"resumo no prompt    : {len(caderno.resumo_para_prompt())} chars")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
