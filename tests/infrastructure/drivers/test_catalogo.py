"""Testa o catalogo local de drivers JDBC/SGBD."""
from __future__ import annotations

from infrastructure.drivers import catalogo


def test_listar_drivers_contem_firebird_e_outros():
    drivers = catalogo.listar_drivers()
    sgmds = {d.sgbd for d in drivers}
    assert "firebird" in sgmds
    assert "mysql" in sgmds
    assert "mariadb" in sgmds
    assert "postgresql" in sgmds
    assert "sqlserver" in sgmds


def test_driver_para_encontra_firebird():
    driver = catalogo.driver_para("firebird")
    assert driver is not None
    assert driver.sgbd == "firebird"
    assert driver.versao_min == "2.5"
    assert driver.versao_max == "5.x"


def test_driver_para_case_insensitive():
    assert catalogo.driver_para("Firebird") is not None
    assert catalogo.driver_para("FIREBIRD") is not None


def test_driver_para_desconhecido_retorna_none():
    assert catalogo.driver_para("oracle") is None
    assert catalogo.driver_para("") is None


def test_drivers_disponiveis_localmente_e_subconjunto():
    todos = catalogo.listar_drivers()
    disponiveis = catalogo.drivers_disponiveis_localmente()
    assert len(disponiveis) <= len(todos)
    assert all(d.caminho_local is not None and d.caminho_local.exists() for d in disponiveis)


def test_driver_conhecido_to_dict():
    driver = catalogo.driver_para("firebird")
    assert driver is not None
    d = driver.to_dict()
    assert d["sgbd"] == "firebird"
    assert "url_download" in d
    assert "caminho_local" in d
