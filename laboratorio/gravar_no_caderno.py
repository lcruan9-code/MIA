"""Leva o que o laboratorio aprendeu para o CADERNO da MIA.

Sem este passo o aprendizado fica so' no JSON e a MIA nunca ve. O caderno e'
append-only e o resumo dele entra no system prompt dela toda conversa.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agent"))

from app import caderno  # noqa: E402

FONTE = "laboratorio_banco_desconhecido"

# Licoes de METODO: valem para qualquer banco desconhecido, nao so' o do teste.
METODO = [
    (
        "mapeamento",
        "Coluna de sistema legado quase nunca tem o nome limpo: ela vem prefixada "
        "por tipo (x_desc, cd_cli, nm_fant, vl_total) ou sufixada por entidade "
        "(cod_cli, ref_fab). Comparar so' o nome inteiro contra o dicionario "
        "PERDE esses casos. Quebre o nome em tokens e compare token a token, "
        "preferindo o token especifico ao prefixo generico: 'x_desc' -> token "
        "'desc' -> campo nome. Medido: essa correcao sozinha subiu a acuracia de "
        "0.9259 para 0.963 no laboratorio.",
    ),
    (
        "mapeamento",
        "Prefixo generico (vl, vlr, dta, dt, nm, x) NUNCA identifica o campo "
        "sozinho. Quando duas colunas dividem o mesmo prefixo (vl1/vl2, "
        "dta1/dta2), resolva pelo DADO, nunca pelo numero: entre dois monetarios, "
        "o de media MAIOR e' preco_venda e o menor e' preco_custo; entre duas "
        "datas, a de media MAIOR e' vencimento e a menor e' emissao.",
    ),
    (
        "mapeamento",
        "Campo que vem vazio em toda a amostra nao deve ser mapeado por "
        "semelhanca de nome. Sem dado nao da' pra confirmar o significado — "
        "pergunte ao usuario ou descarte, nunca chute.",
    ),
    (
        "classificacao",
        "Para classificar tabela de nome ofuscado (tb_itm, cad_geral, reg_fin, "
        "sk_alm), procure FRAGMENTO no nome, nao nome exato: itm/item/prod = "
        "produto, cli/cad_geral/pessoa = cliente, alm/dep/estoq = estoque, "
        "fin/rec/titulo/dup = financeiro. Se o nome nao disser nada, conte "
        "quantas colunas batem com o dicionario de cada entidade.",
    ),
    (
        "validacao",
        "Nunca dar migracao por boa so' porque erros=0. Confira o VOLUME: "
        "registros migrados tem que bater com os lidos, menos as exclusoes "
        "conhecidas (CONSUMIDOR FINAL). Se ignorados == lidos, a migracao "
        "falhou inteira e o step ainda vai aparecer como OK.",
    ),
    (
        "geracao_sql",
        "O dump final so' pode conter DROP TABLE/CREATE TABLE das entidades que "
        "foram realmente migradas. Emitir o schema inteiro faz o cliente apagar "
        "produto/estoque/receber ao importar uma migracao so' de cliente.",
    ),
]


def main() -> int:
    resultado = json.loads(
        (Path(__file__).resolve().parent / "resultado_aprendizado.json").read_text("utf-8")
    )

    gravadas = 0
    for tipo, texto in METODO:
        caderno.anotar(tipo=tipo, texto=texto, fonte=FONTE)
        gravadas += 1

    # Sinonimos descobertos nesta rodada, um por linha para a MIA reusar.
    for u in resultado["knowledge_updates"]:
        caderno.anotar(
            tipo="sinonimo",
            texto=(
                f"Em origem desconhecida, a coluna '{u['sinonimo_novo']}' mapeia para "
                f"'{u['campo_destino']}' da entidade {u['entidade']}. "
                f"Como foi confirmado: {u['aprendido_com']}"
            ),
            fonte=FONTE,
            entidade=u["entidade"],
            campo_destino=u["campo_destino"],
            sinonimo=u["sinonimo_novo"],
        )
        gravadas += 1

    v = resultado["validation"]
    caderno.anotar(
        tipo="resultado_laboratorio",
        texto=(
            f"Laboratorio de banco desconhecido: mapping_accuracy={v['mapping_accuracy']}, "
            f"data_integrity_score={v['data_integrity_score']}, "
            f"{len(resultado['simulated_interactions'])} ambiguidades resolvidas pelo dado, "
            f"{len(resultado['knowledge_updates'])} sinonimos novos. "
            f"Migrados: {resultado['_contagens']}."
        ),
        fonte=FONTE,
    )
    gravadas += 1

    print(f"licoes gravadas no caderno: {gravadas}")
    print(f"tamanho do resumo no prompt: {len(caderno.resumo_para_prompt())} chars")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
