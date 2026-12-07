"""Caderno de anotacoes da MIA — a memoria evolutiva.

Duas metades, deliberadamente separadas:

  semente/    conhecimento EXTRAIDO do que ja existe (352 Steps, pasta SKILL/,
              memorias reference_<sistema>.md). Escrito por humano/bootstrap,
              a MIA so le.
  aprendido/  o que a MIA descobriu sozinha durante as sessoes. So a MIA escreve.

A separacao e' o que impede a memoria de virar caixa preta: da' sempre pra
responder "isso a MIA aprendeu ou alguem ensinou?".
"""
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

SEMENTE = config.CADERNO_DIR / "semente"
APRENDIDO = config.CADERNO_DIR / "aprendido"
ARQ_LICOES = APRENDIDO / "licoes.jsonl"

_SLUG_INVALIDO = re.compile(r"[^a-z0-9_-]+")


def garantir_estrutura() -> None:
    SEMENTE.mkdir(parents=True, exist_ok=True)
    APRENDIDO.mkdir(parents=True, exist_ok=True)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(valor: str) -> str:
    """Normaliza um nome de sistema para uso seguro como nome de arquivo."""
    sem_acento = unicodedata.normalize("NFKD", valor).encode("ascii", "ignore").decode()
    limpo = _SLUG_INVALIDO.sub("-", sem_acento.strip().lower()).strip("-_")
    return limpo[:60] or "desconhecido"


def anotar(tipo: str, texto: str, sistema: str | None = None, fonte: str = "sessao_chat", **extra: Any) -> dict:
    """Registra uma licao aprendida. Append-only: nada e' sobrescrito nem apagado."""
    garantir_estrutura()
    entrada = {
        "quando": _agora(),
        "tipo": tipo,
        "sistema": sistema,
        "texto": texto,
        "fonte": fonte,
        **extra,
    }
    with ARQ_LICOES.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
    return entrada


def retificar(quando: str, texto: str, sistema: str | None = None,
              fonte: str = "sessao_chat") -> dict:
    """Marca uma licao anterior como errada, sem apagar nada.

    Append-only protege o historico, mas sozinho vira armadilha: uma conclusao
    errada tomada num dia ruim volta como verdade para sempre. Aconteceu em
    2026-08-27 com o LC Web — a MIA anotou "o pacote lcweb e' de SAIDA, nao le
    banco LC Web", conclusao tirada de uma semente que estava errada. Corrigida
    a semente, ela CONTINUOU recusando a migracao, porque a propria licao dela
    ainda dizia que nao dava.

    A retificacao e' uma linha NOVA apontando para a antiga. O arquivo continua
    so' crescendo, o historico continua auditavel, e `ler_licoes` para de
    entregar a versao superada a quem pergunta.
    """
    return anotar(
        tipo="retificacao",
        texto=texto,
        sistema=sistema,
        fonte=fonte,
        retifica=quando,
    )


def _carregar_licoes() -> list[dict]:
    if not ARQ_LICOES.exists():
        return []
    itens: list[dict] = []
    with ARQ_LICOES.open("r", encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha:
                continue
            try:
                itens.append(json.loads(linha))
            except json.JSONDecodeError:
                continue  # linha corrompida nao derruba a leitura do caderno
    return itens


def ler_licoes(sistema: str | None = None, limite: int = 50) -> list[dict]:
    """Licoes validas: as retificadas nao voltam, so' a correcao que as substitui."""
    todas = _carregar_licoes()
    superadas = {i["retifica"] for i in todas if i.get("retifica")}
    itens = [
        i
        for i in todas
        if i.get("quando") not in superadas
        and not (sistema and (i.get("sistema") or "").lower() != sistema.lower())
    ]
    return itens[-limite:]


def ler_semente(sistema: str) -> dict | None:
    """Conhecimento previo sobre um sistema de origem, se ja documentado."""
    arq = SEMENTE / f"{_slug(sistema)}.json"
    if not arq.exists():
        return None
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def sistemas_conhecidos() -> list[str]:
    """Sistemas de origem documentados.

    Arquivos com prefixo '_' sao transversais (regras gerais), nao sistemas.
    """
    if not SEMENTE.exists():
        return []
    return sorted(p.stem for p in SEMENTE.glob("*.json") if not p.stem.startswith("_"))


def ler_regras_gerais() -> list[dict]:
    """Regras que valem para qualquer sistema de origem."""
    arq = SEMENTE / "_geral.json"
    if not arq.exists():
        return []
    try:
        return json.loads(arq.read_text(encoding="utf-8")).get("regras", [])
    except json.JSONDecodeError:
        return []


def resumo_para_prompt(limite_licoes: int = 12) -> str:
    """Bloco curto injetado no system prompt.

    Curto de proposito: caderno inteiro no prompt estoura contexto de modelo free
    e enterra o que importa. A MIA busca o detalhe via ferramenta quando precisa.
    """
    conhecidos = sistemas_conhecidos()
    partes = []
    if conhecidos:
        partes.append("Sistemas de origem ja documentados: " + ", ".join(conhecidos) + ".")
    else:
        partes.append("Nenhum sistema documentado no caderno ainda.")

    gerais = ler_regras_gerais()
    if gerais:
        partes.append("\nRegras que valem para qualquer migracao (use a ferramenta do caderno para o detalhe):")
        for r in gerais:
            partes.append(f"- {r.get('assunto')}: {r.get('regra')}")

    recentes = ler_licoes(limite=limite_licoes)
    if recentes:
        partes.append("\nAnotacoes recentes:")
        for lic in recentes:
            alvo = f"[{lic.get('sistema')}] " if lic.get("sistema") else ""
            partes.append(f"- {alvo}{lic.get('texto')}")
    return "\n".join(partes)
