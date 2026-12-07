"""Adaptador Firebird para o contrato SourceAdapter.

A MIA le o schema do banco usando Jaybird (driver JDBC do Firebird) via
subprocess. O helper Java em `java/FirebirdSchemaReader.java` e' compilado em
cache na primeira chamada. Se a conexao falhar (ex: sem servidor, sem engine
embedded, senha errada), o adaptador ainda devolve metadados detectados no
header do arquivo.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from infrastructure.drivers import DriverNaoEncontrado, obter_driver
from infrastructure.drivers.catalogo import WORKER_JAVA_LIB

from .detectar_sgbd import InfoSGBD, detectar


class LeituraFirebirdErro(RuntimeError):
    """Nao foi possivel ler o schema do banco Firebird."""


# Diretorio onde o helper Java compilado fica cacheado.
DIR_JAVA = Path(__file__).resolve().parent / "java"
DIR_CACHE_JAVA = Path(__file__).resolve().parents[3] / "agent" / "drivers" / "java"


def _classpath_driver_firebird() -> str:
    """Monta classpath com Jaybird + Jackson (usado pelo helper Java)."""
    try:
        jaybird = obter_driver("firebird", baixar_se_faltar=False)
    except DriverNaoEncontrado as erro:
        raise LeituraFirebirdErro("Driver Jaybird nao encontrado") from erro

    jars = [jaybird]
    for nome in [
        # Jaybird 4 usa a API JCA (javax.resource), que saiu do JDK depois do
        # Java 8. Sem este jar, Class.forName("org.firebirdsql.jdbc.FBDriver")
        # estoura NoClassDefFoundError e o erro chega mascarado como
        # "No suitable driver found" — parece problema de URL/servidor, mas e'
        # o driver que nem carregou. O worker nao sofre disso porque roda em
        # Java 8; a MIA usa o `java` do PATH, que aqui e' 21.
        "connector-api-1.5.jar",
        # Embedded do Jaybird chama a fbclient nativa via JNA.
        "jna-5.14.0.jar",
        "jackson-core-2.16.1.jar",
        "jackson-databind-2.16.1.jar",
        "jackson-annotations-2.16.1.jar",
    ]:
        jar = WORKER_JAVA_LIB / nome
        if jar.exists():
            jars.append(jar)

    return ";".join(str(j) for j in jars)


def _compilar_helper() -> Path:
    """Compila FirebirdSchemaReader.java se necessario e retorna .class."""
    DIR_CACHE_JAVA.mkdir(parents=True, exist_ok=True)
    fonte = DIR_JAVA / "FirebirdSchemaReader.java"
    classe = DIR_CACHE_JAVA / "FirebirdSchemaReader.class"

    if classe.exists() and classe.stat().st_mtime >= fonte.stat().st_mtime:
        return classe

    if not fonte.exists():
        raise LeituraFirebirdErro(f"Fonte Java nao encontrado: {fonte}")

    classpath = _classpath_driver_firebird()
    cmd = ["javac", "-cp", classpath, "-d", str(DIR_CACHE_JAVA), str(fonte)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as erro:
        raise LeituraFirebirdErro(
            f"Falha ao compilar helper Java: {erro.stderr}"
        ) from erro
    except FileNotFoundError as erro:
        raise LeituraFirebirdErro("javac nao encontrado no PATH") from erro

    return classe


# Deriva da lib do worker: evita repetir o caminho absoluto em dois lugares.
_BASE_FIREBIRD = WORKER_JAVA_LIB.parent / 'FIREBIRD'
# Versao detectada pelo ODS -> pasta da engine correspondente.
_PASTA_POR_VERSAO = {
    '2.0': 'Firebird-2.5.9.manual',
    '2.1': 'Firebird-2.5.9.manual',
    '2.5': 'Firebird-2.5.9.manual',
    '3.0': 'Firebird-3.0.14.manual',
    '4.0': 'Firebird-4.0.6.manual',
    '5.0': 'Firebird-5.0.3.manual',
}


def donos_conhecidos() -> list[str]:
    """Donos de banco que o caderno registra, para tentar em modo embedded.

    Alguns fornecedores travam a role SYSDBA: o login falha com ISC 335545106
    mesmo com o arquivo intacto (caso do GFIL). O engine embedded confia na
    identidade local e dispensa senha, entao conectar como o DONO abre normal —
    e' o que o worker ja' faz em `GfilConexao.conectarEmbedded`.

    A lista vem das SEMENTES do caderno (campo `usuario_embedded`), nunca
    cravada aqui: quem descobre o dono de um sistema novo e' a MIA conversando
    com o usuario, e a resposta tem que valer para a proxima vez sem passar por
    alteracao de codigo.
    """
    return _ler_donos_das_sementes()


def _ler_donos_das_sementes() -> list[str]:
    import json  # noqa: PLC0415
    import os  # noqa: PLC0415

    raiz = Path(os.getenv("MIA_CADERNO_DIR", Path(__file__).resolve().parents[2] / "caderno"))
    pasta = raiz / "semente"
    if not pasta.exists():
        return []
    donos: list[str] = []
    for arquivo in sorted(pasta.glob("*.json")):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        dono = ((dados.get("origem") or {}).get("usuario_embedded") or "").strip()
        if dono and dono.upper() not in {d.upper() for d in donos}:
            donos.append(dono)
    return donos


def _dirs_firebird_por_ods(caminho: Path) -> list[str]:
    """Pastas de engine com a versao certa PRIMEIRO, as outras de reserva."""
    from .detectar_sgbd import detectar

    todas = [
        str(_BASE_FIREBIRD / nome)
        for nome in dict.fromkeys(_PASTA_POR_VERSAO.values())
    ]
    try:
        info = detectar(caminho)
    except Exception:  # noqa: BLE001 - deteccao falhar nao impede a tentativa
        return todas

    preferida = _PASTA_POR_VERSAO.get(getattr(info, 'versao', '') or '')
    if not preferida:
        return todas
    alvo = str(_BASE_FIREBIRD / preferida)
    return [alvo] + [d for d in todas if d != alvo]


def _executar_helper(
    caminho: Path, usuario: str, senha: str, engine: str | None = None
) -> dict[str, Any]:
    """Executa o helper Java com UMA engine Firebird e retorna o JSON de schema."""
    _compilar_helper()
    classpath = ";".join([_classpath_driver_firebird(), str(DIR_CACHE_JAVA)])

    # A ORDEM importa: engine Firebird so' abre banco do PROPRIO ODS. Com a
    # fbclient 4.0 na frente e o banco em ODS 12 (FB 3.0), o embedded falha
    # e o Jaybird cai para o servidor em 3050 — erro que PARECE de rede mas
    # e' de versao de engine.
    firebird_dirs = [engine] if engine else _dirs_firebird_por_ods(caminho)
    env = os.environ.copy()
    env["PATH"] = ";".join(firebird_dirs + [env.get("PATH", "")])
    # A fbclient.dll acha a engine (plugins/engine12.dll), o firebird.conf e o
    # firebird.msg pela raiz apontada em FIREBIRD. Sem essa variavel o embedded
    # falha em silencio e o Jaybird cai para o servidor em 3050, devolvendo um
    # erro de REDE para um problema que e' de instalacao.
    env["FIREBIRD"] = firebird_dirs[0]

    cmd = [
        "java",
        f"-Djna.library.path={firebird_dirs[0]}",
        "-cp",
        classpath,
        "FirebirdSchemaReader",
        str(caminho),
        usuario,
        senha,
        ",".join(donos_conhecidos()),
    ]
    try:
        processo = subprocess.run(
            # 60s nao basta: banco de producao de centenas de MB leva mais so para
            # abrir e listar o schema. Timeout curto vira "erro de conexao".
            cmd, check=True, capture_output=True, text=True, env=env, timeout=300
        )
    except subprocess.TimeoutExpired as erro:
        raise LeituraFirebirdErro("Timeout ao ler schema Firebird") from erro
    except subprocess.CalledProcessError as erro:
        raise LeituraFirebirdErro(
            f"Helper Java falhou: {erro.stderr or erro.stdout}"
        ) from erro
    except FileNotFoundError as erro:
        raise LeituraFirebirdErro("java nao encontrado no PATH") from erro

    try:
        resultado = json.loads(processo.stdout)
    except json.JSONDecodeError as erro:
        raise LeituraFirebirdErro(
            f"Saida do helper nao e' JSON valido: {processo.stdout[:200]}"
        ) from erro

    if resultado.get("erro"):
        raise LeituraFirebirdErro(
            f"{resultado.get('erro')}: {resultado.get('detalhe', 'sem detalhe')}"
        )

    return resultado


def ler_schema_tentando_engines(
    caminho: Path, usuario: str, senha: str
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Tenta cada engine Firebird ate uma conectar. Nunca estoura por versao.

    Engine so' abre banco do PROPRIO ODS. A deteccao por header acerta quase
    sempre, mas .fdb restaurado/convertido pode mentir — entao, em vez de
    desistir no primeiro erro, percorre as versoes na ordem mais provavel.
    E' o mesmo que uma pessoa faria na mao; automatizar isso evita que a MIA
    responda "nao consegui" quando bastava a proxima engine.

    Devolve (schema, tentativas) — as tentativas viram log para o usuario ver
    o que foi testado, em vez de um erro seco.
    """
    tentativas: list[dict[str, str]] = []
    ultimo_erro = "nenhuma engine tentada"

    for dir_engine in _dirs_firebird_por_ods(caminho):
        nome = Path(dir_engine).name
        try:
            schema = _executar_helper(caminho, usuario, senha, engine=dir_engine)
        except LeituraFirebirdErro as erro:
            ultimo_erro = str(erro)
            tentativas.append({"engine": nome, "resultado": f"falhou: {str(erro)[:120]}"})
            continue

        if schema.get("erro"):
            ultimo_erro = str(schema["erro"])
            tentativas.append({"engine": nome, "resultado": f"recusou: {str(schema['erro'])[:120]}"})
            continue

        tentativas.append({"engine": nome, "resultado": "conectou"})
        return schema, tentativas

    raise LeituraFirebirdErro(
        f"Nenhuma engine Firebird abriu o banco. Tentadas: "
        f"{', '.join(t['engine'] for t in tentativas)}. Ultimo erro: {ultimo_erro}"
    )


class FirebirdAdapter:
    """Le schema de um arquivo .fdb Firebird via Jaybird."""

    def __init__(self, caminho: Path, usuario: str = "sysdba", senha: str = "masterkey"):
        self.caminho = Path(caminho)
        self.usuario = usuario
        self.senha = senha
        self._schema: dict[str, Any] | None = None
        self._info: InfoSGBD = detectar(self.caminho)

    def connect(self) -> None:
        """Tenta conectar e ler o schema."""
        self._schema, self.tentativas = ler_schema_tentando_engines(
            self.caminho, self.usuario, self.senha
        )

    def get_tables(self) -> list[str]:
        if self._schema is None:
            self.connect()
        assert self._schema is not None
        return [t["nome"] for t in self._schema.get("tabelas", [])]

    def get_columns(self, tabela: str) -> list[dict[str, Any]]:
        if self._schema is None:
            self.connect()
        assert self._schema is not None
        for t in self._schema.get("tabelas", []):
            if t["nome"].upper() == tabela.upper():
                return [
                    {
                        "nome": c["nome"],
                        "tipo": c["tipo"],
                        "tamanho": c.get("tamanho"),
                        "nulo_ok": c.get("nulo_ok"),
                    }
                    for c in t.get("colunas", [])
                ]
        return []

    def sample_data(self, tabela: str, limite: int = 20) -> list[dict[str, Any]]:
        if self._schema is None:
            self.connect()
        assert self._schema is not None
        for t in self._schema.get("tabelas", []):
            if t["nome"].upper() == tabela.upper():
                return t.get("amostra", [])[:limite]
        return []

    def info_detectada(self) -> InfoSGBD:
        return self._info

    def schema_bruto(self) -> dict[str, Any] | None:
        return self._schema
