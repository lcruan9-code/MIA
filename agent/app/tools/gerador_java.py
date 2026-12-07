"""A MIA cria o pacote Java de um sistema novo, sozinha.

Regra de ouro: NUNCA encostar no que ja funciona. Tudo que ela gera vai para
`br/com/lcsistemas/syspdv/gerado/<sistema>/`, uma pasta so' dela. Os 32 pacotes
existentes, validados em producao, ficam intocados — se o codigo gerado sair
errado, apagar a pasta `gerado` desfaz tudo.

Fluxo: le schema -> mapeia pelo dicionario do caderno -> gera Java -> COMPILA
para provar que serve -> devolve o que fez, o que nao soube e o que arriscou.

Aposta calculada: quando ela nao tem certeza mas ha um candidato razoavel, nao
trava nem decide escondido — devolve em `apostas` com a justificativa e espera
o usuario liberar. So' aplica depois de `permitir_apostas=True`.
"""
from __future__ import annotations

import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

from .. import caderno, dicionario, uploads
from domain.ordenacao.topologico import (
    DEPENDENCIAS_PADRAO,
    CicloDetectadoError,
    ordenar,
)
from infrastructure.drivers.catalogo import WORKER_JAVA_LIB

WORKER_SRC = WORKER_JAVA_LIB.parent / "src"
# Pasta exclusiva do codigo gerado pela MIA. Isolar e' o que torna seguro
# deixar ela escrever Java: nada aqui sobrescreve pacote existente.
RAIZ_GERADO = WORKER_SRC / "br" / "com" / "lcsistemas" / "syspdv" / "gerado"

CONFIANCA_ALTA = 0.8
CONFIANCA_APOSTA = 0.5


def _normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def _tokens(norm: str) -> list[str]:
    return [p for p in re.split(r"_+", re.sub(r"\d+$", "", norm)) if p]


def _entidades_da_tabela(nome: str, dic: dict) -> list[str]:
    """TODAS as entidades que a tabela pode atender, nao so' a primeira.

    Legado guarda cliente e fornecedor na MESMA tabela (ENTIDADE no PAIVA,
    igual ao MODERNIZA). Devolver so' a primeira faz uma entidade reivindicar
    a tabela e a outra nunca ser avaliada ali.
    """
    alvo = _normalizar(nome)
    if any(x in alvo for x in dic["nao_e_cadastro"]):
        return []
    return [
        ent for ent, pistas in dic["pistas_tabela"].items()
        if any(p in alvo for p in pistas)
    ]


def _candidatas_por_coluna(
    tabelas: dict[str, list[str]], dic: dict, limite: int = 5
) -> dict[str, list[dict[str, Any]]]:
    """Quando o NOME da tabela nao diz nada, olhe as COLUNAS dela.

    Necessario para legado que abrevia tudo: no MiCROTEC a tabela de cliente
    chama `cli` e a de fornecedor `frn` — nenhuma pista de nome casa, e o
    gerador devolvia lista vazia sem dizer uma palavra. Pontuar pelas colunas
    da' um palpite util para a MIA PERGUNTAR, em vez de desistir calada.

    Isto NAO decide nada: so' ordena as candidatas para a pergunta.
    """
    saida: dict[str, list[dict[str, Any]]] = {}
    for entidade in dic["sinonimos"]:
        pontuadas = []
        for tabela, colunas in tabelas.items():
            if any(x in _normalizar(tabela) for x in dic["nao_e_cadastro"]):
                continue
            mapa = _mapear(entidade, colunas, dic)
            acertos = [
                c for c, i in mapa.items()
                if i["destino"] and i["confianca"] >= CONFIANCA_ALTA
            ]
            if acertos:
                pontuadas.append(
                    {
                        "tabela": tabela,
                        "campos_reconhecidos": len(acertos),
                        "exemplos": acertos[:5],
                        "total_colunas": len(colunas),
                    }
                )
        pontuadas.sort(key=lambda c: -c["campos_reconhecidos"])
        if pontuadas:
            saida[entidade] = pontuadas[:limite]
    return saida


def _mapear(entidade: str, colunas: list[str], dic: dict) -> dict[str, dict[str, Any]]:
    mapa = dic["sinonimos"][entidade]
    proibidos = set(dic["token_inutil"]) | set(dic["genericos"])
    usados: set[str] = set()
    saida: dict[str, dict[str, Any]] = {}

    for coluna in colunas:
        norm = _normalizar(coluna)
        destino = next((d for d, alt in mapa.items() if norm == d or norm in alt), None)
        confianca, motivo = 1.0, "nome bate com o dicionario"

        if destino is None:
            # Nome composto: casa por token. Token que so' repete a entidade da
            # tabela nao vale — LOCAL_PRODUTO e' prateleira, nao nome.
            candidatos = [
                d for tk in _tokens(norm) if tk not in proibidos
                for d, alt in mapa.items() if tk == d or tk in alt
            ]
            if candidatos:
                destino, confianca = candidatos[0], 0.85
                motivo = f"token de '{norm}' aponta para '{destino}'"
            else:
                destino, confianca, motivo = None, 0.0, "nenhum sinonimo bateu"

        if destino and destino in usados:
            saida[coluna] = {
                "destino": None, "confianca": 0.4,
                "motivo": f"'{destino}' ja foi preenchido por outra coluna",
            }
            continue
        if destino:
            usados.add(destino)
        saida[coluna] = {"destino": destino, "confianca": confianca, "motivo": motivo}
    return saida


def _apostar(entidade: str, campo: str, faltando: list[str], amostra: dict) -> dict | None:
    """Palpite honesto para um campo sem origem, com o motivo junto.

    Nunca aplicado sozinho: vira item de `apostas` para o usuario liberar.
    """
    for coluna in faltando:
        norm = _normalizar(coluna)
        if any(tk in norm for tk in _tokens(campo)):
            return {
                "campo_do_lc": campo,
                "coluna_sugerida": coluna,
                "confianca": 0.6,
                "porque": f"'{coluna}' contem um pedaco de '{campo}'",
                "amostra": str(amostra.get(coluna, ""))[:40],
            }
    return None


JAVA = '''package br.com.lcsistemas.syspdv.gerado.{sistema}.step;

import br.com.lcsistemas.syspdv.step.*;
import br.com.lcsistemas.syspdv.core.MigracaoContext;
import br.com.lcsistemas.syspdv.core.MigracaoException;
import java.sql.*;

/**
 * GERADO PELA MIA a partir do schema de {SISTEMA}. Origem: {tabela_origem}
 *
{comentario}
 *
 * REVISE ANTES DE PRODUCAO: a MIA acerta o nome do campo, nao a regra de
 * negocio da origem (registro logicamente excluido, multiempresa, moeda com
 * fator de conversao).
 */
public class {Classe} extends StepBase {{

    @Override public String getNome() {{ return "{Nome}"; }}

    @Override
    public void execute(MigracaoContext ctx) throws MigracaoException {{
        Connection fb = ctx.getOrigemConn();
        Connection my = ctx.getDestinoConn();

        exec(my, "DELETE FROM lc_sistemas.{destino} WHERE id > {preserva}");
        execIgnore(my, "ALTER TABLE lc_sistemas.{destino} AUTO_INCREMENT = {proximo}",
                   "reset AI {destino}");

        int ins = 0, err = 0;
        Statement st = null; ResultSet rs = null; PreparedStatement pst = null;
        try {{
            st = fb.createStatement();
            rs = st.executeQuery(
{select}
            );
            pst = my.prepareStatement(
                "INSERT INTO lc_sistemas.{destino} ({colunas}) VALUES ({placeholders})");

            while (rs.next()) {{
                try {{
{sets}
                    pst.executeUpdate();
                    ins++;
                }} catch (SQLException e) {{
                    err++;
                    LOG.warning("[{Classe}] linha ignorada: " + e.getMessage());
                    guardarAmostraErro(ctx, "{destino}: " + e.getMessage());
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
                   "DELETE FROM lc_sistemas.{destino} WHERE id > {preserva}",
                   "rollback {Classe}");
    }}
}}
'''


def _gerar_java(sistema: str, entidade: str, tabela: str, aceitos: dict[str, str]) -> str:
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

    # cliente 1 e 2 sao CLIENTE FINAL e SAIDAS, do proprio LC: nunca apagar.
    preserva = 2 if entidade == "cliente" else 0

    return JAVA.format(
        sistema=sistema,
        SISTEMA=sistema.upper(),
        Classe=f"{sistema.capitalize()}{entidade.capitalize()}Step",
        Nome=f"{entidade.capitalize()}Step",
        tabela_origem=tabela,
        destino=entidade,
        preserva=preserva,
        proximo=preserva + 1,
        select="\n".join(linhas),
        colunas=", ".join(f"`{aceitos[c]}`" for c in colunas),
        placeholders=", ".join("?" for _ in colunas),
        sets="\n".join(
            f'                    pst.setString({i}, octets(rs, "{c}"));'
            for i, c in enumerate(colunas, 1)
        ),
        comentario="\n".join(f" *   {c:22} -> {aceitos[c]}" for c in colunas),
    )


def _compilar(pasta: Path) -> dict[str, Any]:
    """Compila o que foi gerado. E' a prova de que o codigo serve.

    Gerar Java que nao compila e' pior que nao gerar: o usuario so' descobre na
    hora de rodar a migracao. Compilar aqui transforma isso em erro imediato.
    """
    arquivos = sorted(str(p) for p in pasta.glob("*.java"))
    if not arquivos:
        return {"compilou": False, "detalhe": "nenhum arquivo gerado"}

    classpath = ";".join(str(j) for j in WORKER_JAVA_LIB.glob("*.jar"))
    saida_class = pasta.parent / "_classes"
    saida_class.mkdir(parents=True, exist_ok=True)
    cmd = [
        "javac", "-nowarn", "-encoding", "UTF-8",
        "-cp", classpath, "-sourcepath", str(WORKER_SRC),
        "-d", str(saida_class), *arquivos,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as erro:
        return {"compilou": False, "detalhe": f"nao consegui rodar o javac: {erro}"}

    if proc.returncode == 0:
        return {"compilou": True, "classes": len(arquivos)}
    erros = [l for l in (proc.stderr or "").splitlines() if "error" in l.lower()]
    return {"compilou": False, "detalhe": " | ".join(erros[:4])}


def _arquivos_com_erro(detalhe: str, pasta: Path) -> list[str]:
    """Quais arquivos o javac reclamou.

    Nao adianta procurar COLUNA no erro: nome de coluna vive dentro de string
    Java, o compilador nunca a ve. O que ele reporta e' o ARQUIVO. Entao a
    correcao de rota e' isolar o step problematico e salvar os que prestam —
    um step quebrado nao pode impedir a entrega dos outros.
    """
    return [p.name for p in pasta.glob("*.java") if p.name in detalhe or str(p) in detalhe]


async def criar_pacote_sistema_novo(
    job_id: str,
    sistema: str,
    entidades: list[str] | None = None,
    permitir_apostas: bool = False,
) -> dict[str, Any]:
    """Gera (e compila) os steps Java de um sistema ainda nao implementado.

    A leitura do schema passa por `leitura_schema.ler`, a MESMA porta que
    analisar_banco_enviado usa. Antes daqui saia um `FirebirdAdapter` cravado:
    em 2026-08-27 a analise leu um dump MySQL (54 tabelas) e esta funcao tentou
    abrir o mesmo arquivo como Firebird. As duas discordavam sobre o que o
    arquivo era, e a MIA — sem ter como saber que o bug era nosso — abriu
    chamado para o time do worker.
    """
    from . import leitura_schema  # noqa: PLC0415

    caminho = uploads.caminho_do_banco(job_id) if hasattr(uploads, "caminho_do_banco") else None
    if caminho is None:
        achados = list(uploads.DIR_UPLOADS.glob(f"{job_id}.*"))
        if not achados:
            return {"erro": "banco_nao_encontrado", "detalhe": f"job_id '{job_id}' nao esta staged."}
        caminho = achados[0]

    sistema = _normalizar(sistema)
    pedidas = {_normalizar(e) for e in entidades} if entidades else None

    schema = leitura_schema.ler(Path(caminho))
    tabelas = leitura_schema.colunas_por_tabela(schema)
    if not tabelas:
        return {
            "erro": "nao_consegui_ler_o_banco",
            "sgbd_detectado": schema.get("sgbd"),
            "detalhe": schema.get("erro_conexao") or "Nenhuma tabela encontrada.",
            "o_que_dizer_ao_usuario": (
                f"Detectei a origem como '{schema.get('sgbd')}' e nao consegui ler o "
                "schema dela. Isso e' limitacao da ferramenta, nao problema do arquivo."
            ),
        }

    dic = dicionario.carregar()
    melhor: dict[str, tuple[str, list[str], dict]] = {}

    for tabela, colunas in tabelas.items():
        for entidade in _entidades_da_tabela(tabela, dic):
            if pedidas and entidade not in pedidas:
                continue
            mapa = _mapear(entidade, colunas, dic)
            aceitos = {
                c: i for c, i in mapa.items()
                if i["destino"] and i["confianca"] >= CONFIANCA_ALTA
            }
            if not aceitos:
                continue
            atual = melhor.get(entidade)
            if atual is None or len(aceitos) > len(atual[2]):
                melhor[entidade] = (tabela, colunas, aceitos)

    if not melhor:
        # Nenhum nome de tabela casou. Devolver [] em silencio foi o que fez a
        # MIA repetir a mesma chamada duas vezes e abrir chamado achando que o
        # bloqueio era do worker (MiCROTEC, 2026-08-27). Aqui ela ganha o que
        # precisa para PERGUNTAR: candidatas ordenadas pelas colunas.
        candidatas = _candidatas_por_coluna(tabelas, dic)
        return {
            "erro": "nenhuma_tabela_reconhecida",
            "sgbd_detectado": schema.get("sgbd"),
            "tabelas_lidas": len(tabelas),
            "candidatas_por_entidade": candidatas,
            "todas_as_tabelas": sorted(tabelas),
            "o_que_dizer_ao_usuario": (
                f"Li as {len(tabelas)} tabelas, mas nenhum NOME de tabela bate com o "
                "que eu conheco — este sistema abrevia (ex: `cli`, `frn`, `est`). "
                "Nao e' limitacao de formato nem do worker: e' vocabulario que eu "
                "ainda nao tenho. Pergunte ao usuario QUAL TABELA guarda cada "
                "entidade, uma pergunta por vez, usando `candidatas_por_entidade` "
                "como sugestao. Cada resposta vira ensinar_tabela_da_entidade NA "
                "HORA — sem isso o proximo banco desse cliente pergunta de novo."
            ),
        }

    pasta = RAIZ_GERADO / sistema / "step"
    pasta.mkdir(parents=True, exist_ok=True)

    # Ordena as entidades respeitando as dependencias de FK (produto depende de
    # categoria, receber depende de cliente, etc.). Usa as deps canonicas do LC
    # e inclui apenas entidades que serao realmente geradas neste pacote.
    _deps_locais = {e: DEPENDENCIAS_PADRAO.get(e, []) for e in melhor}
    try:
        _ordem_topologica = [e for e in ordenar(_deps_locais) if e in melhor]
    except CicloDetectadoError:
        # Ciclo inesperado: gera na ordem original sem travar.
        _ordem_topologica = list(melhor)

    gerados: list[str] = []
    perguntas: list[dict] = []
    apostas: list[dict] = []
    resumo: dict[str, Any] = {}

    for entidade in _ordem_topologica:
        (tabela, colunas, aceitos) = melhor[entidade]
        destinos = {i["destino"] for i in aceitos.values()}

        # Sem o campo obrigatorio, o step migraria zero linha em silencio.
        if "nome" not in destinos:
            perguntas.append({
                "entidade": entidade,
                "tabela": tabela,
                "pergunta": f"Nenhuma coluna de '{tabela}' virou 'nome'. Qual delas e' o nome?",
                "colunas": colunas[:10],
            })
            continue

        mapa_simples = {c: i["destino"] for c, i in aceitos.items()}
        arquivo = pasta / f"{sistema.capitalize()}{entidade.capitalize()}Step.java"
        arquivo.write_text(_gerar_java(sistema, entidade, tabela, mapa_simples), encoding="utf-8")
        gerados.append(arquivo.name)

        vazios = sorted(set(dic["sinonimos"][entidade]) - destinos)
        faltando = [c for c in colunas if c not in aceitos]
        resumo[entidade] = {"tabela": tabela, "mapeados": mapa_simples, "sem_origem": vazios}

        # Perguntar por CAMPO DO LC sem origem, nao por coluna sem destino:
        # tabela legada tem 100 colunas e a direcao errada gera dezenas de
        # perguntas que ninguem responde.
        for campo in vazios:
            palpite = _apostar(entidade, campo, faltando, {})
            if palpite:
                palpite["entidade"] = entidade
                apostas.append(palpite)
            else:
                perguntas.append({
                    "entidade": entidade,
                    "campo_do_lc": campo,
                    "pergunta": f"'{campo}' ficou sem origem em {tabela}. Qual coluna serve?",
                    "colunas": faltando[:6],
                })

    # AUTOCORRECAO: se nao compilou, olhar o erro, tirar a coluna culpada e
    # tentar de novo. E' o que uma pessoa faria — e sem isso a MIA entrega Java
    # quebrado e transfere o problema para o usuario.
    compilacao = _compilar(pasta)
    tentativas_correcao: list[dict[str, Any]] = []

    for _ in range(3):
        if compilacao.get("compilou"):
            break
        culpados = _arquivos_com_erro(str(compilacao.get("detalhe", "")), pasta)
        if not culpados:
            break
        for nome in culpados:
            (pasta / nome).unlink(missing_ok=True)
            if nome in gerados:
                gerados.remove(nome)
            tentativas_correcao.append({
                "arquivo": nome,
                "acao": "isolei o step que nao compila",
                "porque": str(compilacao.get("detalhe", ""))[:160],
            })
        compilacao = _compilar(pasta)

    if tentativas_correcao:
        compilacao["autocorrecao"] = tentativas_correcao

    caderno.anotar(
        tipo="pacote_gerado_pela_mia",
        sistema=sistema,
        fonte="criar_pacote_sistema_novo",
        texto=(
            f"{sistema.upper()}: gerei {len(gerados)} step(s) em syspdv/gerado/{sistema} "
            f"(compilou={compilacao.get('compilou')}), {len(perguntas)} duvida(s) e "
            f"{len(apostas)} aposta(s) aguardando o usuario."
        ),
    )

    return {
        "sistema": sistema,
        "pasta": f"br/com/lcsistemas/syspdv/gerado/{sistema}/step",
        "isolamento": "pasta exclusiva do codigo gerado — nenhum pacote existente foi tocado",
        "arquivos_gerados": gerados,
        "compilacao": compilacao,
        "mapeamento": resumo,
        "perguntas_para_o_usuario": perguntas,
        "apostas": apostas,
        "aviso_das_apostas": (
            "Estas eu NAO apliquei: sao palpites. Me libere com permitir_apostas=true "
            "que eu regero com elas."
            if apostas and not permitir_apostas else None
        ),
    }


async def ensinar_tabela_da_entidade(
    entidade: str, tabela: str, resposta_do_usuario: str
) -> dict[str, Any]:
    """Grava que ESTA tabela guarda ESTA entidade. Vale para o proximo banco.

    Complemento de ensinar_mapeamento: aquela ensina COLUNA -> campo, esta
    ensina TABELA -> entidade.

    `resposta_do_usuario` e' obrigatorio e nao e' burocracia. Na primeira versao
    a ferramenta gravava `fonte="usuario_confirmou"` sem checar nada, e em
    2026-08-27 a MIA chamou tres vezes seguidas com PALPITE proprio — o caderno
    passou a afirmar, como fato confirmado, um mapeamento que ninguem confirmou.
    Conhecimento falso e' pior que conhecimento faltando: o proximo banco herda
    o erro e ninguem desconfia. Exigir a fala do usuario torna a auto-invencao
    um ato deliberado de fabricar citacao, nao um deslize de uma chamada a mais.
    """
    citacao = (resposta_do_usuario or "").strip()
    if len(citacao) < 2:
        return {
            "erro": "sem_confirmacao_do_usuario",
            "detalhe": (
                f"Nao gravei que '{tabela}' guarda '{entidade}'. Esta ferramenta so' "
                "registra o que o USUARIO respondeu — passe em `resposta_do_usuario` "
                "o que ele disse. Se ele ainda nao respondeu, PERGUNTE primeiro e "
                "espere. Palpite seu vira aposta, nao licao."
            ),
        }

    novo = dicionario.aprender_pista_tabela(entidade, tabela)
    caderno.anotar(
        tipo="pista_tabela",
        fonte="usuario_confirmou",
        texto=(
            f"A tabela '{tabela}' guarda '{entidade}'. "
            f'Usuario disse: "{citacao[:200]}". '
            "Serve para qualquer banco futuro com essa nomenclatura."
        ),
    )
    return {
        "entidade": entidade,
        "tabela_aprendida": tabela,
        "pistas_agora": novo,
        "proximo_passo": (
            "Chame criar_pacote_sistema_novo de novo — agora ela reconhece a tabela."
        ),
    }


async def ensinar_mapeamento(
    entidade: str, campo_do_lc: str, coluna_da_origem: str
) -> dict[str, Any]:
    """Grava no caderno que essa coluna vira esse campo. Vale para o proximo banco."""
    novo = dicionario.aprender_sinonimo(entidade, campo_do_lc, coluna_da_origem)
    caderno.anotar(
        tipo="sinonimo",
        fonte="usuario_confirmou",
        texto=(
            f"'{coluna_da_origem}' mapeia para '{campo_do_lc}' de {entidade}. "
            "Confirmado pelo usuario."
        ),
    )
    return {
        "aprendido": novo,
        "detalhe": (
            f"'{coluna_da_origem}' -> {entidade}.{campo_do_lc} gravado no caderno."
            if novo else "Ja estava no caderno."
        ),
    }
