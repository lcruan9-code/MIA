"""Testa o cliente HTTP do fluxo Excel (agent/app/tools/worker.py) SEM worker
real rodando — usa httpx.MockTransport pra simular as respostas do
worker-java no protocolo confirmado (chunk -> finalize -> download).

`agent/` precisa entrar no sys.path pra `import app.tools.worker` funcionar
(app usa import relativo `from .. import config`, entao precisa ser
importado como pacote `app`, nao solto).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from app import config  # noqa: E402
from app.tools import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _worker_url_fixo(monkeypatch):
    monkeypatch.setattr(config, "WORKER_URL", "http://worker-fake:8080")


_AsyncClientReal = httpx.AsyncClient  # guarda a classe real ANTES de qualquer monkeypatch


def _client_mockado(handler):
    """Troca o AsyncClient real por um usando MockTransport — sem rede de verdade."""
    return _AsyncClientReal(transport=httpx.MockTransport(handler))


@pytest.mark.anyio
async def test_enviar_planilha_excel_manda_chunk_e_finalize_corretos(monkeypatch):
    # Arrange
    requisicoes = []

    def handler(request: httpx.Request) -> httpx.Response:
        requisicoes.append(request)
        if "/api/chunk/" in str(request.url):
            return httpx.Response(200, json={"ok": True})
        if "/api/finalize/" in str(request.url):
            return httpx.Response(200, json={"jobId": "ignorado-pelo-teste", "status": "FILA"})
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    payload = {"produtos": [{"nome": "Parafuso"}]}

    # Act
    resultado = await worker.enviar_planilha_excel(payload, uf="PA", cidade="Belem", regime="SIMPLES")

    # Assert: 1 chunk (payload pequeno) + 1 finalize
    caminhos = [str(r.url) for r in requisicoes]
    assert any("/api/chunk/" in c and c.endswith("/0") for c in caminhos)
    assert any("/api/finalize/" in c for c in caminhos)

    req_finalize = next(r for r in requisicoes if "/api/finalize/" in str(r.url))
    corpo_finalize = json.loads(req_finalize.content)
    assert corpo_finalize["sistema"] == "excel"
    assert corpo_finalize["uf"] == "PA"
    assert corpo_finalize["cidade"] == "Belem"
    assert corpo_finalize["regime"] == "SIMPLES"
    assert corpo_finalize["filename"] == "planilha.json"

    req_chunk = next(r for r in requisicoes if "/api/chunk/" in str(r.url))
    assert json.loads(req_chunk.content) == payload

    assert resultado["jobId"]  # sempre devolve um jobId, mesmo se o worker nao mandar


@pytest.mark.anyio
async def test_enviar_planilha_excel_fatia_payload_grande_em_varios_chunks(monkeypatch):
    # Arrange: forca um payload maior que o tamanho de chunk (reduzido so' para o teste)
    monkeypatch.setattr(worker, "TAMANHO_CHUNK", 50)

    requisicoes_chunk = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "/api/chunk/" in str(request.url):
            requisicoes_chunk.append(request)
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json={"jobId": "x"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    payload = {"produtos": [{"nome": f"Produto numero {i}"} for i in range(20)]}

    # Act
    await worker.enviar_planilha_excel(payload, uf="PA")

    # Assert: mais de um chunk foi enviado
    assert len(requisicoes_chunk) > 1
    # Reconstroi o corpo original a partir dos chunks, na ordem dos indices
    ordenados = sorted(requisicoes_chunk, key=lambda r: int(str(r.url).rsplit("/", 1)[-1]))
    corpo_reconstruido = b"".join(r.content for r in ordenados)
    assert json.loads(corpo_reconstruido) == payload


@pytest.mark.anyio
async def test_enviar_planilha_excel_worker_fora_do_ar(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusado", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    resultado = await worker.enviar_planilha_excel({"produtos": [{"nome": "x"}]}, uf="PA")

    assert resultado["erro"] == "motor_indisponivel"


@pytest.mark.anyio
async def test_enviar_planilha_excel_chunk_com_erro_para_antes_do_finalize(monkeypatch):
    chamadas_finalize = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "/api/chunk/" in str(request.url):
            return httpx.Response(500, text="deu ruim no chunk")
        chamadas_finalize.append(request)
        return httpx.Response(200, json={"jobId": "x"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    resultado = await worker.enviar_planilha_excel({"produtos": [{"nome": "x"}]}, uf="PA")

    assert resultado["erro"] == "falha_no_upload_do_chunk"
    assert not chamadas_finalize  # nunca chegou a chamar finalize


@pytest.mark.anyio
async def test_baixar_sql_resultado_salva_binario_em_disco(monkeypatch, tmp_path):
    conteudo_sql = b"INSERT INTO produto VALUES (1, 'teste');"

    def handler(request: httpx.Request) -> httpx.Response:
        assert "/api/download/" in str(request.url)
        return httpx.Response(200, content=conteudo_sql)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    destino = tmp_path / "saida" / "TabelasParaImportacao.sql"
    resultado = await worker.baixar_sql_resultado("job-123", destino)

    assert resultado["ok"] is True
    assert destino.read_bytes() == conteudo_sql
    assert resultado["tamanho_bytes"] == len(conteudo_sql)


@pytest.mark.anyio
async def test_obter_bytes_resultado_devolve_conteudo_sem_gravar_em_disco(monkeypatch):
    conteudo_sql = b"INSERT INTO produto VALUES (1, 'teste');"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=conteudo_sql)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    resultado = await worker.obter_bytes_resultado("job-123")

    assert resultado["ok"] is True
    assert resultado["conteudo"] == conteudo_sql


@pytest.mark.anyio
async def test_obter_bytes_resultado_migracao_nao_concluida_propaga_erro_do_worker(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="job nao encontrado ou nao concluido")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    resultado = await worker.obter_bytes_resultado("job-inexistente")

    assert resultado["erro"] == "resposta_de_erro"
    assert resultado["status"] == 404


@pytest.mark.anyio
async def test_obter_bytes_resultado_worker_fora_do_ar(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusado", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _client_mockado(handler))

    resultado = await worker.obter_bytes_resultado("job-123")

    assert resultado["erro"] == "motor_indisponivel"


@pytest.fixture
def anyio_backend():
    return "asyncio"
