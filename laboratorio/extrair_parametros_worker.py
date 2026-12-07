"""Extrai do worker-java os PARAMETROS que a MIA pode controlar, com o que o
comentario do codigo diz sobre cada um.

Por que existe: em 2026-08-27 a MIA perguntou ao usuario a versao do PostgreSQL
e ele respondeu "nao sei" — enquanto o worker tinha, em texto, no proprio
codigo:

    String pgVersao;  // override da versao Postgres (vazio = auto-detecta do header)

O conhecimento estava la e ela nao tinha. Perguntar o que o motor ja resolve
sozinho e' o pior tipo de rodada perdida: custa tempo real do usuario e ainda
faz ele se sentir cobrado por um dado que a maquina tem.

Roda offline, le apenas fonte Java, e grava no caderno. Nao chama modelo.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "agent"))

from infrastructure.drivers.catalogo import WORKER_JAVA_LIB  # noqa: E402

SRC = WORKER_JAVA_LIB.parent / "src" / "br" / "com" / "lcsistemas" / "syspdv"
DESTINO = RAIZ / "caderno" / "semente" / "_worker_parametros.json"

# `String pgVersao;      // override da versao Postgres (vazio = auto-detecta)`
# `\s*//` cruzaria a quebra de linha e colaria num campo o comentario de
# DUAS linhas abaixo — foi assim que a variavel local `isCustom` entrou no
# caderno descrita como "1) Comentario textual". O `[ 	]*` prende o
# comentario a MESMA linha da declaracao.
CAMPO_COM_COMENTARIO = re.compile(
    r"^[ 	]*(?:private[ 	]+|static[ 	]+)?(?:final[ 	]+)?"
    r"(String|int|long|boolean|double)[ 	]+(\w+)[ 	]*"
    r"(?:=[ 	]*(?P<valor>[^;]+))?;[ 	]*//[ 	]*(.+?)[ 	]*$",
    re.MULTILINE,
)

# Variavel local disfarcada de campo: inicializador com expressao. Campo de
# configuracao recebe literal ("", 0, false), nunca `buf[0] == 'P' && ...`.
INICIALIZADOR_DE_EXPRESSAO = re.compile(r"[=&|<>!]=|&&|\|\||\(|\[")
# Javadoc de uma linha acima do campo: /** ... */\n private String x = "";
JAVADOC_ANTES = re.compile(
    r"/\*\*(?P<doc>[^;]*?)\*/\s*"
    r"private\s+(?:final\s+)?(?:String|int|long|boolean|double)\s+(?P<nome>\w+)\s*[=;]",
    re.DOTALL,
)

# Frases que denunciam comportamento automatico do motor — o que a MIA
# PRECISA saber para nao perguntar ao usuario.
SINAIS_DE_AUTOMATICO = (
    "auto-detecta", "auto detecta", "detecta do header", "vazio = ",
    "opcional", "default", "padrao", "sozinho",
)

ARQUIVOS = (
    "AppWorker.java",
    "config/MigracaoConfig.java",
    "postgres/DetectorPostgres.java",
    "postgres/GerenciadorPostgres.java",
)


def _ler_fonte(caminho: Path) -> str:
    """Fonte Java do worker e' legado: parte em UTF-8, parte em cp1252.

    Ler tudo como UTF-8 com errors=ignore transformava "MAIUSCULAS" em
    "MAI?SCULAS" no caderno — e a MIA aprenderia o texto corrompido.
    """
    bruto = caminho.read_bytes()
    for codec in ("utf-8", "cp1252", "latin-1"):
        try:
            return bruto.decode(codec)
        except UnicodeDecodeError:
            continue
    return bruto.decode("latin-1", errors="replace")


def _limpar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.replace("*", " ")).strip()


def _e_automatico(descricao: str) -> bool:
    baixo = descricao.lower()
    return any(sinal in baixo for sinal in SINAIS_DE_AUTOMATICO)


def extrair() -> list[dict]:
    achados: dict[str, dict] = {}
    for relativo in ARQUIVOS:
        caminho = SRC / relativo
        if not caminho.exists():
            continue
        texto = _ler_fonte(caminho)

        for achado in CAMPO_COM_COMENTARIO.finditer(texto):
            valor = achado.group("valor") or ""
            if INICIALIZADOR_DE_EXPRESSAO.search(valor):
                continue
            nome = achado.group(2)
            achados.setdefault(
                nome,
                {"parametro": nome, "onde": relativo,
                 "descricao": _limpar(achado.group(4))},
            )
        for achado in JAVADOC_ANTES.finditer(texto):
            # Javadoc e' mais descritivo que comentario de fim de linha: sobrepoe.
            nome = achado.group("nome")
            achados[nome] = {
                "parametro": nome,
                "onde": relativo,
                "descricao": _limpar(achado.group("doc")),
            }

    saida = []
    for dado in achados.values():
        if not dado["descricao"]:
            continue
        dado["automatico"] = _e_automatico(dado["descricao"])
        saida.append(dado)
    return sorted(saida, key=lambda d: d["parametro"])


def main() -> int:
    parametros = extrair()
    automaticos = [p for p in parametros if p["automatico"]]

    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(
        json.dumps(
            {
                "sistema": "_worker_parametros",
                "titulo": "Parametros do worker-java e o que ele resolve sozinho",
                "fonte": "extraido do codigo Java em " + str(SRC),
                "regra": (
                    "Antes de PERGUNTAR um parametro ao usuario, verifique aqui se o "
                    "worker ja o resolve sozinho. Parametro com automatico=true so' "
                    "deve ser perguntado quando o automatico FALHAR."
                ),
                "parametros": parametros,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(parametros)} parametros -> {DESTINO}")
    print(f"{len(automaticos)} sao automaticos (a MIA nao deve perguntar):")
    for p in automaticos:
        print(f"  - {p['parametro']}: {p['descricao'][:90]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
