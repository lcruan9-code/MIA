"""Indice vetorial dos trechos, em SQLite.

Por que SQLite e nao um banco vetorial de verdade: sao ~200 trechos. Um
produto escalar de 200x384 em numpy leva menos de um milissegundo — menos que
o overhead de falar com um servico externo. Trocar por Qdrant/Chroma aqui
seria complexidade sem ganho. O ponto de troca fica claro: quando a contagem
de trechos passar de alguns milhares, `buscar` vira consulta ANN e o resto do
codigo nao muda.

Reindexacao e' incremental por hash do texto: reiniciar o agente nao recalcula
embedding de trecho que nao mudou.
"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .embeddings import Embedder, escolher_embedder
from .lexico import BM25, fundir_rrf
from .trechos import Trecho

LOG = logging.getLogger(__name__)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS trechos (
    id      TEXT PRIMARY KEY,
    tipo    TEXT NOT NULL,
    titulo  TEXT NOT NULL,
    texto   TEXT NOT NULL,
    hash    TEXT NOT NULL,
    modelo  TEXT NOT NULL,
    vetor   BLOB NOT NULL
);
"""


@dataclass(frozen=True)
class Achado:
    trecho: Trecho
    escore: float


def _doc_para_bm25(trecho: Trecho) -> str:
    """Titulo pesa mais que corpo.

    Repetir o titulo e' a forma mais simples de dar peso de campo ao BM25.
    Sem isso, "Parametro do worker: pgVersao" competia em pe de igualdade
    com qualquer licao que mencionasse "versao" de passagem.
    """
    titulo_com_peso = " ".join([trecho.titulo] * 3)
    return "\n".join([titulo_com_peso, trecho.texto])


def _hash(texto: str) -> str:
    return hashlib.blake2b(texto.encode("utf-8"), digest_size=16).hexdigest()


class IndiceVetorial:
    def __init__(self, caminho: Path, embedder: Embedder | None = None) -> None:
        self.caminho = caminho
        self.embedder = embedder or escolher_embedder()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self._conexao = sqlite3.connect(caminho)
        self._conexao.execute(ESQUEMA)
        self._conexao.commit()
        self._cache: tuple[list[Trecho], np.ndarray, BM25] | None = None

    def fechar(self) -> None:
        self._conexao.close()

    def reindexar(self, trechos: list[Trecho]) -> dict[str, int]:
        """Sincroniza o indice com a lista atual. Devolve o que mudou."""
        atuais = {t.id: t for t in trechos}
        guardados = {
            linha[0]: (linha[1], linha[2])
            for linha in self._conexao.execute("SELECT id, hash, modelo FROM trechos")
        }

        remover = [i for i in guardados if i not in atuais]
        gravar = [
            t
            for t in trechos
            if guardados.get(t.id, (None, None)) != (_hash(t.para_prompt), self.embedder.nome)
        ]

        if remover:
            self._conexao.executemany(
                "DELETE FROM trechos WHERE id = ?", [(i,) for i in remover]
            )
        if gravar:
            vetores = self.embedder.vetorizar([t.para_prompt for t in gravar])
            self._conexao.executemany(
                "INSERT OR REPLACE INTO trechos (id, tipo, titulo, texto, hash, modelo, vetor)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        t.id, t.tipo, t.titulo, t.texto,
                        _hash(t.para_prompt), self.embedder.nome,
                        vetores[i].astype(np.float32).tobytes(),
                    )
                    for i, t in enumerate(gravar)
                ],
            )
        self._conexao.commit()
        self._cache = None
        return {"total": len(atuais), "recalculados": len(gravar), "removidos": len(remover)}

    def _carregar(self) -> tuple[list[Trecho], np.ndarray, BM25]:
        if self._cache is not None:
            return self._cache
        linhas = list(
            self._conexao.execute("SELECT id, tipo, titulo, texto, vetor FROM trechos")
        )
        trechos = [Trecho(id=l[0], tipo=l[1], titulo=l[2], texto=l[3]) for l in linhas]
        if trechos:
            matriz = np.vstack(
                [np.frombuffer(l[4], dtype=np.float32) for l in linhas]
            )
        else:
            matriz = np.zeros((0, self.embedder.dim), dtype=np.float32)
        self._cache = (trechos, matriz, BM25([_doc_para_bm25(t) for t in trechos]))
        return self._cache

    def buscar(self, consulta: str, k: int = 6, profundidade: int = 25) -> list[Achado]:
        """Busca hibrida: vetor denso + BM25, fundidos por RRF.

        `profundidade` e' quantos candidatos cada metodo contribui antes da
        fusao. Baixo demais e o termo exato nem chega na mesa; alto demais e a
        fusao vira ruido.
        """
        trechos, matriz, bm25 = self._carregar()
        if not trechos or not consulta.strip():
            return []

        alvo = self.embedder.vetorizar([consulta])[0]
        # Vetores ja normalizados: produto escalar E' a similaridade de cosseno.
        densos = matriz @ alvo
        lexicos = np.array(bm25.escores(consulta), dtype=np.float32)

        ranking_denso = list(np.argsort(-densos)[:profundidade])
        # BM25 zero significa "nenhum termo em comum" — entrar no ranking so'
        # por ordem de array daria ponto de RRF a trecho irrelevante.
        ranking_lexico = [i for i in np.argsort(-lexicos)[:profundidade] if lexicos[i] > 0]

        fundidos = fundir_rrf([ranking_denso, ranking_lexico])[:k]
        return [
            Achado(trecho=trechos[i], escore=float(ponto)) for i, ponto in fundidos
        ]

    def contar(self) -> int:
        return int(self._conexao.execute("SELECT COUNT(*) FROM trechos").fetchone()[0])
