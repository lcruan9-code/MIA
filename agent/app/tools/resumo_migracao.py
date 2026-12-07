"""Le o log dos steps e diz o que REALMENTE entrou no destino.

Existe por causa de um modo de falha que ja' passou duas vezes:

    [ReceberStep] ✓ ins=0 ign=10 err=0

O step marca OK porque `err=0`. Mas dez contas a receber foram lidas e as dez
foram descartadas — o destino nao recebeu nada. Em 2026-08-26 aconteceu com
CLIENTE (19 lidos, 19 descartados, "sucesso"); em 2026-08-27 com RECEBER, numa
migracao que todo mundo deu por concluida.

`erros=0` nao e' sinal de sucesso. `inseridos > 0` e'. E quando uma entidade le
registros e insere zero, isso e' um ALERTA que tem que subir para a tela — nao
ficar num log que ninguem abre.
"""
from __future__ import annotations

import re
from typing import Any

# [ProdutoStep] ✓ ins=377 ign=0 err=0
LINHA_STEP = re.compile(
    r"\[(?P<step>\w+)\]\s*[^\w]*\s*ins=(?P<ins>\d+)\s+ign=(?P<ign>\d+)\s+err=(?P<err>\d+)"
)

# [Causa] [ProdutoStep] Erro procod=1: Data conversion error converting ''
# O worker publica a causa DISTINTA de cada aviso de step (ja' deduplicada).
# Sem isso so' chegava o contador: "err=42" sem uma palavra sobre o porque.
LINHA_CAUSA = re.compile(r"\[Causa\]\s*(?P<causa>.+?)\s*$")


def resumir(logs: list[str]) -> dict[str, Any]:
    """Digest dos steps a partir do log bruto. Vazio se o log nao tiver steps."""
    por_step: dict[str, dict[str, int]] = {}
    causas: list[str] = []
    for linha in logs:
        texto = str(linha)
        causa = LINHA_CAUSA.search(texto)
        if causa is not None:
            motivo = causa.group("causa")
            if motivo not in causas:
                causas.append(motivo)
            continue
        achado = LINHA_STEP.search(texto)
        if achado is None:
            continue
        # Cada step aparece duas vezes no log (execucao + resumo); a ultima manda.
        por_step[achado.group("step")] = {
            "inseridos": int(achado.group("ins")),
            "ignorados": int(achado.group("ign")),
            "erros": int(achado.group("err")),
        }

    if not por_step:
        return {}

    inseridos = sum(s["inseridos"] for s in por_step.values())
    ignorados = sum(s["ignorados"] for s in por_step.values())
    erros = sum(s["erros"] for s in por_step.values())
    total_proc = inseridos + ignorados
    taxa_eficiencia = round(inseridos / total_proc, 4) if total_proc > 0 else 1.0

    # Alerta: leu registro e nao inseriu NENHUM. Step que nao leu nada
    # (ins=0 ign=0) so' significa que a origem nao tem aquela entidade.
    alertas = [
        {
            "step": nome,
            "ignorados": dados["ignorados"],
            "motivo": (
                f"{nome} leu {dados['ignorados']} registro(s) e inseriu 0. "
                "O step marcou OK porque nao houve erro, mas o destino nao "
                "recebeu nada dessa entidade."
            ),
        }
        for nome, dados in por_step.items()
        if dados["ignorados"] > 0 and dados["inseridos"] == 0
    ]
    # Descarte parcial tambem merece nota, com peso menor.
    parciais = [
        {"step": nome, "inseridos": d["inseridos"], "ignorados": d["ignorados"]}
        for nome, d in por_step.items()
        if d["ignorados"] > 0 and d["inseridos"] > 0
    ]

    veredito = _veredito(inseridos, alertas, erros, ignorados)

    return {
        "steps": por_step,
        "total_inseridos": inseridos,
        "total_ignorados": ignorados,
        "total_erros": erros,
        "taxa_eficiencia": taxa_eficiencia,
        "alertas": alertas,
        "causas_dos_erros": causas,
        "descartes_parciais": parciais,
        "veredito": veredito,
    }


def _veredito(inseridos: int, alertas: list[dict], erros: int, ignorados: int = 0) -> str:
    if erros > 0:
        return "com_erros"
    if inseridos == 0 and ignorados > 0:
        return "nada_migrado"
    if inseridos == 0 and ignorados == 0:
        return "origem_vazia"
    if alertas:
        return "concluida_com_perdas"
    return "concluida"


def _frase_com_erros(resultado: dict[str, Any]) -> str:
    """O que fazer quando step falhou — nao apenas o que nao dizer.

    A versao anterior parava em "nao apresente como concluida". Isso evita a
    mentira, mas deixa o usuario parado: ele ve que deu errado e nao sabe o que
    fazer, e a MIA tambem nao, porque a causa nao chegava ate ela. Agora a causa
    vem no digest, entao a instrucao pode cobrar acao.
    """
    falhos = sorted(
        (n for n, d in resultado.get("steps", {}).items() if d["erros"] > 0),
        key=lambda n: -resultado["steps"][n]["erros"],
    )
    detalhe = ", ".join(
        f"{n} ({resultado['steps'][n]['erros']} erro(s), {resultado['steps'][n]['inseridos']} inserido(s))"
        for n in falhos
    ) or "steps nao identificados"
    causas = resultado.get("causas_dos_erros") or []
    porque = (" Causa relatada pelo worker: " + " | ".join(causas[:3]) + ".") if causas else (
        " O worker nao publicou a causa; peca o log completo antes de concluir qualquer coisa."
    )
    return (
        f"FALHOU EM PARTE: {detalhe}.{porque} "
        "NAO apresente como concluida e NAO libere o download como se estivesse certo. "
        "Explique ao usuario, em uma frase, o que deixou de entrar e por que. "
        "Se a causa for de dado da origem (campo vazio, valor invalido), diga qual campo. "
        "Depois OFERECA uma saida concreta e pergunte qual ele quer — "
        "por exemplo: repetir a migracao sem a entidade que falhou, seguir com o que entrou, "
        "ou parar para corrigir a origem. Nunca encerre o assunto sem essa pergunta."
    )


def frase(resultado: dict[str, Any]) -> str:
    """Uma linha em portugues para a MIA nao ter que inventar o resumo."""
    if not resultado:
        return ""
    total = resultado.get("total_inseridos", 0)
    alertas = resultado.get("alertas", [])
    veredito = resultado.get("veredito", "")
    taxa = resultado.get("taxa_eficiencia", 1.0)
    pct = round(taxa * 100, 1)

    if veredito == "nada_migrado":
        return "FALHA CRITICA: NADA foi inserido no destino (100% de descarte). Nao diga que deu certo nem libere o download."
    if veredito == "origem_vazia":
        return "Nenhum registro foi processado pelos steps (origem vazia ou steps nao executados)."
    if veredito == "com_erros":
        return _frase_com_erros(resultado)
    if alertas:
        nomes = ", ".join(f"{a['step']} ({a['ignorados']} descartados)" for a in alertas)
        return (
            f"{total} registro(s) inseridos (eficiencia {pct}%), MAS estas entidades entraram vazias: "
            f"{nomes}. AVISE o usuario — nao apresente como sucesso limpo."
        )
    if resultado.get("descartes_parciais"):
        return f"{total} registro(s) inseridos com sucesso (eficiencia {pct}%)."
    return f"{total} registro(s) inseridos, sem descarte."

