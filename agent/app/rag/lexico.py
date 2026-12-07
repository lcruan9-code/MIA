"""BM25 sobre os mesmos trechos, para casar TERMO EXATO.

Existe porque so' vetor denso nao resolve. Medido em 2026-08-27 com o indice
real: a pergunta "qual versao do postgres devo perguntar?" colocou o trecho
`worker:pgVersao` — a resposta literal — em 34o lugar de 193, escore 0.20.
Modelo de parafrase e' bom em "isto quer dizer a mesma coisa" e ruim em "isto
contem exatamente este identificador". Migracao e' cheia de identificador:
pgVersao, CSOSN, id_cidade, ODS 11.2.

Entao os dois rodam e as listas se fundem por RRF (Reciprocal Rank Fusion):
soma de 1/(k+posicao) em cada ranking. RRF dispensa calibrar escore entre
metodos de escala diferente — so' a ordem importa.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

# camelCase e snake_case viram tokens separados: `pgVersao` casa com uma
# pergunta que diz "versao do pg", e `id_cidade` com "cidade".
_QUEBRA_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TOKEN = re.compile(r"[a-z0-9]+")

K1 = 1.5
B = 0.75


def tokenizar(texto: str) -> list[str]:
    sem_camel = _QUEBRA_CAMEL.sub(" ", texto)
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", sem_camel) if unicodedata.category(c) != "Mn"
    )
    return _TOKEN.findall(sem_acento.lower())


class BM25:
    def __init__(self, documentos: list[str]) -> None:
        self.docs = [Counter(tokenizar(d)) for d in documentos]
        self.tamanhos = [sum(c.values()) for c in self.docs]
        self.media = (sum(self.tamanhos) / len(self.tamanhos)) if self.tamanhos else 0.0
        frequencia_em_docs: Counter[str] = Counter()
        for doc in self.docs:
            frequencia_em_docs.update(doc.keys())
        total = len(self.docs) or 1
        self.idf = {
            termo: math.log(1 + (total - n + 0.5) / (n + 0.5))
            for termo, n in frequencia_em_docs.items()
        }

    def escores(self, consulta: str) -> list[float]:
        termos = tokenizar(consulta)
        saida = []
        for doc, tamanho in zip(self.docs, self.tamanhos):
            escore = 0.0
            for termo in termos:
                freq = doc.get(termo)
                if not freq:
                    continue
                norma = 1 - B + B * (tamanho / self.media if self.media else 1)
                escore += self.idf.get(termo, 0.0) * (freq * (K1 + 1)) / (freq + K1 * norma)
            saida.append(escore)
        return saida


def fundir_rrf(rankings: list[list[int]], k: int = 5) -> list[tuple[int, float]]:
    """Recebe listas de indices ja ordenadas por relevancia; devolve a fusao.

    k=5 e' baixo de proposito. O valor classico da literatura (60) supoe
    listas de milhares de resultados; sobre 200 trechos ele achata tudo —
    medido: 1/61 contra 1/85 entre o 1o e o 25o colocado, diferenca pequena
    demais para um acerto lexico forte vencer. Com k=5 o topo de cada lista
    pesa de verdade, que e' o que queremos quando o BM25 acha o termo exato.
    """
    pontos: dict[int, float] = {}
    for ranking in rankings:
        for posicao, indice in enumerate(ranking):
            pontos[indice] = pontos.get(indice, 0.0) + 1.0 / (k + posicao + 1)
    return sorted(pontos.items(), key=lambda par: -par[1])
