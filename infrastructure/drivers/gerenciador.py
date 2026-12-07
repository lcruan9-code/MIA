"""Gerenciador de drivers: descobre o que ja existe e baixa o que falta.

A MIA deve ser autonoma para conseguir conectar em bancos diferentes. Este
modulo da' a ela um mecanismo controlado: usar drivers ja presentes no ambiente
(prioridade maxima) e, se necessario, baixar de repositorios confiaveis com
validacao de checksum.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from urllib import error, request

from .catalogo import DriverConhecido, driver_para


class DriverNaoEncontrado(RuntimeError):
    """Driver nao existe localmente e nao foi possivel baixar."""


# Cache local de drivers baixados pela MIA. Nao confundir com os JARs do
# worker-java: este diretorio e' proprio da MIA, para drivers que ela mesma
# adquirir no futuro.
DIR_CACHE_DRIVERS = Path(__file__).resolve().parents[3] / "agent" / "drivers"


def _cache_para(driver: DriverConhecido) -> Path:
    """Caminho de cache para o JAR deste driver."""
    DIR_CACHE_DRIVERS.mkdir(parents=True, exist_ok=True)
    nome_jar = driver.url_download.rstrip("/").split("/")[-1]
    return DIR_CACHE_DRIVERS / nome_jar


def _baixar(url: str, destino: Path, checksum: str = "") -> None:
    """Baixa um arquivo e valida checksum sha256 se fornecido."""
    try:
        request.urlretrieve(url, destino)
    except error.URLError as erro:
        raise DriverNaoEncontrado(f"Falha ao baixar driver de {url}: {erro}") from erro

    if checksum:
        sha = hashlib.sha256(destino.read_bytes()).hexdigest()
        if sha.lower() != checksum.lower():
            destino.unlink(missing_ok=True)
            raise DriverNaoEncontrado(
                f"Checksum do driver nao confere. Esperado {checksum}, obtido {sha}."
            )


def obter_driver(sgbd: str, baixar_se_faltar: bool = True) -> Path:
    """Retorna o caminho do driver JDBC para o SGBD.

    Prioridade:
        1. JAR ja presente no worker-java/lib (catalogo.caminho_local).
        2. JAR ja baixado anteriormente pelo cache da MIA.
        3. Download do URL de backup (se baixar_se_faltar=True).

    Raises:
        DriverNaoEncontrado: se nao conseguir resolver o driver.
    """
    driver = driver_para(sgbd)
    if driver is None:
        raise DriverNaoEncontrado(f"SGBD '{sgbd}' nao consta no catalogo de drivers.")

    # 1) JAR do worker-java/lib
    if driver.caminho_local and driver.caminho_local.exists():
        return driver.caminho_local

    # 2) Cache local da MIA
    cache = _cache_para(driver)
    if cache.exists():
        return cache

    # 3) Download controlado
    if baixar_se_faltar and driver.url_download:
        _baixar(driver.url_download, cache, driver.checksum_sha256)
        if cache.exists():
            return cache

    raise DriverNaoEncontrado(
        f"Driver para '{sgbd}' nao encontrado localmente e download desabilitado/falhou."
    )
