"""A MIA mapeia um sistema novo sozinha e gera o pacote Java do worker.

O dicionario NAO mora aqui: vem de caderno/aprendido/dicionario.json, via
dicionario_vivo.py. Isso e' o que separa "alguem ensinou editando codigo" de
"a MIA sabe" — um nome de coluna novo entra por resposta do usuario e fica
gravado no caderno, sem ninguem mexer neste arquivo.

Uso:
  mapear_sistema_novo.py <job_id> <sistema> [entidades separadas por virgula]

O 3o argumento atende o usuario que muda de ideia no meio: "nao precisa de
cliente" ou "agora tambem quero fornecedor". Regenerar so' a entidade pedida
nao encosta nos steps que ja existem.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "agent"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import caderno  # noqa: E402
from dicionario_vivo import carregar as carregar_dicionario  # noqa: E402
from infrastructure.database.firebird_adapter import FirebirdAdapter  # noqa: E402

WORKER_SRC = Path(
    r"C:\PROJETOS\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java\src"
    r"\br\com\lcsistemas\syspdv"
)

CONFIANCA_ALTA = 0.8

# Tudo daqui vem do CADERNO, nao do codigo.
_DIC = carregar_dicionario()
SINONIMOS: dict[str, dict[str, list[str]]] = _DIC["sinonimos"]
PISTAS_TABELA: dict[str, list[str]] = _DIC["pistas_tabela"]
NAO_E_CADASTRO = tuple(_DIC["nao_e_cadastro"])
COLUNA_TOKEN_INUTIL = set(_DIC["token_inutil"])
GENERICOS = set(_DIC["genericos"])
DESTINO = {ent: sorted(campos) for ent, campos in SINONIMOS.items()}


def normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def tokens(norm: str) -> list[str]:
    return [p for p in re.split(r"_+", re.sub(r"\d+$", "", norm)) if p]


def entidades_da_tabela(nome: str) -> list[str]:
    """TODAS as entidades que a tabela pode atender, nao so' a primeira.

    Sistema legado guarda cliente e fornecedor na MESMA tabela (ENTIDADE no
    PAIVA, igual ao MODERNIZA). Devolver so' a primeira fazia 'cliente'
    reivindicar ENTIDADE e 'fornecedor' nunca ser avaliado ali — o usuario
    pedia fornecedor e recebia uma tabela auxiliar com 2 campos.
    """
    alvo = normalizar(nome)
    if any(x in alvo for x in NAO_E_CADASTRO):
        return []
    return [
        entidade
        for entidade, pistas in PISTAS_TABELA.items()
        if any(p in alvo for p in pistas)
    ]


def mapear_colunas(entidade: str, colunas: list[str]) -> dict[str, dict[str, Any]]:
    mapa = SINONIMOS[entidade]
    usados: set[str] = set()
    saida: dict[str, dict[str, Any]] = {}

    for coluna in colunas:
        norm = normalizar(coluna)

        destino = next((d for d, alt in mapa.items() if norm == d or norm in alt), None)
        if destino:
            confianca, motivo = 1.0, "nome bate com o dicionario"
        else:
            # Nome composto: casa por token. Token que so' repete a entidade da
            # tabela nao vale — LOCAL_PRODUTO e' prateleira, nao nome.
            proibidos = COLUNA_TOKEN_INUTIL | GENERICOS
            especificos = [
                d
                for tk in tokens(norm)
                if tk not in proibidos
                for d, alt in mapa.items()
                if tk == d or tk in alt
            ]
            if especificos:
                destino, confianca = especificos[0], 0.85
                motivo = f"token de '{norm}' aponta para '{destino}'"
            else:
                destino, confianca, motivo = None, 0.0, "nenhum sinonimo bateu"

        # Um campo do LC recebe uma coluna so'. A segunda vira pergunta.
        if destino and destino in usados:
            saida[coluna] = {
                "destino": None,
                "confianca": 0.4,
                "motivo": f"'{destino}' ja foi preenchido por outra coluna",
            }
            continue
        if destino:
            usados.add(destino)
        saida[coluna] = {"destino": destino, "confianca": confianca, "motivo": motivo}
    return saida


JAVA_STEP = '''package br.com.lcsistemas.syspdv.{sistema}.step;

import br.com.lcsistemas.syspdv.step.*;
import br.com.lcsistemas.syspdv.core.MigracaoContext;
import br.com.lcsistemas.syspdv.core.MigracaoException;
import java.sql.*;

/**
 * GERADO AUTOMATICAMENTE pela MIA a partir do schema de {SISTEMA}.
 *
 * Origem: {tabela_origem}
 * Mapeamento aplicado (origem -> destino):
{comentario_mapa}
 *
 * REVISE ANTES DE USAR EM PRODUCAO: a MIA acerta o nome do campo, mas nao
 * conhece regra de negocio da origem (registro logicamente excluido,
 * multiempresa, moeda com fator de conversao).
 */
public class {Classe} extends StepBase {{

    @Override public String getNome() {{ return "{Nome}"; }}

    @Override
    public void execute(MigracaoContext ctx) throws MigracaoException {{
        Connection fb = ctx.getOrigemConn();
        Connection my = ctx.getDestinoConn();

        exec(my, "DELETE FROM lc_sistemas.{tabela_destino} WHERE id > {preserva}");
        execIgnore(my, "ALTER TABLE lc_sistemas.{tabela_destino} AUTO_INCREMENT = {proximo}",
                   "reset AI {tabela_destino}");

        int ins = 0, err = 0;
        Statement st = null; ResultSet rs = null; PreparedStatement pst = null;
        try {{
            st = fb.createStatement();
            rs = st.executeQuery(
{select}
            );

            pst = my.prepareStatement(
                "INSERT INTO lc_sistemas.{tabela_destino} ({colunas_destino}) " +
                "VALUES ({placeholders})");

            while (rs.next()) {{
                try {{
{atribuicoes}
                    pst.executeUpdate();
                    ins++;
                }} catch (SQLException e) {{
                    err++;
                    LOG.warning("[{Classe}] linha ignorada: " + e.getMessage());
                    guardarAmostraErro(ctx, "{tabela_destino}: " + e.getMessage());
                }}
                if ((ins + err) % 200 == 0) {{ try {{ my.commit(); }} catch (SQLException ex) {{}} }}
            }}
            my.commit();
        }} catch (SQLException e) {{
            throw new MigracaoException(getNome(), "Erro lendo {tabela_origem}: " + e.getMessage(), e);
        }} finally {{
            close(rs); close(st); close(pst);
        }}

        contarInseridos(ctx, ins);
        contarErros(ctx, err);
    }}

    @Override public void rollback(MigracaoContext ctx) {{
        execIgnore(ctx.getDestinoConn(),
                   "DELETE FROM lc_sistemas.{tabela_destino} WHERE id > {preserva}",
                   "rollback {Classe}");
    }}
}}
'''


def gerar_java(sistema: str, entidade: str, tabela: str, mapa: dict) -> str:
    aceitos = {
        col: info["destino"]
        for col, info in mapa.items()
        if info["destino"] and info["confianca"] >= CONFIANCA_ALTA
    }
    colunas = list(aceitos)

    # CAST para OCTETS: texto legado em Firebird estoura transliteracao sem isso.
    linhas = [
        f'                "CAST({c} AS VARCHAR(255) CHARACTER SET OCTETS) AS {c}, " +'
        for c in colunas[:-1]
    ]
    linhas.append(
        f'                "CAST({colunas[-1]} AS VARCHAR(255) CHARACTER SET OCTETS) '
        f'AS {colunas[-1]} " +'
    )
    linhas.append(f'                "FROM {tabela}"')

    destinos = [aceitos[c] for c in colunas]
    atribuicoes = "\n".join(
        f'                    pst.setString({i}, octets(rs, "{c}"));'
        for i, c in enumerate(colunas, 1)
    )
    comentario = "\n".join(f" *   {c:22} -> {aceitos[c]}" for c in colunas)

    # cliente 1 e 2 sao CLIENTE FINAL e SAIDAS, do proprio LC: nunca apagar.
    preserva = 2 if entidade == "cliente" else 0

    return JAVA_STEP.format(
        sistema=sistema,
        SISTEMA=sistema.upper(),
        Classe=f"{sistema.capitalize()}{entidade.capitalize()}Step",
        Nome=f"{entidade.capitalize()}Step",
        tabela_origem=tabela,
        tabela_destino=entidade,
        preserva=preserva,
        proximo=preserva + 1,
        select="\n".join(linhas),
        colunas_destino=", ".join(f"`{d}`" for d in destinos),
        placeholders=", ".join("?" for _ in destinos),
        atribuicoes=atribuicoes,
        comentario_mapa=comentario,
    )


def main() -> int:
    if len(sys.argv) < 3:
        print("uso: mapear_sistema_novo.py <job_id> <sistema> [entidades]")
        return 2

    job_id, sistema = sys.argv[1], normalizar(sys.argv[2])
    escolhidas = (
        {normalizar(e) for e in sys.argv[3].split(",")} if len(sys.argv) > 3 else None
    )

    candidatos = list((RAIZ / "agent" / "uploads").glob(f"{job_id}.*"))
    if not candidatos:
        print(f"banco do job {job_id} nao encontrado")
        return 1

    adapter = FirebirdAdapter(candidatos[0])
    adapter.connect()
    print(f"conexao: {[t['resultado'] for t in adapter.tentativas]}")
    if escolhidas:
        print(f"entidades pedidas: {sorted(escolhidas)}")

    destino_pkg = WORKER_SRC / sistema / "step"
    destino_pkg.mkdir(parents=True, exist_ok=True)

    # Varias tabelas batem na mesma pista (PRODUTOS, GRUPO_PROD, COMPOSIPROD).
    # Fica a que mapeia MAIS campos — as outras sao auxiliares e gerariam step
    # em cima de dado errado, sobrescrevendo o arquivo bom.
    melhor: dict[str, tuple[str, list[str], dict]] = {}
    for tabela in adapter.get_tables():
        colunas_cache: list[str] | None = None
        for entidade in entidades_da_tabela(tabela):
            if escolhidas and entidade not in escolhidas:
                continue
            if colunas_cache is None:
                colunas_cache = [
                    c.get("nome", c) if isinstance(c, dict) else c
                    for c in adapter.get_columns(tabela)
                ]
            mapa = mapear_colunas(entidade, colunas_cache)
            aceitos = {
                c: i for c, i in mapa.items()
                if i["destino"] and i["confianca"] >= CONFIANCA_ALTA
            }
            if not aceitos:
                continue
            atual = melhor.get(entidade)
            if atual is None or len(aceitos) > len(
                {c: i for c, i in atual[2].items()
                 if i["destino"] and i["confianca"] >= CONFIANCA_ALTA}
            ):
                melhor[entidade] = (tabela, colunas_cache, mapa)

    perguntas: list[dict[str, Any]] = []
    gerados: list[str] = []
    resumo: dict[str, Any] = {}

    for entidade, (tabela, colunas, mapa) in melhor.items():
        aceitos = {
            c: i for c, i in mapa.items()
            if i["destino"] and i["confianca"] >= CONFIANCA_ALTA
        }
        # Sem o campo obrigatorio, o step migraria zero linha em silencio.
        if "nome" not in {i["destino"] for i in aceitos.values()}:
            perguntas.append({
                "tabela": tabela,
                "entidade": entidade,
                "pergunta": (
                    f"Nenhuma coluna de '{tabela}' virou o campo obrigatorio 'nome'. "
                    "Qual delas e' o nome?"
                ),
                "colunas_candidatas": [c for c in colunas if not mapa[c]["destino"]][:8],
            })
            continue

        arquivo = destino_pkg / f"{sistema.capitalize()}{entidade.capitalize()}Step.java"
        arquivo.write_text(gerar_java(sistema, entidade, tabela, mapa), encoding="utf-8")
        gerados.append(arquivo.name)

        faltando = [c for c, i in mapa.items() if not i["destino"]]
        vazios = sorted(set(DESTINO[entidade]) - {i["destino"] for i in aceitos.values()})
        resumo[tabela] = {
            "entidade": entidade,
            "mapeados": {c: i["destino"] for c, i in aceitos.items()},
            "campos_do_lc_sem_origem": vazios,
        }
        # Perguntar por CAMPO DO LC sem origem, nao por coluna sem destino:
        # tabela legada tem 95-100 colunas e a direcao errada gerou 176
        # perguntas que ninguem responde. Assim sao poucas e cada uma tem
        # consequencia clara: aquele campo vai vazio no destino.
        for campo in vazios:
            candidatas = [
                c for c in faltando if any(tk in normalizar(c) for tk in tokens(campo))
            ] or faltando[:6]
            perguntas.append({
                "tabela": tabela,
                "entidade": entidade,
                "campo_do_lc": campo,
                "pergunta": (
                    f"O campo '{campo}' do LC ficou sem origem em {tabela}. "
                    "Qual coluna serve? (ou deixo vazio)"
                ),
                "colunas_candidatas": candidatas[:6],
            })

    saida = {
        "sistema": sistema,
        "entidades_pedidas": sorted(escolhidas) if escolhidas else "todas",
        "arquivos_gerados": gerados,
        "mapeamento": resumo,
        "perguntas_para_o_usuario": perguntas,
    }
    (Path(__file__).resolve().parent / f"mapeamento_{sistema}.json").write_text(
        json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    caderno.anotar(
        tipo="sistema_mapeado_pela_mia",
        sistema=sistema,
        fonte="mapear_sistema_novo",
        texto=(
            f"{sistema.upper()}: gerados {len(gerados)} step(s) Java "
            f"({', '.join(gerados) or 'nenhum'}) com {len(perguntas)} duvida(s) "
            "para o usuario. Steps gerados precisam de revisao: a MIA acerta o "
            "campo, nao a regra de negocio da origem."
        ),
    )

    print(f"\nsteps gerados: {len(gerados)} {gerados}")
    for tabela, dados in resumo.items():
        print(f"\n{tabela} -> {dados['entidade']}")
        print(f"  mapeados: {dados['mapeados']}")
        print(f"  campos do LC sem origem: {dados['campos_do_lc_sem_origem']}")
    print(f"\nperguntas: {len(perguntas)}")
    for p in perguntas[:6]:
        print(f"  - {p['pergunta'][:100]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
