"""Teste cego: a MIA reconhece o sistema so' olhando o schema?

Inventa bancos a partir das tabelas reais de cada sistema, embaralha e checa
se o caderno aponta o dono certo. Mede o que foi ensinado, nao o que eu acho
que foi ensinado.

Uso: agent/.venv/Scripts/python.exe laboratorio/testar_identificacao.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agent"))

from app import caderno  # noqa: E402

SEMENTE = RAIZ / "caderno" / "semente"
RUIDO = [
    "usuarios", "logs", "config", "parametros", "auditoria",
    "sessoes", "permissoes", "temp_import", "backup_log",
]


def catalogo() -> dict[str, set[str]]:
    saida = {}
    for arq in SEMENTE.glob("*.json"):
        if arq.stem.startswith("_"):
            continue
        dados = json.loads(arq.read_text(encoding="utf-8"))
        tabelas = set(dados.get("tabelas_de_origem_conhecidas") or [])
        if tabelas:
            saida[arq.stem] = tabelas
    return saida


def identificar(tabelas_do_banco: set[str], cat: dict[str, set[str]]) -> list[tuple[str, float]]:
    """Score = fracao das tabelas conhecidas do sistema que aparecem no banco.

    Fracao, nao contagem bruta: senao sistema com muita tabela catalogada
    venceria sempre, so' por ter mais chance de coincidir.
    """
    placar = []
    for sistema, conhecidas in cat.items():
        acertos = len(conhecidas & tabelas_do_banco)
        if acertos:
            placar.append((sistema, round(acertos / len(conhecidas), 3)))
    return sorted(placar, key=lambda x: -x[1])


def main() -> int:
    cat = catalogo()
    rnd = random.Random(20260826)
    print(f"sistemas com tabelas catalogadas: {len(cat)}\n")

    acertos_top1 = acertos_top3 = testados = 0
    falhas = []

    for sistema, tabelas in sorted(cat.items()):
        if len(tabelas) < 4:
            continue  # pouca tabela: teste nao diria nada
        # Banco "novo": 70% das tabelas do sistema + ruido generico.
        amostra = set(rnd.sample(sorted(tabelas), max(3, int(len(tabelas) * 0.7))))
        banco = amostra | set(rnd.sample(RUIDO, 4))

        placar = identificar(banco, cat)
        top = [s for s, _ in placar[:3]]
        testados += 1
        if top[:1] == [sistema]:
            acertos_top1 += 1
        elif sistema in top:
            acertos_top3 += 1
        else:
            falhas.append((sistema, placar[:3]))

    print(f"testados            : {testados}")
    print(f"acertou em 1o lugar : {acertos_top1} ({acertos_top1 / testados:.0%})")
    print(f"acertou no top 3    : {acertos_top1 + acertos_top3} ({(acertos_top1 + acertos_top3) / testados:.0%})")
    if falhas:
        print(f"\nnao achou ({len(falhas)}):")
        for sistema, placar in falhas[:8]:
            print(f"  {sistema:14} -> apontou {placar}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
