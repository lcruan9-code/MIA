"""Reune tudo que a MIA sabe em trechos indexaveis.

Fontes, todas ja existentes — isto aqui nao inventa conhecimento, so' torna
buscavel o que estava espalhado:

- secoes situacionais do prompt de identidade (fluxo de banco, print, etc.)
- sementes do caderno: um trecho por sistema de origem conhecido
- parametros do worker extraidos do codigo Java (_worker_parametros.json)
- regras gerais e licoes aprendidas no caderno
- dicionario vivo de sinonimos de coluna
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .. import caderno, config


@dataclass(frozen=True)
class Trecho:
    id: str
    tipo: str
    titulo: str
    texto: str

    @property
    def para_prompt(self) -> str:
        return f"[{self.tipo}] {self.titulo}\n{self.texto}".strip()


def _resumir_json(dados: object, limite: int = 1400) -> str:
    texto = json.dumps(dados, ensure_ascii=False, indent=1)
    return texto if len(texto) <= limite else texto[:limite] + "\n...(truncado)"


def _das_secoes_do_prompt(prompt: str) -> list[Trecho]:
    from ..prompt_secoes import secoes_situacionais  # noqa: PLC0415 — evita ciclo

    return [
        Trecho(id=f"prompt:{s.titulo}", tipo="regra", titulo=s.titulo, texto=s.corpo)
        for s in secoes_situacionais(prompt)
    ]


def _das_sementes() -> list[Trecho]:
    pasta: Path = config.CADERNO_DIR / "semente"
    if not pasta.exists():
        return []
    saida = []
    for arquivo in sorted(pasta.glob("*.json")):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        nome = arquivo.stem
        # `_geral` e `_worker_parametros` sao grandes e heterogeneos: um trecho
        # por item recupera melhor que um bloco unico que casa com tudo.
        if nome == "_worker_parametros":
            saida.extend(_dos_parametros_do_worker(dados))
            continue
        if nome == "_geral":
            saida.extend(_das_regras_gerais(dados))
            continue
        saida.append(
            Trecho(
                id=f"sistema:{nome}",
                tipo="sistema",
                titulo=f"Sistema de origem: {dados.get('sistema', nome)}",
                texto=_resumir_json(dados),
            )
        )
    return saida


def _dos_parametros_do_worker(dados: dict) -> list[Trecho]:
    regra = dados.get("regra", "")
    saida = []
    for p in dados.get("parametros", []):
        automatico = (
            "O WORKER RESOLVE ISSO SOZINHO — nao pergunte ao usuario."
            if p.get("automatico")
            else "Precisa vir do usuario ou de uma ferramenta."
        )
        saida.append(
            Trecho(
                id=f"worker:{p['parametro']}",
                tipo="parametro_do_worker",
                titulo=f"Parametro do worker: {p['parametro']}",
                texto=f"{p['descricao']}\n{automatico}\nFonte: {p.get('onde','')}\n{regra}",
            )
        )
    return saida


def _das_regras_gerais(dados: dict) -> list[Trecho]:
    saida = []
    for indice, regra in enumerate(dados.get("regras", []) or []):
        if isinstance(regra, dict):
            titulo = regra.get("titulo") or regra.get("regra") or f"regra {indice}"
            texto = _resumir_json(regra, 800)
        else:
            titulo, texto = f"regra {indice}", str(regra)
        saida.append(
            Trecho(id=f"geral:{indice}", tipo="regra_geral", titulo=str(titulo)[:80], texto=texto)
        )
    return saida


def _das_licoes(limite: int = 120) -> list[Trecho]:
    saida = []
    for indice, licao in enumerate(caderno.ler_licoes(limite=limite)):
        texto = str(licao.get("texto") or "").strip()
        if not texto:
            continue
        sistema = licao.get("sistema") or "geral"
        saida.append(
            Trecho(
                id=f"licao:{licao.get('quando', indice)}:{indice}",
                tipo="licao",
                titulo=f"Licao aprendida ({sistema}): {licao.get('tipo', '')}",
                texto=texto,
            )
        )
    return saida


def _do_dicionario() -> list[Trecho]:
    from .. import dicionario  # noqa: PLC0415

    try:
        dic = dicionario.carregar()
    except Exception:  # noqa: BLE001 — dicionario ausente nao pode derrubar o indice
        return []
    saida = []
    for entidade, sinonimos in (dic.get("sinonimos") or {}).items():
        saida.append(
            Trecho(
                id=f"dicionario:{entidade}",
                tipo="dicionario",
                titulo=f"Sinonimos de coluna para {entidade}",
                texto=_resumir_json(sinonimos),
            )
        )
    return saida


def coletar(prompt_identidade: str) -> list[Trecho]:
    """Todos os trechos indexaveis, sem duplicar id."""
    juntos = (
        _das_secoes_do_prompt(prompt_identidade)
        + _das_sementes()
        + _das_licoes()
        + _do_dicionario()
    )
    vistos: dict[str, Trecho] = {}
    for trecho in juntos:
        vistos.setdefault(trecho.id, trecho)
    return list(vistos.values())
