"""Vetores de texto para a busca semantica do caderno.

Duas implementacoes, de proposito:

- `EmbedderLocal` roda um modelo ONNX multilingue na propria maquina
  (paraphrase-multilingual-MiniLM-L12-v2, 384 dimensoes, ~220 MB). Nao gasta
  token, nao depende do gateway — que e' justamente o componente que mais caiu
  nesta semana. Portugues e' primeira classe nesse modelo.
- `EmbedderLexical` e' o plano B sem download nenhum: hashing de n-gramas de
  caracter. Recupera menos bem que o neural, mas recupera; e' a diferenca entre
  a MIA responder pior e a MIA nao subir.

O plano B existe porque indexacao nao pode ser um ponto de falha novo: se o
modelo nao baixar, o pior aceitavel e' busca mais fraca, nunca agente fora do ar.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Protocol

import numpy as np

LOG = logging.getLogger(__name__)

MODELO_LOCAL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIM_LEXICAL = 512
_TOKEN = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    nome: str
    dim: int

    def vetorizar(self, textos: list[str]) -> np.ndarray:
        """Matriz (len(textos), dim) com linhas ja normalizadas em L2."""


def _normalizar(matriz: np.ndarray) -> np.ndarray:
    normas = np.linalg.norm(matriz, axis=1, keepdims=True)
    # Texto vazio gera vetor nulo; dividir por zero viraria NaN e contaminaria
    # a similaridade de TODOS os trechos, nao so' do vazio.
    normas[normas == 0] = 1.0
    return matriz / normas


class EmbedderLexical:
    """Hashing de n-gramas — deterministico, offline, sem dependencia externa."""

    nome = "lexical-hash-512"
    dim = DIM_LEXICAL

    @staticmethod
    def _fragmentos(texto: str) -> list[str]:
        palavras = _TOKEN.findall(texto.lower())
        # Palavra inteira pega o termo tecnico ("pgversao"); o trigrama de
        # caracteres pega variacao de grafia e flexao ("migracao"/"migracoes").
        trigramas = [p[i : i + 3] for p in palavras for i in range(max(1, len(p) - 2))]
        return palavras + trigramas

    def vetorizar(self, textos: list[str]) -> np.ndarray:
        matriz = np.zeros((len(textos), self.dim), dtype=np.float32)
        for linha, texto in enumerate(textos):
            for fragmento in self._fragmentos(texto):
                digest = hashlib.blake2b(fragmento.encode(), digest_size=4).digest()
                matriz[linha, int.from_bytes(digest, "big") % self.dim] += 1.0
        return _normalizar(matriz)


class EmbedderLocal:
    """fastembed (ONNX) com modelo multilingue. Carrega sob demanda."""

    nome = MODELO_LOCAL
    dim = 384

    def __init__(self) -> None:
        self._modelo = None

    def _carregar(self):
        if self._modelo is None:
            from fastembed import TextEmbedding  # noqa: PLC0415 — import caro

            self._modelo = TextEmbedding(model_name=MODELO_LOCAL)
        return self._modelo

    def vetorizar(self, textos: list[str]) -> np.ndarray:
        if not textos:
            return np.zeros((0, self.dim), dtype=np.float32)
        vetores = list(self._carregar().embed(textos))
        return _normalizar(np.array(vetores, dtype=np.float32))


def escolher_embedder(preferir_local: bool = True) -> Embedder:
    """Tenta o neural; cai no lexico se o modelo nao estiver disponivel."""
    if preferir_local:
        try:
            local = EmbedderLocal()
            local.vetorizar(["teste"])  # forca o download/carga aqui, nao no 1o chat
            return local
        except Exception as erro:  # noqa: BLE001 — qualquer falha cai no plano B
            LOG.warning(
                "Embedder local indisponivel (%s). Usando busca lexica — "
                "a recuperacao fica mais fraca, mas a MIA continua no ar.",
                erro,
            )
    return EmbedderLexical()
