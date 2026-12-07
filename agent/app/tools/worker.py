"""Ponte para o worker-java existente.

O worker NAO e' modificado por este projeto: usamos apenas endpoints que ele ja
expoe em producao. Se o worker estiver fora do ar, cada funcao devolve um erro
legivel em vez de estourar — a MIA precisa saber dizer "o motor esta parado".
"""
import json
import uuid as uuid_lib
from pathlib import Path
from typing import Any

import httpx

from .. import config
from . import resumo_migracao

TAMANHO_CHUNK = 40 * 1024 * 1024  # 40 MB — mesmo tamanho do portal (page.tsx)
NOME_ARQUIVO_EXCEL = "planilha.json"  # fixo — confirmado no fluxo real do portal


async def _get(caminho: str, admin: bool = False) -> dict[str, Any]:
    cabecalhos = {}
    if admin and config.WORKER_ADMIN_SENHA:
        cabecalhos["X-Admin-Senha"] = config.WORKER_ADMIN_SENHA
    try:
        async with httpx.AsyncClient(timeout=config.TIMEOUT_WORKER) as cliente:
            r = await cliente.get(f"{config.WORKER_URL}{caminho}", headers=cabecalhos)
    except httpx.RequestError as e:
        return {
            "erro": "motor_indisponivel",
            "detalhe": (
                f"O worker-java nao respondeu em {config.WORKER_URL}. "
                "Provavelmente esta parado."
            ),
            "excecao": str(e)[:200],
        }
    if r.status_code >= 400:
        return {"erro": "resposta_de_erro", "status": r.status_code, "detalhe": r.text[:300]}
    try:
        return r.json()
    except ValueError:
        return {"erro": "resposta_nao_json", "detalhe": r.text[:300]}


async def _post_multipart(caminho: str, files: dict, data: dict) -> dict[str, Any]:
    """POST multipart para /api/processar (upload + inicio da migracao)."""
    try:
        async with httpx.AsyncClient(timeout=config.TIMEOUT_WORKER * 3) as cliente:
            r = await cliente.post(
                f"{config.WORKER_URL}{caminho}",
                files=files,
                data=data,
            )
    except httpx.RequestError as e:
        return {
            "erro": "motor_indisponivel",
            "detalhe": (
                f"O worker-java nao respondeu em {config.WORKER_URL}. "
                "Provavelmente esta parado."
            ),
            "excecao": str(e)[:200],
        }
    if r.status_code >= 400:
        return {"erro": "resposta_de_erro", "status": r.status_code, "detalhe": r.text[:300]}
    try:
        return r.json()
    except ValueError:
        return {"erro": "resposta_nao_json", "detalhe": r.text[:300]}


async def _post_json(caminho: str, payload: dict) -> dict[str, Any]:
    """POST JSON simples (ex.: cancelar)."""
    try:
        async with httpx.AsyncClient(timeout=config.TIMEOUT_WORKER) as cliente:
            r = await cliente.post(
                f"{config.WORKER_URL}{caminho}",
                json=payload,
                headers={"Content-Type": "application/json"},
            )
    except httpx.RequestError as e:
        return {
            "erro": "motor_indisponivel",
            "detalhe": (
                f"O worker-java nao respondeu em {config.WORKER_URL}. "
                "Provavelmente esta parado."
            ),
            "excecao": str(e)[:200],
        }
    if r.status_code >= 400:
        return {"erro": "resposta_de_erro", "status": r.status_code, "detalhe": r.text[:300]}
    try:
        return r.json()
    except ValueError:
        return {"erro": "resposta_nao_json", "detalhe": r.text[:300]}


async def consultar_fila() -> dict[str, Any]:
    """Situacao atual da fila de migracoes."""
    return await _get("/api/fila")


async def consultar_status(job_id: str) -> dict[str, Any]:
    """Progresso de uma migracao especifica.

    O log completo e' cortado de proposito: a MIA nunca precisa da saida inteira
    para responder, e mandar tudo para o modelo queima o free tier a toa.
    """
    dados = await _get(f"/api/status/{job_id}")
    logs = dados.get("logs")
    if isinstance(logs, list):
        # O digest e' calculado sobre o log INTEIRO, antes do corte: os
        # `ins=/ign=` dos primeiros steps ficam fora das ultimas 15 linhas, e
        # eram justamente eles que escondiam o descarte silencioso.
        digest = resumo_migracao.resumir(logs)
        if digest:
            dados["resumo_dos_steps"] = digest
            dados["o_que_dizer_ao_usuario"] = resumo_migracao.frase(digest)
        if len(logs) > 15:
            dados["logs"] = logs[-15:]
            dados["logs_truncados"] = f"mostrando as ultimas 15 de {len(logs)} linhas"
    return dados


async def processar_migracao(
    arquivo_bytes: bytes,
    filename: str,
    sistema: str = "syspdv",
    uf: str = "",
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    tabelas: str = "",
    pg_versao: str = "",
    gerar_lc_web: bool = False,
) -> dict[str, Any]:
    """Envia arquivo para o worker e inicia a migracao (POST /api/processar).

    O worker faz upload streaming para disco, restaura .fbk via gbak se preciso,
    e ja comeca a migracao. Retorna job_id para polling via consultar_status.
    """
    files = {"arquivo": (filename, arquivo_bytes, "application/octet-stream")}
    data = {
        "sistema": sistema,
        "uf": uf,
        "cidade": cidade,
        "regime": regime,
        "cnpjDestino": cnpj_destino,
        "tabelas": tabelas,
        "pgVersao": pg_versao,
        "gerarLcWeb": str(gerar_lc_web).lower(),
    }
    # Remove campos vazios
    data = {k: v for k, v in data.items() if v}
    return await _post_multipart("/api/processar", files, data)


async def cancelar_migracao(job_id: str) -> dict[str, Any]:
    """Solicita cancelamento de uma migracao em andamento (POST /api/cancel)."""
    return await _post_json("/api/cancel", {"jobId": job_id})


async def download_resultado(job_id: str) -> dict[str, Any]:
    """Obtem o SQL gerado ou metadados do resultado (GET /api/download/{jobId})."""
    return await _get(f"/api/download/{job_id}")


async def _enviar_em_chunks(
    corpo: bytes,
    filename: str,
    sistema: str,
    uf: str,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    tabelas: list[str] | None = None,
    pg_versao: str = "",
) -> dict[str, Any]:
    """Upload em partes + finalize — o MESMO fluxo do portal, para qualquer
    sistema (planilha ou banco).

    Existe porque `/api/processar` (multipart unico) estoura o timeout com
    arquivo grande e o erro sai como "worker parado", que e' mentira: o
    worker esta vivo, o upload e' que nao coube na janela. Chunk resolve isso.

    `tabelas`: entidades selecionadas (ex: ["PRODUTO","CLIENTE"]). Lista
    vazia/None = worker migra TUDO (regra dele: temSelecao() falso).

    `pg_versao`: OVERRIDE da versao do PostgreSQL, so' para origem .backup/.dump.
    Vazio e' o normal: o worker roda DetectorPostgres.detectarVersao() no header
    do proprio arquivo e escolhe a imagem Docker sozinho. So' preencha quando o
    auto-detect errar.
    """
    job_id = str(uuid_lib.uuid4())
    total_chunks = max(1, (len(corpo) + TAMANHO_CHUNK - 1) // TAMANHO_CHUNK)

    try:
        async with httpx.AsyncClient(timeout=config.TIMEOUT_UPLOAD) as cliente:
            for indice, inicio in enumerate(range(0, len(corpo), TAMANHO_CHUNK)):
                pedaco = corpo[inicio : inicio + TAMANHO_CHUNK]
                resposta = await cliente.post(
                    f"{config.WORKER_URL}/api/chunk/{job_id}/{indice}",
                    content=pedaco,
                    headers={"Content-Type": "application/octet-stream"},
                )
                if resposta.status_code >= 400:
                    return {
                        "erro": "falha_no_upload_do_chunk",
                        "indice_chunk": indice,
                        "de_total": total_chunks,
                        "status": resposta.status_code,
                        "detalhe": resposta.text[:300],
                    }

            corpo_finalize: dict[str, Any] = {
                "sistema": sistema,
                "uf": uf,
                "cidade": cidade,
                "regime": regime,
                "filename": filename,
                "cnpjDestino": cnpj_destino,
            }
            if tabelas:
                corpo_finalize["tabelas"] = tabelas
            if pg_versao:
                corpo_finalize["pgVersao"] = pg_versao

            resposta = await cliente.post(
                f"{config.WORKER_URL}/api/finalize/{job_id}", json=corpo_finalize
            )
    except httpx.TimeoutException as e:
        return {
            "erro": "timeout_no_upload",
            "detalhe": (
                f"O upload passou de {config.TIMEOUT_UPLOAD:.0f}s e foi interrompido. "
                "O worker NAO esta parado — o arquivo e' que e' grande demais para a "
                "janela atual. Aumente MIA_UPLOAD_TIMEOUT no agent/.env."
            ),
            "tamanho_bytes": len(corpo),
            "excecao": str(e)[:200],
        }
    except httpx.RequestError as e:
        return {
            "erro": "motor_indisponivel",
            "detalhe": f"O worker-java nao respondeu em {config.WORKER_URL}. Provavelmente esta parado.",
            "excecao": str(e)[:200],
        }

    if resposta.status_code >= 400:
        return {"erro": "resposta_de_erro", "status": resposta.status_code, "detalhe": resposta.text[:300]}
    try:
        resultado = resposta.json()
    except ValueError:
        return {"erro": "resposta_nao_json", "detalhe": resposta.text[:300]}

    resultado.setdefault("jobId", job_id)
    return resultado


# Chave do payload Excel -> nome da tabela que o worker entende em `tabelas`.
_TABELA_DA_CHAVE = {"produtos": "PRODUTO", "clientes": "CLIENTE", "receber": "RECEBER"}


def tabelas_do_payload(payload: dict[str, list[dict[str, str]]]) -> list[str]:
    """Deduz a selecao de tabelas a partir do que o payload realmente traz.

    Sem isso o worker recebe selecao vazia, `temSelecao()` da falso e ele
    monta o dump com o schema INTEIRO — `DROP TABLE` + `CREATE TABLE` de 16
    tabelas, inclusive produto/estoque/receber/pagar. Numa migracao so' de
    cliente, importar esse .sql apaga tudo que ja existia (bug real de
    2026-08-26, job febf8e16).
    """
    return [_TABELA_DA_CHAVE[chave] for chave in _TABELA_DA_CHAVE if payload.get(chave)]


async def enviar_planilha_excel(
    payload: dict[str, list[dict[str, str]]],
    uf: str,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    tabelas: list[str] | None = None,
) -> dict[str, Any]:
    """Envia o JSON ja mapeado (produtos/clientes/receber) pro worker, sistema 'excel'.

    `tabelas` omitido = deduz do proprio payload, para o dump final se ater ao
    que foi migrado. Passe explicitamente so' para sobrescrever essa deducao.
    """
    corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return await _enviar_em_chunks(
        corpo,
        filename=NOME_ARQUIVO_EXCEL,
        sistema="excel",
        uf=uf,
        cidade=cidade,
        regime=regime,
        cnpj_destino=cnpj_destino,
        tabelas=tabelas if tabelas is not None else tabelas_do_payload(payload),
    )


async def enviar_banco(
    arquivo_bytes: bytes,
    filename: str,
    sistema: str,
    uf: str,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    tabelas: list[str] | None = None,
    pg_versao: str = "",
) -> dict[str, Any]:
    """Envia um banco de origem (.fdb/.fbk/.bak/.mdf...) pro worker, em chunks.

    Substitui o antigo caminho multipart de `/api/processar`, que estourava o
    timeout com arquivo grande e reportava "worker parado" mesmo com o worker
    vivo. `tabelas` vazia = worker migra tudo.
    """
    return await _enviar_em_chunks(
        arquivo_bytes,
        filename=filename,
        sistema=sistema,
        uf=uf,
        cidade=cidade,
        regime=regime,
        cnpj_destino=cnpj_destino,
        tabelas=tabelas,
        pg_versao=pg_versao,
    )


async def baixar_sql_resultado(job_id: str, destino: Path) -> dict[str, Any]:
    """Baixa o binario do resultado (GET /api/download/{jobId}) e salva em disco.

    Existe separado de `download_resultado` (acima) de proposito: aquela
    funcao chama `.json()` na resposta, mas o endpoint real devolve o .sql
    como binario (Content-Disposition: attachment) — `.json()` falharia e
    devolveria sempre 'resposta_nao_json'. Corrigir isso aqui, sem tocar na
    funcao existente, ate confirmar se ela e' usada em algum outro fluxo.
    """
    obtido = await obter_bytes_resultado(job_id)
    if "erro" in obtido:
        return obtido

    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(obtido["conteudo"])
    return {"ok": True, "caminho": str(destino), "tamanho_bytes": len(obtido["conteudo"])}


async def obter_bytes_resultado(job_id: str) -> dict[str, Any]:
    """Busca o binario do resultado (GET /api/download/{jobId}) SEM gravar em
    disco — usado pelo endpoint /download do agente, que faz proxy direto
    pro navegador do chat (porta 3010 nao fala com o worker na porta 8080).

    Nunca embuta o conteudo binario numa resposta de ferramenta pro LLM — um
    .sql de centenas de KB estouraria o contexto do modelo a toa. A ferramenta
    de chat (registry.py) so devolve um LINK; quem baixa o arquivo de fato e'
    o navegador do usuario, direto neste endpoint.
    """
    try:
        async with httpx.AsyncClient(timeout=config.TIMEOUT_WORKER * 3) as cliente:
            resposta = await cliente.get(f"{config.WORKER_URL}/api/download/{job_id}")
    except httpx.RequestError as e:
        return {
            "erro": "motor_indisponivel",
            "detalhe": f"O worker-java nao respondeu em {config.WORKER_URL}. Provavelmente esta parado.",
            "excecao": str(e)[:200],
        }

    if resposta.status_code >= 400:
        return {"erro": "resposta_de_erro", "status": resposta.status_code, "detalhe": resposta.text[:300]}

    return {"ok": True, "conteudo": resposta.content}