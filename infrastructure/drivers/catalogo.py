"""Catalogo local de drivers JDBC/SGBD conhecidos.

A MIA nao depende so' do worker para acessar bancos de origem. Este modulo
mapeia os drivers que ja existem no ambiente (tipicamente no worker-java/lib)
e metadados de backup para download quando um driver estiver faltando.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DriverConhecido:
    """Metadados de um driver de SGBD."""

    sgbd: str
    versao_min: str
    versao_max: str
    caminho_local: Path | None
    url_download: str
    checksum_sha256: str = ""
    observacao: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sgbd": self.sgbd,
            "versao_min": self.versao_min,
            "versao_max": self.versao_max,
            "caminho_local": str(self.caminho_local) if self.caminho_local else None,
            "url_download": self.url_download,
            "checksum_sha256": self.checksum_sha256,
            "observacao": self.observacao,
        }


# Caminho base onde o worker-java mantem seus JARs. A MIA le emprestado o que
# ja existe, sem duplicar, e so' baixa o que realmente faltar.
WORKER_JAVA_LIB = Path(
    r"C:\PROJETOS\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java\lib"
)

# Catalogo inicial. Versoes suportadas sao as que o proprio worker ja usa em
# producao. A MIA pode expandir este catalogo conforme encontra novos bancos.
DRIVERS: tuple[DriverConhecido, ...] = (
    DriverConhecido(
        sgbd="firebird",
        versao_min="2.5",
        versao_max="5.x",
        caminho_local=WORKER_JAVA_LIB / "jaybird-4.0.10.java8.jar",
        url_download=(
            "https://repo1.maven.org/maven2/org/firebirdsql/jdbc/jaybird/4.0.10/"
            "jaybird-4.0.10.java8.jar"
        ),
        checksum_sha256="",
        observacao="Jaybird 4 suporta Firebird 2.5 a 5.x. Requer fbclient.dll.",
    ),
    DriverConhecido(
        sgbd="mysql",
        versao_min="5.7",
        versao_max="8.0",
        caminho_local=WORKER_JAVA_LIB / "mysql-connector-j-8.0.33.jar",
        url_download=(
            "https://repo1.maven.org/maven2/com/mysql/mysql-connector-j/8.0.33/"
            "mysql-connector-j-8.0.33.jar"
        ),
        checksum_sha256="",
        observacao="Connector/J 8.0.",
    ),
    DriverConhecido(
        sgbd="mariadb",
        versao_min="10.2",
        versao_max="11.x",
        caminho_local=WORKER_JAVA_LIB / "mariadb-java-client-3.1.4.jar",
        url_download=(
            "https://repo1.maven.org/maven2/org/mariadb/jdbc/mariadb-java-client/"
            "3.1.4/mariadb-java-client-3.1.4.jar"
        ),
        checksum_sha256="",
        observacao="MariaDB Connector/J 3.1.",
    ),
    DriverConhecido(
        sgbd="postgresql",
        versao_min="10",
        versao_max="16",
        caminho_local=WORKER_JAVA_LIB / "postgresql-42.7.4.jar",
        url_download=(
            "https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.4/"
            "postgresql-42.7.4.jar"
        ),
        checksum_sha256="",
        observacao="PostgreSQL JDBC 42.7.",
    ),
    DriverConhecido(
        sgbd="sqlserver",
        versao_min="2016",
        versao_max="2022",
        caminho_local=WORKER_JAVA_LIB / "mssql-jdbc-12.4.2.jre8.jar",
        url_download=(
            "https://repo1.maven.org/maven2/com/microsoft/sqlserver/"
            "mssql-jdbc/12.4.2.jre8/mssql-jdbc-12.4.2.jre8.jar"
        ),
        checksum_sha256="",
        observacao="Microsoft JDBC Driver 12.4 for SQL Server.",
    ),
)


def listar_drivers() -> tuple[DriverConhecido, ...]:
    """Retorna todos os drivers conhecidos."""
    return DRIVERS


def driver_para(sgbd: str) -> DriverConhecido | None:
    """Busca driver pelo SGBD (case-insensitive)."""
    sgbd_norm = sgbd.lower()
    for driver in DRIVERS:
        if driver.sgbd == sgbd_norm:
            return driver
    return None


def drivers_disponiveis_localmente() -> tuple[DriverConhecido, ...]:
    """Apenas drivers cujo JAR existe no disco."""
    return tuple(d for d in DRIVERS if d.caminho_local and d.caminho_local.exists())
