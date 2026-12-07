"""Ferramentas de planilha (Excel) — a MIA le, propoe mapeamento e migra.

Fecha o fluxo que faltava: hoje /upload so faz staging local de .xlsx/.xls
(ver agent/app/uploads.py). Estas funcoes sao o que o LLM chama durante a
conversa pra realmente processar o arquivo, usando o motor heuristico da
Fase 1 (application/use_cases/mapear_planilha.py) contra dado real.

Limitacao conhecida (documentada, nao escondida): cada chamada de
`iniciar_migracao_planilha` migra UMA entidade por vez (produto OU cliente OU
receber). O worker aceita as tres juntas numa unica geracao (importante para
receber casar com cliente recem-criado), mas isso ainda nao esta
implementado aqui — para o caso pratico de teste (planilha so' de produtos)
nao faz diferenca.
"""
from __future__ import annotations

from typing import Any

from application.use_cases.aplicar_regras_execucao import (
    ExpressaoInvalida,
    ValidacaoFalhou,
    aplicar_regras,
)
from application.use_cases.mapear_planilha import (
    ENTIDADES_SUPORTADAS,
    EntidadeExcelDesconhecida,
    carregar_entidade_excel,
    mapear_cabecalhos_planilha,
)
from application.use_cases.montar_payload_excel import PayloadExcelVazio, montar_payload, montar_registros
from infrastructure.loader.excel_reader import ArquivoExcelInvalido, LeitorExcel

from .. import uploads
from . import worker

LIMITE_AMOSTRA_PARA_LLM = 5  # regra de ouro: schema + amostra pequena, nunca a planilha inteira

# Campo sem o qual o registro nao existe no destino. Ausente no mapeamento =
# descarte total e silencioso do lado do worker.
# So' `cliente` por enquanto: e' onde o descarte total foi observado de fato
# (job febf8e16). `produto` tem `nome` E `descricao` no dicionario e nao ha
# evidencia de que o worker exija `nome` — nao inventar regra sem prova.
ESSENCIAIS_POR_ENTIDADE = {
    "cliente": "nome",
}


def _abrir_planilha(job_id: str) -> LeitorExcel:
    try:
        caminho = uploads.localizar_planilha(job_id)
    except uploads.JobIdInvalido as erro:
        raise ArquivoExcelInvalido(str(erro)) from erro
    if caminho is None:
        raise ArquivoExcelInvalido(
            f"Nenhuma planilha staged com job_id '{job_id}'. "
            "Confira se o upload foi feito e o job_id esta correto."
        )
    leitor = LeitorExcel(caminho)
    leitor.connect()
    return leitor


def _primeira_aba(leitor: LeitorExcel, aba: str | None) -> str:
    if aba:
        return aba
    abas = leitor.get_tables()
    if not abas:
        raise ArquivoExcelInvalido("A planilha nao tem nenhuma aba.")
    return abas[0]


async def ler_planilha_enviada(job_id: str, aba: str | None = None) -> dict[str, Any]:
    """Le a planilha staged: abas disponiveis, colunas e uma pequena amostra."""
    leitor = _abrir_planilha(job_id)
    abas = leitor.get_tables()
    aba_escolhida = _primeira_aba(leitor, aba)
    colunas = [c["nome"] for c in leitor.get_columns(aba_escolhida)]
    amostra = leitor.sample_data(aba_escolhida, limite=LIMITE_AMOSTRA_PARA_LLM)
    return {
        "abas_disponiveis": abas,
        "aba_lida": aba_escolhida,
        "colunas": colunas,
        "total_colunas": len(colunas),
        "amostra": amostra,
        "amostra_limitada_a": LIMITE_AMOSTRA_PARA_LLM,
    }


async def propor_mapeamento_planilha(job_id: str, entidade: str, aba: str | None = None) -> dict[str, Any]:
    """Propoe, para cada campo de `entidade` (produto/cliente/receber), qual
    coluna da planilha corresponde — com score e classificacao de confianca.

    Threshold (igual ao usado no resto do motor): >=0.85 auto-aceito,
    0.50-0.84 precisa confirmacao do usuario, <0.50 descartado.
    """
    leitor = _abrir_planilha(job_id)
    aba_escolhida = _primeira_aba(leitor, aba)
    colunas = [c["nome"] for c in leitor.get_columns(aba_escolhida)]

    try:
        propostas = mapear_cabecalhos_planilha(entidade, colunas)
    except EntidadeExcelDesconhecida as erro:
        return {"erro": "entidade_desconhecida", "detalhe": str(erro)}

    agrupado: dict[str, list[dict[str, Any]]] = {"auto_aceito": [], "revisao_humana": [], "descartado": []}
    for proposta in propostas:
        agrupado[proposta.classificacao].append(
            {
                "campo": proposta.campo,
                "coluna_planilha": proposta.coluna_origem,
                "score": proposta.score,
            }
        )

    return {
        "aba": aba_escolhida,
        "entidade": entidade,
        "mapeamento_auto_aceito": agrupado["auto_aceito"],
        "precisa_confirmacao_do_usuario": agrupado["revisao_humana"],
        "descartado_score_baixo": agrupado["descartado"],
        "instrucao": (
            "Apresente 'precisa_confirmacao_do_usuario' ao usuario e pergunte se "
            "esta certo antes de migrar. 'mapeamento_auto_aceito' pode seguir direto."
        ),
    }


async def iniciar_migracao_planilha(
    job_id: str,
    entidade: str,
    mapeamento: dict[str, str],
    uf: str,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    aba: str | None = None,
    regras_execucao: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aplica o mapeamento CONFIRMADO pelo usuario sobre TODAS as linhas da
    planilha, aplica regras de execucao adaptativas (se houver) e dispara a
    migracao no worker (sistema 'excel').

    `mapeamento`: {campo_do_importador: nome_da_coluna_na_planilha} — so os
    campos que o usuario confirmou (auto-aceitos + revisados e aprovados).
    Nunca chame isto sem o usuario ter confirmado os campos de
    'precisa_confirmacao_do_usuario' de propor_mapeamento_planilha.

    `regras_execucao`: dict opcional com as regras dinamicas construidas a
    partir da intencao do usuario:
      {"transformacoes": [{"campo": "preco_venda", "expressao": "preco_custo * 1.30"}],
       "defaults": [{"campo": "preco_custo", "valor": "10.00"}],
       "validacoes": [{"campo": "nome", "condicao": "nome != ''", "mensagem": "..."}]}
    """

    if entidade not in ENTIDADES_SUPORTADAS:
        return {
            "erro": "entidade_invalida",
            "detalhe": f"'{entidade}' precisa ser um de {ENTIDADES_SUPORTADAS}.",
        }

    # Se o usuario disse "quero so produto" mas chamou com entidade=produto,
    # a selecao ja esta implicita. Se regras vierem com entidades explicitas,
    # validamos coerencia.
    if regras_execucao:
        entidades_regras = regras_execucao.get("entidades", [])
        if entidades_regras and entidade not in entidades_regras:
            return {
                "erro": "entidade_incoerente_com_regras",
                "detalhe": (
                    f"Voce pediu para migrar '{entidade}', mas as regras de execucao "
                    f"selecionam apenas {entidades_regras}. Corrija a intencao ou as regras."
                ),
            }

    leitor = _abrir_planilha(job_id)
    aba_escolhida = _primeira_aba(leitor, aba)

    entidade_carregada = carregar_entidade_excel(entidade)

    # Acha bug real de producao: o LLM ja mandou chaves abreviadas ("preco",
    # "custo") em vez das chaves exatas do dicionario ("preco_venda",
    # "preco_custo"). O worker le so' o nome exato e ignora o resto em
    # silencio — vira preco zerado sem nenhum erro visivel. Falha alto aqui,
    # antes de gastar uma chamada de migracao real com dado incompleto.
    chaves_invalidas = sorted(set(mapeamento) - set(entidade_carregada.campos))
    if chaves_invalidas:
        return {
            "erro": "chaves_de_mapeamento_invalidas",
            "chaves_invalidas": chaves_invalidas,
            "campos_validos_desta_entidade": sorted(entidade_carregada.campos),
            "detalhe": (
                f"As chaves {chaves_invalidas} nao existem no dicionario de '{entidade}'. "
                "Use exatamente os nomes de 'campos_validos_desta_entidade' — sem isso o "
                "worker ignora o campo em silencio e o dado sai zerado/vazio, sem erro visivel."
            ),
        }

    # Campo sem o qual o worker descarta o registro inteiro, em silencio.
    # Bug real (2026-08-26, job febf8e16): mapeamento de cliente sem `nome`
    # passou na validacao de chaves, o worker leu 19 clientes, ignorou os 19
    # e ainda marcou o step como OK ("inseridos=0 ignorados=19 erros=0").
    # O usuario so' descobriu abrindo o .sql e vendo so' os clientes padrao.
    campo_faltando = ESSENCIAIS_POR_ENTIDADE.get(entidade)
    if campo_faltando and campo_faltando not in mapeamento:
        return {
            "erro": "campo_essencial_nao_mapeado",
            "campo_essencial": campo_faltando,
            "campos_validos_desta_entidade": sorted(entidade_carregada.campos),
            "detalhe": (
                f"'{entidade}' precisa de '{campo_faltando}' no mapeamento. Sem ele o "
                "worker descarta TODOS os registros sem dar erro, o step ainda aparece "
                f"como OK e o .sql sai sem nenhum {entidade}. Se a planilha chama essa "
                f"coluna de outro jeito (ex: 'RAZAO_SOCIAL' para '{campo_faltando}'), "
                "mapeie mesmo assim: o que vale e' o nome do campo de destino."
            ),
        }

    linhas = leitor.todas_as_linhas(aba_escolhida)
    registros = montar_registros(linhas, mapeamento, entidade=entidade_carregada)

    # Cliente: injeta cidade/estado nos registros que nao tem esses campos.
    # Bug real (2026-08-26, Belem/PA): sem esses campos no registro, o
    # ExcelClienteStep.java do worker cai no fallback (cidadeDef/estadoDef)
    # que pode ser 0 — gerando id_cidade/id_estado zerados no SQL final.
    # O worker resolve nome+UF perfeitamente (norm() + ReferenceData) quando
    # o campo ESTA no registro — entao injetar aqui resolve o problema sem
    # mexer no worker. Igual ao que o portal faz via config defaults, so'
    # que aqui e' explicito por registro (mais confiavel).
    if entidade == "cliente":
        for registro in registros:
            if not registro.get("cidade") and cidade:
                registro["cidade"] = cidade
            if not registro.get("estado") and uf:
                registro["estado"] = uf

    # Aplica regras dinamicas (transformacoes, defaults, validacoes)
    try:
        registros = aplicar_regras(registros, regras_execucao)
    except ExpressaoInvalida as erro:
        return {"erro": "expressao_invalida", "detalhe": str(erro)}
    except ValidacaoFalhou as erro:
        return {"erro": "validacao_falhou", "detalhe": str(erro)}

    chave_payload = "receber" if entidade == "receber" else f"{entidade}s"
    try:
        payload = montar_payload(**{chave_payload: registros})
    except PayloadExcelVazio as erro:
        return {"erro": "payload_vazio", "detalhe": str(erro)}

    # Declara a selecao para o worker. Sem isso `temSelecao()` da falso la' e
    # o dump final sai com o schema INTEIRO (DROP TABLE + CREATE TABLE de 16
    # tabelas, inclusive produto/estoque/receber/pagar) — importar o .sql de
    # uma migracao so' de cliente apagava tudo (bug real, job febf8e16).
    resultado = await worker.enviar_planilha_excel(
        payload,
        uf=uf,
        cidade=cidade,
        regime=regime,
        cnpj_destino=cnpj_destino,
        tabelas=worker.tabelas_do_payload(payload),
    )
    if "erro" not in resultado:
        resultado["total_registros_enviados"] = len(registros)
        resultado["instrucao"] = "Use consultar_status_migracao com este novo jobId para acompanhar."
    return resultado
