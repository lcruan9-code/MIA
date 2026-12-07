"""Corta o prompt de identidade em secoes e diz quais sao inegociaveis.

Motivo: o prompt cresceu para 16 mil caracteres e ia inteiro em TODA rodada de
ferramenta. Duas consequencias medidas em 2026-08-27:

1. Custo. `Total In: 11.235` por chamada, quase tudo prompt reenviado. Numa
   migracao com 6 rodadas isso e' o mesmo texto pago seis vezes.
2. Perda de instrucao. Quanto mais longo o prompt, mais o modelo escorrega em
   regra do meio — a MIA voltou a pedir resposta digitada depois de a regra dos
   cartoes ja estar escrita.

A solucao nao e' cortar regra, e' separar por natureza:

- NUCLEO: identidade e regra de comportamento que vale em toda conversa. Vai
  sempre, inteiro, e encolhe o suficiente para o modelo nao perder de vista.
- SITUACIONAL: conhecimento que so' importa quando o assunto aparece (fluxo de
  banco, print de tela, regras adaptativas). Vira trecho indexado e volta por
  busca semantica so' quando e' relevante.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Cabecalho: linha curta cuja parte fora de parenteses nao tem minuscula.
# "BANCO DE ORIGEM (.fdb/.fbk)" e' cabecalho; "- Pergunte a UF" nao e'.
_PARENTESES = re.compile(r"\([^)]*\)")
_TEM_LETRA = re.compile(r"[A-Za-zÀ-ÿ]")


@dataclass(frozen=True)
class Secao:
    titulo: str
    corpo: str
    nucleo: bool

    @property
    def texto(self) -> str:
        return f"{self.titulo}\n{self.corpo}".strip()


# Regra de comportamento que a MIA nao pode perder de vista em NENHUM turno.
# Mexer aqui e' decisao de produto, nao de performance: tirar uma secao daqui
# para economizar token e' exatamente como a instrucao dos cartoes se perdeu.
NUCLEO = frozenset(
    {
        "COMO VOCE TRABALHA",
        "LIMITES QUE VOCE RESPEITA",
        "TODA PERGUNTA DE RESPOSTA FECHADA VAI COMO CARTAO",
        "NAO PERGUNTE O QUE VOCE CONSEGUE DESCOBRIR",
        "DUAS PERGUNTAS OBRIGATORIAS ANTES DE QUALQUER MIGRACAO",
        # A segunda das duas perguntas virou secao propria no texto; sem ela aqui,
        # o nucleo mandaria perguntar cidade/UF e esqueceria o custo zerado.
        "2) O QUE FAZER COM PRECO DE CUSTO ZERADO",
        "CONFERIR O RESULTADO ANTES DE DIZER QUE DEU CERTO",
        "COMO VOCE PERGUNTA (CARTOES CLICAVEIS)",
        "REGRAS DO BLOCO",
        "UMA PERGUNTA POR VEZ",
        "SEU CADERNO",
    }
)


def e_cabecalho(linha: str) -> bool:
    if not linha or linha[0].isspace() or len(linha) > 90:
        return False
    sem_parenteses = _PARENTESES.sub("", linha).strip()
    if len(sem_parenteses) < 6 or not _TEM_LETRA.search(sem_parenteses):
        return False
    return sem_parenteses == sem_parenteses.upper()


def fatiar(prompt: str) -> tuple[str, list[Secao]]:
    """Devolve (preambulo, secoes). O preambulo e' o texto antes do 1o cabecalho."""
    preambulo: list[str] = []
    secoes: list[Secao] = []
    titulo: str | None = None
    corpo: list[str] = []

    def fechar() -> None:
        if titulo is not None:
            secoes.append(
                Secao(titulo=titulo, corpo="\n".join(corpo).strip(), nucleo=titulo in NUCLEO)
            )

    for linha in prompt.splitlines():
        if e_cabecalho(linha):
            fechar()
            titulo, corpo = linha.strip(), []
        elif titulo is None:
            preambulo.append(linha)
        else:
            corpo.append(linha)
    fechar()

    return "\n".join(preambulo).strip(), secoes


def montar_nucleo(prompt: str) -> str:
    """O que vai em toda rodada: preambulo + secoes marcadas como nucleo."""
    preambulo, secoes = fatiar(prompt)
    partes = [preambulo] + [s.texto for s in secoes if s.nucleo]
    return "\n\n".join(p for p in partes if p)


def secoes_situacionais(prompt: str) -> list[Secao]:
    """O que so' volta quando a busca semantica achar relevante."""
    return [s for _, s in [(0, s) for s in fatiar(prompt)[1]] if not s.nucleo]
