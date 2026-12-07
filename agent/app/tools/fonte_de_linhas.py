"""Uma porta unica para LER LINHAS, seja qual for o formato da origem.

Por que existe: as ferramentas de descoberta (varrer o banco atras de um valor,
amostrar uma tabela, perfilar colunas) nasceram parseando `INSERT INTO` de dump
MySQL. Funcionaram para o MiCROTEC e teriam falhado no proximo sistema
desconhecido em Firebird — o mesmo buraco de sempre, so' que um formato adiante.
Ferramenta de descoberta que so' entende UM formato nao e' poder de descoberta,
e' sorte.

Aqui o formato vira detalhe. Quem chama pede "as linhas da tabela X" e recebe.

O que esta coberto hoje, e por que:
- dump .sql (MySQL e afins): as linhas estao no texto, leitura direta.
- Firebird .fdb: o adapter conecta e consulta de verdade.
- SQL Server .bak / PostgreSQL .backup: NAO cobertos. Esses formatos sao
  binarios proprietarios; ler exige restaurar num container, que e' trabalho do
  worker durante a migracao. `abrir` devolve uma fonte que diz isso em vez de
  falhar com mensagem tecnica — o usuario precisa saber que e' limitacao
  conhecida, nao arquivo corrompido.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from infrastructure.database.detectar_sgbd import detectar

# Firebird nao streama arquivo: para varrer atras de um valor, amostramos cada
# tabela. Valor que estiver alem disso nao e' achado — e a fonte declara isso.
LINHAS_POR_TABELA_NA_VARREDURA = 500


class FonteDeLinhas(Protocol):
    sgbd: str
    suporta_varredura: bool

    def tabelas(self) -> list[str]: ...

    def linhas(self, tabela: str, limite: int) -> tuple[list[str], list[list[str]]]:
        """(colunas, linhas). Listas vazias se a tabela nao tiver dados."""


class FonteIndisponivel:
    """Formato que a MIA ainda nao le sozinha. Explica, nao quebra."""

    suporta_varredura = False

    def __init__(self, sgbd: str, motivo: str) -> None:
        self.sgbd = sgbd
        self.motivo = motivo

    def tabelas(self) -> list[str]:
        return []

    def linhas(self, tabela: str, limite: int) -> tuple[list[str], list[list[str]]]:
        return [], []


class FonteDump:
    """Dump textual: as linhas estao nos INSERT do proprio arquivo."""

    suporta_varredura = True

    def __init__(self, caminho: Path, sgbd: str) -> None:
        self.caminho = caminho
        self.sgbd = sgbd

    def tabelas(self) -> list[str]:
        from . import amostra_dados  # noqa: PLC0415

        return amostra_dados.tabelas_do_arquivo(self.caminho)

    def linhas(self, tabela: str, limite: int) -> tuple[list[str], list[list[str]]]:
        from . import amostra_dados  # noqa: PLC0415

        return amostra_dados._linhas_da_tabela(self.caminho, tabela, limite)


class FonteFirebird:
    """Banco Firebird: consulta de verdade, via o adapter que ja' existe."""

    suporta_varredura = True
    sgbd = "firebird"

    def __init__(self, caminho: Path) -> None:
        from infrastructure.database.firebird_adapter import FirebirdAdapter  # noqa: PLC0415

        self._adapter = FirebirdAdapter(caminho)
        self._adapter.connect()

    def tabelas(self) -> list[str]:
        return self._adapter.get_tables()

    def linhas(self, tabela: str, limite: int) -> tuple[list[str], list[list[str]]]:
        registros = self._adapter.sample_data(tabela, limite)
        if not registros:
            return [], []
        # sample_data devolve dicts; a ordem das chaves do primeiro registro
        # define as colunas, e os demais sao lidos por essa mesma ordem.
        colunas = list(registros[0].keys())
        linhas = [
            ["" if r.get(c) is None else str(r.get(c)) for c in colunas] for r in registros
        ]
        return colunas, linhas


def abrir(caminho: Path) -> FonteDeLinhas:
    """Devolve a fonte certa para o arquivo. Nunca levanta."""
    info = detectar(caminho)

    if info.sgbd in {"dump_sql", "mysql", "mysqldump"}:
        return FonteDump(caminho, info.sgbd)

    if info.sgbd == "firebird":
        try:
            return FonteFirebird(caminho)
        except Exception as erro:  # noqa: BLE001 — falha de conexao vira explicacao
            return FonteIndisponivel(
                "firebird",
                f"Nao consegui abrir o Firebird: {str(erro)[:200]}. Ja' tentei as "
                "engines disponiveis.",
            )

    if info.sgbd == "postgres":
        return FonteIndisponivel(
            "postgres",
            "Backup PostgreSQL e' formato binario do pg_dump: para ler as linhas "
            "seria preciso restaurar num container, o que o worker faz durante a "
            "migracao. Peca ao usuario um dump .sql (pg_dump -Fp) se precisar "
            "descobrir tabela/coluna antes de migrar.",
        )

    if info.sgbd == "sqlserver":
        return FonteIndisponivel(
            "sqlserver",
            "Backup SQL Server (.bak/.mdf) e' binario proprietario: ler exige "
            "restaurar num container, o que o worker faz na migracao. Para "
            "descobrir tabela/coluna antes, peca um dump .sql da origem.",
        )

    return FonteIndisponivel(
        info.sgbd or "desconhecido",
        f"Nao sei ler linhas de '{info.sgbd}'. {info.detalhe}",
    )


def varrer_procurando(
    fonte: FonteDeLinhas, valores: dict[str, str], caminho: Path
) -> dict[str, Any]:
    """Procura os valores em todas as tabelas, pela via que a fonte permitir."""
    from . import amostra_dados  # noqa: PLC0415

    if isinstance(fonte, FonteDump):
        # Dump tem caminho rapido: uma leitura sequencial do arquivo.
        return amostra_dados.varrer(caminho, valores)

    if not fonte.suporta_varredura:
        return {
            "erro": "formato_nao_permite_varredura",
            "sgbd": fonte.sgbd,
            "detalhe": getattr(fonte, "motivo", ""),
        }

    # Fonte com conexao: amostra cada tabela e procura ali.
    achados: dict[str, list[dict[str, Any]]] = {r: [] for r in valores}
    alvos = {r: amostra_dados._normalizar(v) for r, v in valores.items()}
    for tabela in fonte.tabelas():
        colunas, linhas = fonte.linhas(tabela, LINHAS_POR_TABELA_NA_VARREDURA)
        if not linhas:
            continue
        for rotulo, alvo in alvos.items():
            if not alvo:
                continue
            for indice, coluna in enumerate(colunas):
                casos = sum(
                    1
                    for l in linhas
                    if indice < len(l) and amostra_dados._normalizar(l[indice]) == alvo
                )
                if casos:
                    achados[rotulo].append(
                        {"tabela": tabela, "coluna": coluna, "ocorrencias": casos}
                    )

    return amostra_dados.consolidar_achados(achados, valores, amostrado=True)
