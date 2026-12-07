"""Corrige o bloco `origem` das sementes lendo o RegistroSistemas do worker.

Por que existe: a extracao original inferia o SGBD pelo pacote Java pai, com
rotulo "herdado do pacote syspdv". Para `lcweb` isso deu errado de um jeito
caro — a semente dizia "Firebird / SQL Server" e "Saida, nao entrada", quando o
worker registra:

    MAP.put("lcweb", new Origem("postgres", "public", "postgres"));

e o pacote tem 13 steps de ENTRADA (produto, cliente, fornecedor, receber...).
Eu tinha confundido o LC Web como ORIGEM com a feature de SAIDA
`exportacaoTabelas.xml`, que e' outra coisa.

O efeito no uso real: a MIA leu o caderno certinho, concluiu que nao dava para
migrar do LC Web e travou o usuario. Nao foi alucinacao — foi dado errado. Por
isso a correcao vem do RegistroSistemas, que e' o registro autoritativo do
worker, e nao de heuristica sobre nome de pacote.

Sistema que NAO estiver no MAP mantem o que ja tinha: ausencia ali significa
"o worker resolve por outro caminho" (Firebird direto, por exemplo), nao
"origem desconhecida".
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

REGISTRO = (
    WORKER_JAVA_LIB.parent / "src" / "br" / "com" / "lcsistemas" / "syspdv"
    / "config" / "RegistroSistemas.java"
)
SEMENTES = RAIZ / "caderno" / "semente"

# MAP.put("lcweb", new Origem("postgres", "public", "postgres"));
LINHA_MAP = re.compile(
    r'MAP\.put\(\s*"(?P<chave>[\w_]+)"\s*,\s*new\s+Origem\(\s*'
    r'"(?P<tipo>[\w]*)"\s*,\s*"(?P<schema>[^"]*)"\s*,\s*"(?P<banco>[^"]*)"'
)

DESCRICAO = {
    "postgres": "PostgreSQL restaurado em container Docker (pg_restore).",
    "sqlserver": "SQL Server restaurado em container Docker (.bak/.mdf).",
    "mysql": "MySQL restaurado em container Docker.",
    "mysqldump": "Dump MySQL (.sql) importado em container Docker.",
    "excel": "Planilha Excel, sem banco de origem.",
    "firebird": "Firebird lido direto do arquivo, por engine compativel com o ODS.",
}


def ler_registro() -> dict[str, dict[str, str]]:
    texto = REGISTRO.read_bytes().decode("utf-8", errors="replace")
    return {
        m.group("chave"): {
            "tipo_origem": m.group("tipo"),
            "schema": m.group("schema"),
            "banco": m.group("banco"),
        }
        for m in LINHA_MAP.finditer(texto)
    }


def main() -> int:
    registro = ler_registro()
    if not registro:
        print(f"Nao consegui ler {REGISTRO}", file=sys.stderr)
        return 1

    corrigidos = []
    for chave, origem in sorted(registro.items()):
        arquivo = SEMENTES / f"{chave}.json"
        if not arquivo.exists():
            continue
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        antes = json.dumps(dados.get("origem"), ensure_ascii=False)

        tipo = origem["tipo_origem"]
        dados["origem"] = {
            "sgbd": tipo,
            "schema": origem["schema"],
            "banco_no_container": origem["banco"],
            "observacao": DESCRICAO.get(tipo, f"Origem do tipo {tipo}."),
            "fonte": "RegistroSistemas.java (registro autoritativo do worker)",
        }
        # A semente descreve um sistema de ENTRADA. Estar no MAP prova isso.
        dados["direcao"] = "origem (entrada) — o worker le deste sistema"

        depois = json.dumps(dados["origem"], ensure_ascii=False)
        if antes != depois:
            arquivo.write_text(
                json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            corrigidos.append((chave, antes[:70], tipo))

    print(f"{len(registro)} sistemas no RegistroSistemas, {len(corrigidos)} sementes corrigidas:")
    for chave, antes, tipo in corrigidos:
        print(f"  {chave:14} -> {tipo:11} (antes: {antes})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
