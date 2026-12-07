"""Ferramentas de migracao a partir de BANCO de origem (.fdb/.fbk/.bak/.mdf).

A MIA esta' evoluindo de "perguntar e disparar" para "ler, identificar,
mapear e disparar". Este modulo agora tambem analisa o banco enviado:
detecta o SGBD, le o schema, identifica o sistema e propoe mapeamento —
sempre devolvendo metadado agregado, nunca linhas de cliente.

O worker ainda executa a migracao real (Steps Java), mas a MIA ja nao depende
do usuario para dizer de qual sistema o banco veio.
"""
from __future__ import annotations

import re

from typing import Any

from application.use_cases.aplicar_regras_execucao import RegrasExecucao
from domain.identificacao import classificar, identificar
from infrastructure.database import FirebirdAdapter, LeituraFirebirdErro, detectar

from .. import caderno, uploads
from . import worker

# Chaves de selecao aceitas pelo worker (`sel.contains(...)` nos adaptadores).
# Nome tecnico -> como explicar pro usuario no chat.
ENTIDADES_SELECIONAVEIS: dict[str, str] = {
    "PRODUTO": "Produtos (com NCM, CEST, categoria, unidade e tributacao)",
    "CLIENTE": "Clientes",
    "FORNECEDORES": "Fornecedores",
    "RECEBER": "Contas a receber em aberto",
    "PAGAR": "Contas a pagar em aberto",
    "NCM": "Tabela de NCM (isolada)",
    "CEST": "Tabela de CEST (isolada)",
    "CATEGORIA": "Categorias (isolada)",
    "UNIDADE": "Unidades de medida (isolada)",
    "CST": "Tabela de CST/CFOP (isolada)",
    "GRUPO_TRIBUTACAO": "Grupos de tributacao",
}

# Dependencias que o worker FORCA sozinho no buildSteps — a MIA precisa saber
# para nao prometer ao usuario algo que nao acontece.
DEPENDENCIAS_FORCADAS: dict[str, str] = {
    "RECEBER": "CLIENTE",
    "PAGAR": "FORNECEDORES",
}


class EntidadeSelecionavelInvalida(ValueError):
    """Chave de selecao que o worker nao reconhece — falha alto em vez de
    mandar uma selecao que ele ignora em silencio."""


async def listar_opcoes_de_migracao(job_id: str = "") -> dict[str, Any]:
    """O que a MIA precisa PERGUNTAR antes de migrar um banco: de qual sistema
    ele veio e quais entidades levar."""
    resposta: dict[str, Any] = {
        "sistemas_conhecidos_no_caderno": caderno.sistemas_conhecidos(),
        "entidades_selecionaveis": ENTIDADES_SELECIONAVEIS,
        "dependencias_automaticas": DEPENDENCIAS_FORCADAS,
        "instrucao": (
            "PERGUNTE ao usuario: (1) de qual sistema de origem e' este banco; "
            "(2) quais entidades ele quer migrar; (3) UF e regime tributario. "
            "So' chame iniciar_migracao_banco depois que ele responder. Se ele "
            "nao escolher entidade nenhuma, o worker migra TUDO — confirme se "
            "e' isso mesmo que ele quer antes de seguir."
        ),
    }
    if job_id:
        caminho = uploads.localizar_banco(job_id)
        resposta["arquivo_staged"] = caminho.name if caminho else None
        if caminho is None:
            resposta["aviso"] = f"Nenhum banco staged com job_id '{job_id}'."
    return resposta


_CREATE_TABLE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([A-Za-z_][\w$]*)[`\"\]]?\s*\((.*?)\)\s*(?:ENGINE|;)",
    re.I | re.S,
)
_COLUNA = re.compile(r"^\s*[`\"\[]?([A-Za-z_][\w$]*)[`\"\]]?\s+([A-Za-z]+)", re.M)
# Termos de definicao de indice/chave: nao sao coluna.
_NAO_COLUNA_INICIO = ("PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN")
# Dump de GB inteiro nao precisa ser lido todo: o schema mora no comeco.
_LIMITE_LEITURA = 4_000_000


def _candidatos_pelo_caderno(schema: dict[str, Any], limite: int = 3) -> list[dict[str, Any]]:
    """Ranqueia sistemas comparando o schema lido com as sementes do caderno.

    Complementa `identificar()`, que usa os dicionarios de mapeamento — esses
    cobrem poucos sistemas. As sementes cobrem os 32 do worker, com as tabelas
    de origem extraidas do proprio codigo.

    Score = fracao das tabelas conhecidas do sistema presentes no banco. Fracao
    e nao contagem: senao sistema com muita tabela catalogada venceria sempre.
    Medido em 19 sistemas: 1o lugar certo em 79%, top 3 em 100% — por isso a
    MIA deve mostrar os 3 e pedir confirmacao, nunca cravar o primeiro.
    """
    do_banco = {str(t.get("nome", "")).lower() for t in schema.get("tabelas", [])}
    if not do_banco:
        return []

    placar = []
    for nome in caderno.sistemas_conhecidos():
        semente = caderno.ler_semente(nome) or {}
        conhecidas = {str(x).lower() for x in semente.get("tabelas_de_origem_conhecidas", [])}
        if not conhecidas:
            continue
        acertos = conhecidas & do_banco
        if not acertos:
            continue
        placar.append({
            "sistema": nome,
            "score": round(len(acertos) / len(conhecidas), 3),
            "tabelas_que_bateram": sorted(acertos)[:8],
            "sgbd": (semente.get("origem") or {}).get("sgbd"),
        })
    placar.sort(key=lambda c: -c["score"])
    return placar[:limite]


def _tabelas_de_dump(caminho: Path) -> list[dict[str, Any]]:
    """Extrai tabelas e colunas de um dump .sql sem restaurar nada."""
    try:
        texto = caminho.read_text(encoding="utf-8", errors="ignore")[:_LIMITE_LEITURA]
    except OSError:
        return []

    tabelas: list[dict[str, Any]] = []
    for achado in _CREATE_TABLE.finditer(texto):
        colunas = [
            {"nome": m.group(1), "tipo": m.group(2).upper()}
            for linha in achado.group(2).split(",")
            for m in [_COLUNA.match(linha)]
            if m and not linha.strip().upper().startswith(_NAO_COLUNA_INICIO)
        ]
        tabelas.append(
            {
                "nome": achado.group(1),
                "colunas": colunas,
                "total_linhas": "desconhecido",
            }
        )
    return tabelas


async def analisar_banco_enviado(job_id: str) -> dict[str, Any]:
    """A MIA le o banco staged por conta propria: detecta SGBD, le schema,
    identifica o sistema e propoe mapeamento.

    Nunca devolve linhas de cliente — so' metadados agregados (lista de
    tabelas, sistema candidato, score, mapeamento proposto).
    """
    caminho = uploads.localizar_banco(job_id)
    if caminho is None:
        return {
            "erro": "banco_nao_encontrado",
            "detalhe": f"Nenhum banco staged com job_id '{job_id}'.",
        }

    # Mesma porta que criar_pacote_sistema_novo usa. Duas ferramentas que leem
    # o mesmo arquivo nao podem discordar sobre o que ele e' — foi assim que um
    # dump MySQL virou tentativa de conexao Firebird em 2026-08-27.
    from . import leitura_schema  # noqa: PLC0415

    info = detectar(caminho)
    schema: dict[str, Any] = leitura_schema.ler(caminho)

    candidatos = identificar(schema)
    pelo_caderno = _candidatos_pelo_caderno(schema)
    melhor = candidatos[0] if candidatos else None

    resposta: dict[str, Any] = {
        "candidatos_pelo_caderno": pelo_caderno,
        "arquivo": caminho.name,
        "sgbd_detectado": {
            "sgbd": info.sgbd,
            "versao": info.versao,
            "confianca": info.confianca,
            "detalhe": info.detalhe,
        },
        "schema_lido": schema,
        "sistemas_conhecidos_no_caderno": caderno.sistemas_conhecidos(),
    }

    if melhor:
        resposta["sistema_candidato"] = {
            "sistema": melhor.sistema,
            "nome_completo": melhor.nome_completo,
            "score": melhor.score,
            "classificacao": classificar(melhor.score),
            "tabelas_encontradas": melhor.tabelas_encontradas,
            "tabelas_faltando": melhor.tabelas_faltando,
            "justificativa": melhor.justificativa,
        }
        resposta["outros_candidatos"] = [
            {
                "sistema": c.sistema,
                "score": c.score,
                "classificacao": classificar(c.score),
            }
            for c in candidatos[1:3]
        ]
        resposta["instrucao"] = (
            "Se classificacao for 'auto_aceito', pode usar este sistema em "
            "iniciar_migracao_banco sem perguntar. Se for 'revisao_humana', "
            "confirme com o usuario. Se for 'desconhecido', pergunte e anote "
            "a resposta para aprendizado futuro."
        )
    else:
        resposta["sistema_candidato"] = None
        resposta["instrucao"] = (
            "Nenhum sistema conhecido casou com este schema. Pergunte ao usuario "
            "qual sistema e' e registre no caderno."
        )

    return resposta


async def iniciar_migracao_banco(
    job_id: str,
    sistema: str,
    uf: str,
    entidades: list[str] | None = None,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    pg_versao: str = "",
    regras_execucao: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Dispara a migracao do banco staged, com o sistema e as entidades que o
    usuario CONFIRMOU (ou que a MIA identificou sozinha).

    `entidades`: lista de chaves de ENTIDADES_SELECIONAVEIS. Vazia = migra
    tudo (comportamento do worker) — so' passe vazio se o usuario confirmou
    que quer tudo.

    `pg_versao`: so' para origem PostgreSQL (.backup/.dump). O worker sobe um
    container Docker para rodar o pg_restore; se a imagem for mais velha que o
    dump, o restore falha com "unsupported version in file header". Pergunte ao
    usuario e passe aqui.

    `regras_execucao`: dict opcional de regras adaptativas. Para migracao de
    banco, as regras ainda sao validadas e registradas como metadado; a
    aplicacao completa dos dados exige exportar os registros transformados,
    o que sera' feito em iteracao futura.
    """
    # Valida regras o mais cedo possivel — evita descobrir expressao invalida
    # depois de gastar uma chamada de migracao real.
    if regras_execucao:
        try:
            RegrasExecucao.a_partir_de_dict(regras_execucao)
        except Exception as erro:
            return {"erro": "regras_execucao_invalidas", "detalhe": str(erro)}
    selecionadas = [e.strip().upper() for e in (entidades or []) if e and e.strip()]
    invalidas = sorted(set(selecionadas) - set(ENTIDADES_SELECIONAVEIS))
    if invalidas:
        return {
            "erro": "entidades_invalidas",
            "entidades_invalidas": invalidas,
            "entidades_validas": sorted(ENTIDADES_SELECIONAVEIS),
            "detalhe": (
                f"As chaves {invalidas} nao sao reconhecidas pelo worker. Ele ignora "
                "chave desconhecida em silencio, e a entidade simplesmente nao e' "
                "migrada, sem erro visivel. Use exatamente as de 'entidades_validas'."
            ),
        }

    caminho = uploads.localizar_banco(job_id)
    if caminho is None:
        return {
            "erro": "banco_nao_encontrado",
            "detalhe": f"Nenhum banco staged com job_id '{job_id}'.",
        }

    resultado = await worker.enviar_banco(
        arquivo_bytes=caminho.read_bytes(),
        filename=caminho.name,
        sistema=sistema,
        uf=uf,
        cidade=cidade,
        regime=regime,
        cnpj_destino=cnpj_destino,
        tabelas=selecionadas,
        pg_versao=pg_versao,
    )

    if regras_execucao and "erro" not in resultado:
        resultado["regras_execucao_recebidas"] = list(regras_execucao.keys())
        resultado["observacao_regras"] = (
            "Regras validadas e registradas. Aplicacao completa em dados do banco "
            "sera habilitada quando a MIA passar a exportar registros transformados."
        )

    if "erro" not in resultado:
        resultado["sistema"] = sistema
        resultado["entidades_migradas"] = selecionadas or "TODAS (nenhuma selecao feita)"
        # Avisa sobre o que o worker liga sozinho, para a MIA nao dar um
        # resumo que diverge do que vai sair no .sql.
        ligadas = sorted(
            {
                DEPENDENCIAS_FORCADAS[e]
                for e in selecionadas
                if e in DEPENDENCIAS_FORCADAS and DEPENDENCIAS_FORCADAS[e] not in selecionadas
            }
        )
        if ligadas:
            resultado["entidades_incluidas_automaticamente"] = ligadas
            resultado["motivo"] = "o worker liga essas dependencias sozinho (ex: RECEBER exige CLIENTE)"
        resultado["instrucao"] = "Use consultar_status_migracao com este jobId para acompanhar."
    return resultado
