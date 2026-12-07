"""Servico HTTP da MIA.

Duas responsabilidades e' o teto: rodar o loop de agente e falar com o worker.
Motor de migracao, conectores e geracao de dump continuam sendo do worker-java.
"""
import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import caderno, config, llm, loop, uploads
from .rag import contexto
from .tools import localidades, worker

@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    caderno.garantir_estrutura()
    # Indexa o caderno na subida, nao no primeiro chat: carregar o modelo de
    # embedding leva alguns segundos e esse custo nao pode cair no colo do
    # usuario que acabou de mandar a primeira mensagem. Roda em thread para
    # nao bloquear o event loop enquanto o ONNX carrega.
    await asyncio.to_thread(contexto.preparar, loop.IDENTIDADE)
    yield
    # Fecha o pool HTTP compartilhado do cliente LLM.
    await llm.fechar_cliente()


app = FastAPI(title="MIA - Agente", version="0.1.0", lifespan=ciclo_de_vida)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # fase de teste em LAN; restringir antes de expor publicamente
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class PedidoChat(BaseModel):
    mensagem: str = Field(..., min_length=1, max_length=4000)
    historico: list[dict[str, Any]] = Field(default_factory=list)


@app.get("/health")
async def health() -> dict[str, Any]:
    """Tudo que o front precisa saber para dizer o que esta faltando."""
    fila = await worker.consultar_fila()
    motor_ok = "erro" not in fila
    return {
        "mia": "ok",
        "modelo_configurado": config.configurada(),
        "modelo": config.LLM_MODEL,
        "provedor": config.LLM_BASE_URL,
        "motor_disponivel": motor_ok,
        "motor_url": config.WORKER_URL,
        "motor_detalhe": None if motor_ok else fila.get("detalhe"),
        "sistemas_no_caderno": len(caderno.sistemas_conhecidos()),
    }


@app.get("/modelos")
async def modelos() -> dict[str, Any]:
    """Modelos :free que suportam ferramentas — para escolher antes da demo."""
    try:
        return {"modelos": await llm.listar_modelos_free_com_ferramentas()}
    except llm.ErroLLM as e:
        return {"erro": str(e), "modelos": []}


@app.get("/caderno")
async def ver_caderno(sistema: str | None = None) -> dict[str, Any]:
    return {
        "sistemas_conhecidos": caderno.sistemas_conhecidos(),
        "licoes": caderno.ler_licoes(sistema=sistema, limite=100),
    }


@app.get("/localidades/estados")
async def localidades_estados() -> dict[str, Any]:
    """Lista de estados para o combobox do chat.

    Existe para o FRONT carregar a lista sozinho. A alternativa — a MIA mandar
    os 27 estados (ou as 645 cidades de SP) dentro da resposta — seria a mesma
    lista paga em token toda vez que alguem escolhe uma cidade. Aqui e' leitura
    de arquivo local, custo zero.
    """
    return await localidades.listar_estados()


@app.get("/localidades/cidades")
async def localidades_cidades(uf: str, filtro: str = "") -> dict[str, Any]:
    """Cidades de uma UF, com o id_cidade que o worker espera."""
    # limite alto: quem consome e' o <select>, que filtra no proprio navegador.
    return await localidades.buscar_cidades(uf, filtro=filtro, limite=1000)


def _sse(evento: dict[str, Any]) -> str:
    return f"data: {json.dumps(evento, ensure_ascii=False, default=str)}\n\n"


@app.post("/chat")
async def chat(pedido: PedidoChat) -> StreamingResponse:
    async def fluxo():
        if not config.configurada():
            yield _sse(
                {
                    "tipo": "erro",
                    "texto": (
                        "Nenhuma chave de modelo configurada. Coloque sua chave em "
                        "agent/.env (MIA_LLM_API_KEY) e reinicie a MIA."
                    ),
                }
            )
            return
        async for evento in loop.conversar(pedido.historico, pedido.mensagem):
            yield _sse(evento)

    return StreamingResponse(
        fluxo(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/upload")
async def upload(
    arquivo: UploadFile = File(...),
    sistema: str = Form("syspdv"),
    uf: str = Form(""),
    cidade: str = Form(""),
    regime: str = Form("SIMPLES"),
    cnpj_destino: str = Form(""),
    tabelas: str = Form(""),
    pg_versao: str = Form(""),
    gerar_lc_web: str = Form("false"),
) -> dict[str, Any]:
    """Recebe arquivo do chat.

    NADA vai direto pro worker: todo arquivo fica staged aqui ate a MIA
    conversar com o usuario. Banco precisa que ele diga DE QUAL SISTEMA veio e
    QUAIS entidades migrar; planilha precisa do mapeamento de colunas.

    Planilha (.xlsx/.xls): NAO encaminha pro worker ainda. O worker so entende
    banco de origem; uma planilha precisa passar pelo motor heuristico da MIA
    primeiro (ler colunas, propor mapeamento, confirmar com o usuario) antes
    de virar o JSON que o importador 'excel' do worker espera. Fica staged
    localmente (`uploads.py`) ate a MIA (via ferramentas no chat) processar.
    Bug historico que motivou essa separacao: mandar o .xlsx cru pro worker
    fazia ele tentar abrir a planilha como banco Firebird e falhar
    (`ISC error 335544323 — not a valid database`).
    """
    filename = arquivo.filename or "banco.fdb"
    ext = Path(filename).suffix.lower()
    if not (
        uploads.e_planilha(filename)
        or uploads.e_banco(filename)
        or uploads.e_documento(filename)
    ):
        suportadas = sorted(
            uploads.EXTENSOES_PLANILHA
            + uploads.EXTENSOES_BANCO
            + uploads.EXTENSOES_DOCUMENTO
        )
        # Sem extensao a mensagem antiga virava um ponto solto ("`.` nao e'
        # suportado"), que nao dizia nada pro usuario.
        motivo = (
            f"'{filename}' nao tem extensao"
            if not ext
            else f"'{ext}' nao e' suportado"
        )
        return {
            "erro": "extensao_nao_suportada",
            "detalhe": f"{motivo}. Aceito: {', '.join(suportadas)}.",
            "suportadas": suportadas,
        }

    conteudo = await arquivo.read()
    if not conteudo:
        return {"erro": "arquivo_vazio", "detalhe": "O arquivo enviado esta vazio"}

    if uploads.e_documento(filename):
        # Ficha de um registro real (PDF ou print). Nao e' banco nem planilha:
        # serve para a MIA descobrir QUAL COLUNA e' qual, procurando os valores
        # deste documento dentro do dump. Sem esta rota o usuario nao tinha como
        # entregar a prova que a propria MIA pediu.
        job_id = str(uuid.uuid4())
        caminho = uploads.salvar_arquivo(job_id, filename, conteudo)
        return {
            "jobId": job_id,
            "tipoArquivo": "documento",
            "status": "documento_recebido",
            "arquivo": filename,
            "tamanho_bytes": caminho.stat().st_size,
            "mensagem": (
                "Documento de apoio recebido (ficha/print de um registro). Use "
                "ler_pdf_de_registro (PDF) ou interpretar_print_de_cadastro (imagem) "
                "com este job_id, extraia os VALORES e depois "
                "procurar_valores_na_tabela para descobrir em que coluna eles estao."
            ),
        }

    if uploads.e_planilha(filename):
        job_id = str(uuid.uuid4())
        uploads.salvar_arquivo(job_id, filename, conteudo)
        return {
            "jobId": job_id,
            "tipoArquivo": "planilha",
            "status": "aguardando_mapeamento",
            "arquivo": filename,
            "mensagem": (
                "Planilha recebida e aguardando mapeamento — ainda NAO foi enviada ao "
                "motor de migracao. Use a ferramenta de leitura de planilha com este "
                "job_id para ver as colunas e propor o mapeamento antes de migrar."
            ),
        }

    # Banco de origem: TAMBEM fica staged. O worker sabe ler o banco, mas nao
    # adivinha (a) de qual sistema ele veio nem (b) quais entidades o cliente
    # quer levar — sem isso ele migraria tudo, com os Steps possivelmente
    # errados. A MIA pergunta no chat antes de disparar.
    job_id = str(uuid.uuid4())
    caminho = uploads.salvar_arquivo(job_id, filename, conteudo)
    return {
        "jobId": job_id,
        "tipoArquivo": "banco",
        "status": "aguardando_sistema_e_entidades",
        "arquivo": filename,
        "tamanho_bytes": caminho.stat().st_size,
        "mensagem": (
            "Banco recebido e aguardando definicao — ainda NAO foi enviado ao motor. "
            "Use a ferramenta de opcoes de migracao com este job_id para ver os "
            "sistemas conhecidos e as entidades disponiveis, PERGUNTE ao usuario de "
            "qual sistema e' o banco e o que ele quer migrar, e so' entao dispare."
        ),
    }


TERMINAIS = {"CONCLUIDO", "ERRO", "CANCELADO"}


@app.get("/status/{job_id}")
async def status_da_migracao(job_id: str) -> dict[str, Any]:
    """Status enxuto de um job, para o CHAT acompanhar sozinho.

    Existe porque o front precisa saber quando a migracao termina sem ter que
    gastar uma rodada de LLM a cada consulta — o usuario esta em free tier e
    perguntar "ficou pronta?" de 10 em 10 segundos ao modelo e' desperdicio.
    A ferramenta consultar_status continua existindo para a MIA usar quando
    ELA quiser falar sobre o job; esta rota e' so' para o polling da tela.

    Devolve so' o que a tela usa. O log inteiro nao sobe: a ultima linha ja'
    diz em que passo o motor esta, e o resto seria trafego a toa.
    """
    dados = await worker.consultar_status(job_id)

    if "erro" in dados:
        detalhe = dados.get("detalhe") or dados["erro"]
        return {"jobId": job_id, "status": "INDISPONIVEL", "detalhe": detalhe}

    logs = dados.get("logs")
    ultima = logs[-1] if isinstance(logs, list) and logs else None
    estado = str(dados.get("status") or "DESCONHECIDO")
    digest = dados.get("resumo_dos_steps") or {}
    alertas = digest.get("alertas") or []

    # O worker so' sabe dizer CONCLUIDO/ERRO. "Concluido" com uma entidade
    # inteira descartada nao e' sucesso para quem pediu a migracao — a tela
    # precisa mostrar isso, senao a perda so' aparece num log que ninguem abre.
    return {
        "jobId": job_id,
        "status": estado,
        "terminou": estado in TERMINAIS,
        "sucesso": estado == "CONCLUIDO" and not alertas,
        "concluidoComPerdas": estado == "CONCLUIDO" and bool(alertas),
        "alertas": [a["motivo"] for a in alertas],
        "totalInserido": digest.get("total_inseridos"),
        "progresso": dados.get("progresso"),
        "total": dados.get("total"),
        "posicaoFila": dados.get("posicaoFila"),
        "etaSegundos": dados.get("etaSegundos"),
        "ultimoPasso": ultima,
    }


@app.get("/download/{job_id}")
async def baixar_resultado(job_id: str) -> Response:
    """Proxy de download do .sql gerado por uma migracao concluida.

    Existe porque o chat (porta 3010, outra origem) nao fala direto com o
    worker (porta 8080) — e porque o binario nunca deve passar pelo contexto
    do LLM (ver worker.obter_bytes_resultado). O link que a MIA da no chat
    aponta pra cá.
    """
    resultado = await worker.obter_bytes_resultado(job_id)
    if "erro" in resultado:
        status = resultado.get("status", 404) if resultado["erro"] == "resposta_de_erro" else 502
        raise HTTPException(status_code=status, detail=resultado.get("detalhe") or resultado["erro"])

    return Response(
        content=resultado["conteudo"],
        media_type="application/sql",
        headers={"Content-Disposition": f'attachment; filename="TabelasParaImportacao_{job_id}.sql"'},
    )
