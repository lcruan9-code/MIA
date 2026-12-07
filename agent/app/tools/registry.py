"""Catalogo de ferramentas da MIA.

Cada ferramenta tem: um schema (o que o modelo ve) e um executor (o que roda de
verdade). Regra de ouro: o retorno e' sempre METADADO ou AGREGADO — nunca linhas
de dado de cliente.
"""
import json
from typing import Any, Awaitable, Callable

from .. import caderno, config
from . import (banco, gerador_java, localidades, planilha, registro_migracao,
               resumo_migracao, self_healing, visao, worker)

Executor = Callable[..., Awaitable[Any]]

# Teto de tamanho por retorno de ferramenta. Free tier tem contexto curto e
# resultado gigante enterra a pergunta do usuario.
LIMITE_RESPOSTA_CHARS = 4000


# Falas do usuario NESTA conversa. O loop preenche antes de rodar ferramenta.
# Existe porque exigir uma citacao nao impede o modelo de inventar uma: em
# 2026-08-27 a MIA gravou no caderno `Usuario disse: "A tabela cli guarda os
# clientes"` — frase que o usuario nunca escreveu. Verificar contra o que ele
# REALMENTE digitou e' a unica checagem que o modelo nao consegue contornar.
_FALAS_DO_USUARIO: list[str] = []


def definir_falas_do_usuario(falas: list[str]) -> None:
    global _FALAS_DO_USUARIO
    _FALAS_DO_USUARIO = [f for f in falas if isinstance(f, str) and f.strip()]


def _usuario_mencionou(termo: str) -> bool:
    """O usuario escreveu este termo em algum momento da conversa?"""
    import re as _re  # noqa: PLC0415
    import unicodedata as _ud  # noqa: PLC0415

    def norm(x: str) -> str:
        sem = "".join(
            c for c in _ud.normalize("NFD", x) if _ud.category(c) != "Mn"
        )
        return _re.sub(r"[^a-z0-9]+", " ", sem.lower())

    alvo = norm(termo).strip()
    if not alvo:
        return False
    return any(alvo in norm(fala) for fala in _FALAS_DO_USUARIO)


async def _consultar_fila_migracoes() -> Any:
    return await worker.consultar_fila()


async def _consultar_status_migracao(job_id: str, sistema: str | None = None) -> Any:
    dados = await worker.consultar_status(job_id)
    # Registrar aqui, e nao via instrucao no prompt: a MIA terminou a primeira
    # migracao PostgreSQL completa em 2026-08-27 e nao anotou nada, com a regra
    # ja' escrita no prompt. No fim da conversa o contexto esta cheio e a
    # anotacao e' a primeira coisa que o modelo larga.
    if isinstance(dados, dict) and "erro" not in dados:
        registro_migracao.registrar_se_terminou(job_id, dados, sistema=sistema)
    return dados


async def _listar_sistemas_conhecidos() -> Any:
    conhecidos = caderno.sistemas_conhecidos()
    return {
        "sistemas": conhecidos,
        "total": len(conhecidos),
        "observacao": (
            "Caderno ainda vazio - nenhum sistema documentado."
            if not conhecidos
            else "Estes sistemas ja tem mapeamento documentado."
        ),
    }


async def _consultar_caderno(sistema: str | None = None) -> Any:
    semente = caderno.ler_semente(sistema) if sistema else None
    licoes = caderno.ler_licoes(sistema=sistema, limite=20)
    resposta: dict[str, Any] = {
        "sistema": sistema,
        "conhecimento_previo": semente,
        "licoes_aprendidas": licoes,
    }
    if not sistema:
        resposta["regras_gerais"] = caderno.ler_regras_gerais()
    elif not semente and not licoes:
        resposta["observacao"] = (
            f"Nada registrado sobre '{sistema}' ainda. "
            f"Sistemas documentados: {', '.join(caderno.sistemas_conhecidos()) or 'nenhum'}."
        )
    return resposta


async def _anotar_no_caderno(
    texto: str, tipo: str = "observacao", sistema: str | None = None
) -> Any:
    entrada = caderno.anotar(tipo=tipo, texto=texto, sistema=sistema, fonte="sessao_chat")
    return {"gravado": True, "entrada": entrada}


async def _consultar_resultado_migracao(job_id: str) -> Any:
    """Nunca busca o binario do .sql aqui — um arquivo de centenas de KB no
    contexto do LLM estouraria o free tier a toa. So confere se ja terminou
    e devolve o LINK de download; quem baixa de verdade e' o navegador do
    usuario, direto em /download/{job_id} (agente/main.py), sem passar pela IA.
    """
    status = await worker.consultar_status(job_id)
    if status.get("erro"):
        return status
    if status.get("status") != "CONCLUIDO":
        return {
            "status": status.get("status"),
            "observacao": (
                "Migracao ainda nao concluida (ou job_id nao encontrado). "
                "Use consultar_status_migracao para acompanhar o progresso."
            ),
        }
    # Trava de seguranca contra falso sucesso / descarte total
    resumo = status.get("resumo_dos_steps") or {}
    veredito = resumo.get("veredito")
    if veredito in ("nada_migrado", "com_erros", "origem_vazia"):
        return {
            "status": "BLOQUEADO",
            "veredito": veredito,
            "total_inseridos": resumo.get("total_inseridos", 0),
            "total_ignorados": resumo.get("total_ignorados", 0),
            "taxa_eficiencia": resumo.get("taxa_eficiencia", 0.0),
            "motivo": (
                f"Download bloqueado: a migracao nao gerou dados no destino (veredito: '{veredito}'). "
                "Acione a auto-correcao ou investigue o log antes de entregar o arquivo."
            ),
            "o_que_dizer_ao_usuario": resumo.get("o_que_dizer_ao_usuario") or resumo_migracao.frase(resumo),
        }

    return {
        "status": "CONCLUIDO",
        "url_download": f"{config.AGENTE_URL_PUBLICA}/download/{job_id}",
        "taxa_eficiencia": resumo.get("taxa_eficiencia", 1.0),
        "total_inseridos": resumo.get("total_inseridos"),
        "instrucao": "Passe este link para o usuario baixar o .sql gerado — nao tente descrever o conteudo do arquivo.",
    }


async def _cancelar_migracao(job_id: str) -> Any:
    return await worker.cancelar_migracao(job_id)


async def _listar_opcoes_de_migracao(job_id: str = "") -> Any:
    return await banco.listar_opcoes_de_migracao(job_id)


async def _analisar_banco_enviado(job_id: str) -> Any:
    return await banco.analisar_banco_enviado(job_id)


def _caminho_e_colunas(job_id: str, tabela: str):
    from pathlib import Path  # noqa: PLC0415

    from .. import uploads  # noqa: PLC0415
    from . import leitura_schema  # noqa: PLC0415

    caminho = uploads.localizar_banco(job_id)
    if caminho is None:
        return None, [], {"erro": "banco_nao_encontrado", "detalhe": f"job_id '{job_id}'."}
    colunas = leitura_schema.colunas_por_tabela(leitura_schema.ler(Path(caminho))).get(tabela, [])
    return Path(caminho), colunas, None


def _documento_staged(job_id: str):
    from .. import uploads  # noqa: PLC0415

    caminho = uploads.localizar_documento(job_id)
    if caminho is None:
        return None, {
            "erro": "documento_nao_encontrado",
            "detalhe": (
                f"Nenhuma ficha/print staged com job_id '{job_id}'. Peca ao usuario "
                "para anexar o arquivo no chat."
            ),
        }
    return caminho, None


async def _ler_pdf_de_registro(job_id: str, entidade: str) -> Any:
    caminho, erro = _documento_staged(job_id)
    if erro:
        return erro
    return await visao.ler_pdf_de_registro(str(caminho), entidade)


def _abrir_fonte(job_id: str):
    """Fonte de linhas do banco staged, seja qual for o formato."""
    from pathlib import Path  # noqa: PLC0415

    from .. import uploads  # noqa: PLC0415
    from . import fonte_de_linhas  # noqa: PLC0415

    caminho = uploads.localizar_banco(job_id)
    if caminho is None:
        return None, None, {"erro": "banco_nao_encontrado", "detalhe": f"job_id '{job_id}'."}
    fonte = fonte_de_linhas.abrir(Path(caminho))
    if isinstance(fonte, fonte_de_linhas.FonteIndisponivel):
        return None, None, {
            "erro": "formato_sem_leitura_de_linhas",
            "sgbd": fonte.sgbd,
            "detalhe": fonte.motivo,
            "o_que_dizer_ao_usuario": (
                f"Detectei a origem como {fonte.sgbd} e nao consigo ler as LINHAS dela "
                "sem restaurar o banco. Isso e' limitacao minha, nao problema do "
                "arquivo — a migracao em si funciona, o que nao da' e' investigar "
                "tabela/coluna antes."
            ),
        }
    return fonte, Path(caminho), None


async def _seguir_relacionamentos(job_id: str, tabela: str, profundidade: int = 2) -> Any:
    from . import amostra_dados, relacionamentos  # noqa: PLC0415

    fonte, caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    tabelas = amostra_dados.linhas_de_todas_as_tabelas(caminho, 120)
    if tabela not in tabelas:
        return {
            "erro": "tabela_sem_dados",
            "tabela": tabela,
            "detalhe": f"'{tabela}' nao tem linhas — nao da' para conferir ligacao.",
        }
    return relacionamentos.seguir_cadeia(tabelas, tabela, profundidade)


async def _avaliar_tabelas_candidatas(job_id: str, entidade: str) -> Any:
    from . import avaliar_candidatas  # noqa: PLC0415

    fonte, caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    return avaliar_candidatas.avaliar(caminho, entidade)


async def _conferir_tabela_escolhida(job_id: str, entidade: str, tabela: str) -> Any:
    from . import avaliar_candidatas  # noqa: PLC0415

    fonte, caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    return avaliar_candidatas.conferir_escolha(caminho, entidade, tabela)


async def _perfilar_colunas(job_id: str, tabela: str, linhas: int = 150) -> Any:
    from . import perfil_semantico  # noqa: PLC0415

    fonte, _caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    colunas, dados = fonte.linhas(tabela, linhas)
    if not dados:
        return {
            "erro": "tabela_sem_dados",
            "tabela": tabela,
            "detalhe": (
                f"'{tabela}' nao tem linhas neste arquivo. Sem dado nao da' para "
                "inferir nada — procure a tabela certa com procurar_valores_no_banco."
            ),
        }
    return {"tabela": tabela, **perfil_semantico.perfilar_tabela(colunas, dados)}


async def _procurar_valores_no_banco(job_id: str, valores: dict[str, str]) -> Any:
    from . import fonte_de_linhas  # noqa: PLC0415

    fonte, caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    if not valores:
        return {
            "erro": "sem_valores",
            "detalhe": (
                "Passe valores de um registro REAL (do PDF, do print, ou digitados "
                "pelo usuario). Ex: {'descricao': 'COCA COLA 2L', 'codigo': '6114'}."
            ),
        }
    return fonte_de_linhas.varrer_procurando(fonte, valores, caminho)


async def _amostrar_tabela(job_id: str, tabela: str, linhas: int = 5) -> Any:
    from . import amostra_dados  # noqa: PLC0415

    fonte, _caminho, erro = _abrir_fonte(job_id)
    if erro:
        return erro
    colunas, dados = fonte.linhas(tabela, max(linhas, 3))
    if not dados:
        return {
            "tabela": tabela,
            "linhas_encontradas": 0,
            "detalhe": (
                "Nenhuma linha nesta tabela. Pode estar vazia na origem — procure a "
                "tabela certa com procurar_valores_no_banco."
            ),
        }
    return {
        "tabela": tabela,
        "linhas_encontradas": len(dados),
        "formato_por_coluna": {
            coluna: [amostra_dados._mascarar(l[i]) for l in dados[:linhas] if i < len(l)]
            for i, coluna in enumerate(colunas)
        },
        "como_usar": (
            "Isto mostra o FORMATO, nao o conteudo. Para saber O QUE cada coluna "
            "guarda, use perfilar_colunas — ela le os valores e identifica codigo de "
            "barras, CNPJ, telefone, dinheiro e descricao com evidencia."
        ),
    }


async def _procurar_valores_na_tabela(
    job_id: str, tabela: str, valores: dict[str, str]
) -> Any:
    from . import amostra_dados  # noqa: PLC0415

    caminho, colunas, erro = _caminho_e_colunas(job_id, tabela)
    if erro:
        return erro
    if not valores:
        return {
            "erro": "sem_valores",
            "detalhe": (
                "Passe valores REAIS de um registro que o usuario forneceu (PDF, print "
                "ou digitado). Sem eles nao ha' o que procurar."
            ),
        }
    return amostra_dados.procurar(caminho, tabela, colunas, valores)


async def _registrar_dono_do_banco(sistema: str, usuario: str, resposta_do_usuario: str = "") -> Any:
    """Grava o dono do banco na semente, para o leitor tentar em embedded."""
    import json  # noqa: PLC0415

    from .. import caderno as _caderno, config as _config  # noqa: PLC0415

    if not _usuario_mencionou(usuario):
        return {
            "erro": "usuario_nao_mencionou_esse_dono",
            "detalhe": (
                f"Nao gravei. Procurei '{usuario}' no que o usuario escreveu nesta "
                "conversa e nao achei. Pergunte qual usuario a aplicacao usa e espere."
            ),
        }

    arquivo = _config.CADERNO_DIR / "semente" / f"{sistema.strip().lower()}.json"
    if not arquivo.exists():
        return {"erro": "sistema_sem_semente", "detalhe": f"Nao ha' semente de '{sistema}'."}
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    dados.setdefault("origem", {})["usuario_embedded"] = usuario.strip()
    arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    _caderno.anotar(
        tipo="dono_do_banco",
        sistema=sistema,
        fonte="usuario_confirmou",
        texto=(
            f"O banco do {sistema} abre em modo embedded como '{usuario}'. "
            f'Usuario disse: "{resposta_do_usuario[:160]}". '
            "Vale para qualquer banco futuro desse sistema."
        ),
    )
    return {
        "sistema": sistema,
        "dono_gravado": usuario,
        "proximo_passo": "Chame analisar_banco_enviado de novo — agora a leitura tenta esse dono.",
    }


async def _ensinar_tabela_da_entidade(
    entidade: str, tabela: str, resposta_do_usuario: str = "", job_id: str = ""
) -> Any:
    # Segunda barreira, e a que faltava: o usuario DISSE nao e' o mesmo que
    # e' VERDADE. Em 2026-08-27 ele escolheu de proposito uma tabela vazia
    # (`produtos`) para testar, disse a frase, e a pista entrou no dicionario —
    # a citacao era legitima, o fato nao. Conferir nos dados fecha isso.
    if job_id:
        from . import avaliar_candidatas  # noqa: PLC0415

        _fonte, caminho, erro = _abrir_fonte(job_id)
        if not erro:
            conferencia = avaliar_candidatas.conferir_escolha(caminho, entidade, tabela)
            if not conferencia.get("confirmada"):
                return {
                    "erro": "tabela_nao_se_sustenta_nos_dados",
                    "nao_gravei": True,
                    **conferencia,
                }

    # Checagem que o modelo nao consegue contornar: o usuario precisa ter
    # ESCRITO o nome da tabela em algum momento. Citacao inventada nao passa.
    if not _usuario_mencionou(tabela):
        return {
            "erro": "usuario_nao_mencionou_essa_tabela",
            "tabela": tabela,
            "detalhe": (
                f"Nao gravei. Procurei '{tabela}' em tudo que o usuario escreveu nesta "
                "conversa e nao achei. Se ele ainda nao respondeu, PERGUNTE e espere. "
                "Nao invente a resposta dele: o caderno vira fato para todas as "
                "conversas futuras, e conhecimento falso e' pior que faltando."
            ),
        }
    return await gerador_java.ensinar_tabela_da_entidade(
        entidade, tabela, resposta_do_usuario
    )


async def _validar_estrutura_da_migracao(job_id: str) -> Any:
    from . import validacao_estrutural  # noqa: PLC0415

    bruto = await worker.obter_bytes_resultado(job_id)
    if isinstance(bruto, dict) and "erro" in bruto:
        return bruto
    conteudo = bruto["bytes"].decode("utf-8", errors="replace") if isinstance(bruto, dict) else ""
    if not conteudo:
        return {"erro": "sql_vazio", "detalhe": f"O dump do job {job_id} veio vazio."}
    return validacao_estrutural.validar_sql(conteudo)


async def _corrigir_anotacao(quando: str, texto: str, sistema: str | None = None) -> Any:
    from .. import caderno as _caderno  # noqa: PLC0415

    return _caderno.retificar(quando=quando, texto=texto, sistema=sistema)


async def _iniciar_migracao_banco(
    job_id: str,
    sistema: str,
    uf: str,
    entidades: list[str] | None = None,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    pg_versao: str = "",
    regras_execucao: dict[str, Any] | None = None,
) -> Any:
    return await banco.iniciar_migracao_banco(
        job_id, sistema, uf, entidades=entidades, cidade=cidade,
        regime=regime, cnpj_destino=cnpj_destino, pg_versao=pg_versao,
        regras_execucao=regras_execucao,
    )


async def _ler_planilha_enviada(job_id: str, aba: str | None = None) -> Any:
    return await planilha.ler_planilha_enviada(job_id, aba=aba)


async def _propor_mapeamento_planilha(job_id: str, entidade: str, aba: str | None = None) -> Any:
    return await planilha.propor_mapeamento_planilha(job_id, entidade, aba=aba)


async def _iniciar_migracao_planilha(
    job_id: str,
    entidade: str,
    mapeamento: dict[str, str],
    uf: str,
    cidade: str = "",
    regime: str = "SIMPLES",
    cnpj_destino: str = "",
    aba: str | None = None,
    regras_execucao: dict[str, Any] | None = None,
) -> Any:
    return await planilha.iniciar_migracao_planilha(
        job_id, entidade, mapeamento, uf, cidade=cidade, regime=regime,
        cnpj_destino=cnpj_destino, aba=aba, regras_execucao=regras_execucao,
    )


async def _criar_pacote_sistema_novo(
    job_id: str,
    sistema: str,
    entidades: list[str] | None = None,
    permitir_apostas: bool = False,
) -> Any:
    return await gerador_java.criar_pacote_sistema_novo(
        job_id, sistema, entidades, permitir_apostas
    )


async def _listar_estados() -> Any:
    return await localidades.listar_estados()


async def _buscar_cidades(uf: str, filtro: str = "") -> Any:
    return await localidades.buscar_cidades(uf, filtro)


async def _interpretar_print_de_cadastro(job_id: str, entidade: str) -> Any:
    caminho, erro = _documento_staged(job_id)
    if erro:
        return erro
    return await visao.interpretar_print_de_cadastro(str(caminho), entidade)


async def _ensinar_mapeamento(entidade: str, campo_do_lc: str, coluna_da_origem: str) -> Any:
    return await gerador_java.ensinar_mapeamento(entidade, campo_do_lc, coluna_da_origem)


async def _tentar_autocorrecao_job(
    job_id: str,
    sistema: str,
    uf: str = "PA",
    cidade: str = "",
    regime: str = "SIMPLES",
) -> Any:
    return await self_healing.tentar_autocorrecao_job(job_id, sistema, uf, cidade, regime)


FERRAMENTAS: dict[str, dict[str, Any]] = {
    "consultar_fila_migracoes": {
        "executor": _consultar_fila_migracoes,
        "rotulo": "consultando a fila de migracoes",
        "schema": {
            "type": "function",
            "function": {
                "name": "consultar_fila_migracoes",
                "description": (
                    "Situacao atual da fila do motor de migracao: quantas migracoes "
                    "estao rodando, quantas aguardam, e a duracao media. Use quando "
                    "perguntarem se o sistema esta ocupado, parado ou quanto vai demorar."
                ),
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
    },
    "consultar_status_migracao": {
        "executor": _consultar_status_migracao,
        "rotulo": "consultando o status da migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "consultar_status_migracao",
                "description": (
                    "Progresso de uma migracao especifica pelo seu identificador "
                    "(job_id): etapa atual, percentual, status e as ultimas linhas do log. "
                    "Quando o job termina, devolve TAMBEM `resumo_dos_steps` com "
                    "inseridos/ignorados por entidade e `o_que_dizer_ao_usuario`. "
                    "Use essa frase: `erros=0` NAO quer dizer sucesso."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "Identificador da migracao (UUID).",
                        }
                    },
                    "sistema": {
                            "type": "string",
                            "description": (
                                "Sistema de origem, se voce souber. Serve para o registro "
                                "automatico da migracao no caderno ficar identificado."
                            ),
                        },
                        "required": ["job_id"],
                },
            },
        },
    },
    "listar_sistemas_conhecidos": {
        "executor": _listar_sistemas_conhecidos,
        "rotulo": "conferindo quais sistemas ja conheco",
        "schema": {
            "type": "function",
            "function": {
                "name": "listar_sistemas_conhecidos",
                "description": (
                    "Lista os sistemas de origem que ja tem mapeamento documentado no "
                    "caderno da MIA. Use antes de afirmar que conhece ou nao um ERP."
                ),
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
    },
    "criar_pacote_sistema_novo": {
        "executor": _criar_pacote_sistema_novo,
        "rotulo": "criando o pacote Java do sistema novo",
        "schema": {
            "type": "function",
            "function": {
                "name": "criar_pacote_sistema_novo",
                "description": (
                    "Le o schema de um banco JA ENVIADO, mapeia contra os campos do LC, "
                    "GERA os steps Java e COMPILA para provar que servem. Use quando o "
                    "sistema de origem nao existe no worker. O codigo vai para uma pasta "
                    "exclusiva (syspdv/gerado/<sistema>) — nenhum pacote existente e' "
                    "tocado. Devolve o que mapeou, as duvidas e as apostas (palpites que "
                    "NAO foram aplicados). Apresente duvidas e apostas ao usuario antes "
                    "de seguir."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco enviado."},
                        "sistema": {"type": "string", "description": "Nome do sistema novo (ex: paiva)."},
                        "entidades": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["cliente", "fornecedor", "produto"]},
                            "description": (
                                "So' estas entidades. Omita para todas. Regerar uma "
                                "entidade nao encosta nos steps ja gerados das outras."
                            ),
                        },
                        "permitir_apostas": {
                            "type": "boolean",
                            "description": (
                                "So' true DEPOIS do usuario autorizar explicitamente os "
                                "palpites devolvidos em 'apostas'."
                            ),
                        },
                    },
                    "required": ["job_id", "sistema"],
                },
            },
        },
    },
    "listar_estados": {
        "executor": _listar_estados,
        "rotulo": "carregando os estados do destino",
        "schema": {
            "type": "function",
            "function": {
                "name": "listar_estados",
                "description": (
                    "Estados disponiveis no destino LC. Use SEMPRE antes de iniciar "
                    "qualquer migracao (produto tambem) para o usuario ESCOLHER a UF "
                    "numa lista, nunca digitar. A tabela cliente tem id_cidade, "
                    "id_estado, id_cidade2 e id_estado2 — sem UF confirmada o worker "
                    "grava 0 nesses campos."
                ),
                "parameters": {"type": "object", "properties": {}},
            },
        },
    },
    "buscar_cidades": {
        "executor": _buscar_cidades,
        "rotulo": "carregando as cidades da UF",
        "schema": {
            "type": "function",
            "function": {
                "name": "buscar_cidades",
                "description": (
                    "Cidades de uma UF no destino, para o usuario escolher da lista. "
                    "Nunca aceite nome de cidade digitado: 'Sao Paulo' e 'S. Paulo' nao "
                    "resolvem para o mesmo id. Se vier muita cidade, peca as primeiras "
                    "letras e chame de novo com `filtro`."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "uf": {"type": "string", "description": "Sigla, ex: PA, SP."},
                        "filtro": {"type": "string", "description": "Pedaco do nome da cidade."},
                    },
                    "required": ["uf"],
                },
            },
        },
    },
    "interpretar_print_de_cadastro": {
        "executor": _interpretar_print_de_cadastro,
        "rotulo": "lendo o print da tela de cadastro",
        "schema": {
            "type": "function",
            "function": {
                "name": "interpretar_print_de_cadastro",
                "description": (
                    "Le um PRINT da tela de cadastro do sistema de origem e diz quais "
                    "campos do LC aparecem nela. Use quando o schema for ambiguo: duas "
                    "colunas candidatas ao mesmo campo, ou coluna com nome que nao diz "
                    "nada (ESPECI, DS1, X_DESC). O rotulo da tela desempata o que o nome "
                    "da coluna nao resolve. Peca ao usuario o print da tela DA ENTIDADE "
                    "que voce esta mapeando, com um registro preenchido."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "Caminho do .png/.jpg que o usuario mandou.",
                        },
                        "entidade": {
                            "type": "string",
                            "enum": ["cliente", "fornecedor", "produto"],
                        },
                    },
                    "required": ["job_id", "entidade"],
                },
            },
        },
    },
    "ensinar_mapeamento": {
        "executor": _ensinar_mapeamento,
        "rotulo": "anotando o mapeamento no caderno",
        "schema": {
            "type": "function",
            "function": {
                "name": "ensinar_mapeamento",
                "description": (
                    "Grava no caderno que uma coluna da origem vira um campo do LC. "
                    "Use SEMPRE que o usuario responder uma duvida de mapeamento: e' "
                    "isso que faz o proximo banco parecido passar sozinho."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "entidade": {"type": "string", "enum": ["cliente", "fornecedor", "produto"]},
                        "campo_do_lc": {"type": "string", "description": "Ex: nome, cpf_cnpj, preco_venda."},
                        "coluna_da_origem": {"type": "string", "description": "Ex: ESPECI, RAZAO_SOCIAL."},
                    },
                    "required": ["entidade", "campo_do_lc", "coluna_da_origem"],
                },
            },
        },
    },
    "tentar_autocorrecao_job": {
        "executor": _tentar_autocorrecao_job,
        "rotulo": "aplicando autocorrecao no job com falha de runtime",
        "schema": {
            "type": "function",
            "function": {
                "name": "tentar_autocorrecao_job",
                "description": (
                    "Auto-healing: le os logs do job que falhou em runtime (ex.: Data truncation, "
                    "Column cannot be null, Foreign key violation), diagnostica a causa raiz, "
                    "aplica o patch no Java gerado em syspdv/gerado/<sistema>, recompila e "
                    "reenvia a migracao. Use SEMPRE que um job terminar com erros de JDBC. "
                    "Funciona APENAS para sistemas gerados dinamicamente pela MIA."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "ID do job que falhou (retornado por consultar_fila_migracoes).",
                        },
                        "sistema": {
                            "type": "string",
                            "description": "Nome do sistema de origem (ex.: microtech, paiva, muitosprodutos).",
                        },
                        "uf": {
                            "type": "string",
                            "description": "UF do cliente (ex.: PA, SP). Padrao: PA.",
                        },
                        "cidade": {
                            "type": "string",
                            "description": "Cidade do cliente. Opcional.",
                        },
                        "regime": {
                            "type": "string",
                            "description": "Regime tributario (SIMPLES, NORMAL, MEI). Padrao: SIMPLES.",
                        },
                    },
                    "required": ["job_id", "sistema"],
                },
            },
        },
    },
    "consultar_caderno": {
        "executor": _consultar_caderno,
        "rotulo": "abrindo o caderno de anotacoes",
        "schema": {
            "type": "function",
            "function": {
                "name": "consultar_caderno",
                "description": (
                    "Le o que ja se sabe sobre um sistema de origem: mapeamento "
                    "documentado e licoes aprendidas em migracoes anteriores. "
                    "Consulte SEMPRE antes de opinar sobre um sistema especifico."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sistema": {
                            "type": "string",
                            "description": (
                                "Nome do sistema de origem (ex: host, gdoor, sief)."
                            ),
                        }
                    },
                    "required": [],
                },
            },
        },
    },
    "anotar_no_caderno": {
        "executor": _anotar_no_caderno,
        "rotulo": "anotando no caderno",
        "schema": {
            "type": "function",
            "function": {
                "name": "anotar_no_caderno",
                "description": (
                    "Registra uma licao aprendida para as proximas migracoes. Use quando "
                    "o usuario ensinar uma regra, corrigir um erro seu, ou quando voce "
                    "descobrir algo nao obvio sobre um sistema. Anote fatos verificados, "
                    "nunca suposicoes."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "texto": {
                            "type": "string",
                            "description": (
                                "A licao, em uma frase objetiva e autocontida."
                            ),
                        },
                        "tipo": {
                            "type": "string",
                            "enum": [
                                "observacao",
                                "regra_de_negocio",
                                "erro_corrigido",
                                "mapeamento",
                            ],
                            "description": "Natureza da anotacao.",
                        },
                        "sistema": {
                            "type": "string",
                            "description": "Sistema de origem a que se refere, se aplicavel.",
                        },
                    },
                    "required": ["texto"],
                },
            },
        },
    },
    "consultar_resultado_migracao": {
        "executor": _consultar_resultado_migracao,
        "rotulo": "buscando o resultado da migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "consultar_resultado_migracao",
                "description": (
                    "Confere se uma migracao terminou e devolve o LINK para baixar "
                    "o .sql gerado (nunca o conteudo do arquivo em si). Use quando o "
                    "usuario perguntar se o arquivo ficou pronto ou onde baixar."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "Identificador da migracao (UUID).",
                        }
                    },
                    "required": ["job_id"],
                },
            },
        },
    },
    "cancelar_migracao": {
        "executor": _cancelar_migracao,
        "rotulo": "solicitando cancelamento da migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "cancelar_migracao",
                "description": (
                    "Cancela uma migracao em andamento. Use SOMENTE quando o "
                    "usuario pedir explicitamente para parar, cancelar ou abortar "
                    "a migracao. Nunca cancele por conta propria."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "Identificador da migracao (UUID) a cancelar.",
                        }
                    },
                    "required": ["job_id"],
                },
            },
        },
    },
    "analisar_banco_enviado": {
        "executor": _analisar_banco_enviado,
        "rotulo": "analisando o banco enviado",
        "schema": {
            "type": "function",
            "function": {
                "name": "analisar_banco_enviado",
                "description": (
                    "A MIA le o banco de origem por conta propria: detecta o SGBD "
                    "(Firebird, MySQL, SQL Server, etc.), le o schema (tabelas e colunas), "
                    "identifica qual sistema de origem e' provavelmente (gdoor, sief, etc.) "
                    "e propoe mapeamento. Use SEMPRE que o usuario anexar um banco "
                    "(.fdb/.fbk/.bak/.mdf) — a MIA deve tentar identificar sozinha antes "
                    "de perguntar. Devolve so' metadados agregados, nunca linhas de cliente."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload do banco."}
                    },
                    "required": ["job_id"],
                },
            },
        },
    },
    "listar_opcoes_de_migracao": {
        "executor": _listar_opcoes_de_migracao,
        "rotulo": "levantando as opcoes de migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "listar_opcoes_de_migracao",
                "description": (
                    "Lista os sistemas de origem conhecidos e as entidades que podem ser "
                    "migradas de um BANCO. Use preferencialmente DEPOIS de "
                    "analisar_banco_enviado, quando a MIA nao conseguir identificar o "
                    "sistema sozinha ou precisar confirmar com o usuario."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload do banco."}
                    },
                    "required": [],
                },
            },
        },
    },
    "ler_pdf_de_registro": {
        "executor": _ler_pdf_de_registro,
        "rotulo": "lendo o PDF do registro",
        "schema": {
            "type": "function",
            "function": {
                "name": "ler_pdf_de_registro",
                "description": (
                    "Le um PDF com UM registro real (ficha de produto, relatorio de "
                    "cadastro) e devolve o texto exato. Peca isso ao usuario quando os "
                    "nomes de coluna nao disserem nada: com os VALORES do registro em "
                    "maos, procurar_valores_na_tabela prova qual coluna e' qual. "
                    "PDF e' melhor que print: o texto vem exato, sem erro de leitura."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "job_id do documento que o usuario anexou.",
                        },
                        "entidade": {
                            "type": "string",
                            "description": "produto, cliente ou fornecedor.",
                        },
                    },
                    "required": ["job_id", "entidade"],
                },
            },
        },
    },
    "seguir_relacionamentos": {
        "executor": _seguir_relacionamentos,
        "rotulo": "seguindo as ligacoes entre as tabelas",
        "schema": {
            "type": "function",
            "function": {
                "name": "seguir_relacionamentos",
                "description": (
                    "Descobre para QUE TABELA cada coluna numerica aponta, conferindo "
                    "se os valores existem como id na outra tabela — prova por dado, "
                    "nao por nome. Segue a cadeia em niveis e perfila o destino. "
                    "Use quando faltar campo na tabela principal: legado normaliza "
                    "endereco (cliente -> endereco -> bairro/cidade/rua), e coluna "
                    "tipo `idendr` nao e' nome criptado, e' caminho. NAO peca print "
                    "por causa de campo que esta em tabela ligada — percorra."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "tabela": {"type": "string", "description": "Tabela de onde partir."},
                        "profundidade": {
                            "type": "integer",
                            "description": "Quantos saltos seguir (padrao 2).",
                        },
                    },
                    "required": ["job_id", "tabela"],
                },
            },
        },
    },
    "avaliar_tabelas_candidatas": {
        "executor": _avaliar_tabelas_candidatas,
        "rotulo": "conferindo quais tabelas tem dado de verdade",
        "schema": {
            "type": "function",
            "function": {
                "name": "avaliar_tabelas_candidatas",
                "description": (
                    "Ranqueia as tabelas que REALMENTE guardam uma entidade, por "
                    "evidencia nos DADOS: quantas linhas tem, quais campos do LC "
                    "aparecem nos valores, e o quanto estao preenchidos. "
                    "Use ANTES de perguntar qual tabela e' qual. Tabela sem linha nao "
                    "entra: oferecer uma tabela vazia faz a migracao rodar sem erro e "
                    "entregar ZERO registro. Codigo de barras pesa mais que descricao, "
                    "porque quase so' produto tem."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "entidade": {
                            "type": "string",
                            "description": "produto, cliente ou fornecedor.",
                        },
                    },
                    "required": ["job_id", "entidade"],
                },
            },
        },
    },
    "conferir_tabela_escolhida": {
        "executor": _conferir_tabela_escolhida,
        "rotulo": "conferindo a tabela que o usuario escolheu",
        "schema": {
            "type": "function",
            "function": {
                "name": "conferir_tabela_escolhida",
                "description": (
                    "Confere nos DADOS se a tabela que o usuario escolheu se sustenta. "
                    "Chame SEMPRE depois que ele responder, ANTES de gravar. Ele nao ve "
                    "o banco e escolhe pelo nome que faz sentido para ele — em "
                    "2026-08-27 escolheu uma tabela vazia e a migracao teria entregue "
                    "zero produto sem nenhum erro. Se nao se sustentar, a resposta traz "
                    "a evidencia e a candidata melhor para voce mostrar a ele."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "entidade": {"type": "string", "description": "produto, cliente ou fornecedor."},
                        "tabela": {"type": "string", "description": "A tabela que o usuario escolheu."},
                    },
                    "required": ["job_id", "entidade", "tabela"],
                },
            },
        },
    },
    "perfilar_colunas": {
        "executor": _perfilar_colunas,
        "rotulo": "identificando o que cada coluna guarda",
        "schema": {
            "type": "function",
            "function": {
                "name": "perfilar_colunas",
                "description": (
                    "Descobre O QUE cada coluna guarda olhando os VALORES: codigo de "
                    "barras (confere o digito verificador), CNPJ, CPF, email, UF, CEP, "
                    "data, dinheiro, telefone, flag, descricao. Devolve a EVIDENCIA de "
                    "cada deteccao (quantos valores casaram, de quantos) e diz se a "
                    "tabela parece de produto ou de pessoa. "
                    "Use logo depois de achar a tabela: resolve o mapeamento de coluna "
                    "sem perguntar nada, mesmo com nome abreviado (dscr, ean, fn). "
                    "Campos com varias candidatas vem em lista, ordenadas por evidencia "
                    "e por preenchimento — coluna quase toda vazia nao e' a principal."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "tabela": {"type": "string", "description": "Tabela a perfilar."},
                        "linhas": {
                            "type": "integer",
                            "description": "Quantas linhas analisar (padrao 150).",
                        },
                    },
                    "required": ["job_id", "tabela"],
                },
            },
        },
    },
    "procurar_valores_no_banco": {
        "executor": _procurar_valores_no_banco,
        "rotulo": "varrendo o banco inteiro atras do registro",
        "schema": {
            "type": "function",
            "function": {
                "name": "procurar_valores_no_banco",
                "description": (
                    "VARRE TODAS AS TABELAS do banco de uma vez procurando os valores de "
                    "um registro real, e diz em qual TABELA e COLUNA cada um esta. "
                    "Use SEMPRE que nao souber onde uma entidade mora — nao pergunte "
                    "nome de tabela ao usuario: ELE NAO SABE, e nao tem acesso ao banco. "
                    "Ele so' tem a ficha de um produto. Uma chamada resolve: leve os "
                    "valores da ficha e a ferramenta acha o cadastro. "
                    "Prefira valores RAROS (descricao completa, codigo de barras) — "
                    "preco e codigo curto batem em tabela de movimento e nao provam nada. "
                    "Leva alguns segundos mesmo em dump de 100 MB."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "valores": {
                            "type": "object",
                            "description": (
                                "{rotulo: valor} do registro real. Ex: "
                                '{"descricao": "#ESM.RISQ.CINT.PEROLA BL.8ML", '
                                '"codigo": "6114", "venda": "5.00"}'
                            ),
                        },
                    },
                    "required": ["job_id", "valores"],
                },
            },
        },
    },
    "amostrar_tabela": {
        "executor": _amostrar_tabela,
        "rotulo": "olhando o formato dos dados da tabela",
        "schema": {
            "type": "function",
            "function": {
                "name": "amostrar_tabela",
                "description": (
                    "Mostra o FORMATO dos valores de cada coluna de uma tabela (texto de "
                    "N chars, inteiro, decimal, data) — mascarado, sem expor conteudo. "
                    "Use quando o nome da coluna nao disser nada. Serve para estreitar "
                    "as candidatas antes de pedir um registro real ao usuario."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "tabela": {"type": "string", "description": "Nome da tabela na origem."},
                        "linhas": {"type": "integer", "description": "Quantas amostrar (padrao 5)."},
                    },
                    "required": ["job_id", "tabela"],
                },
            },
        },
    },
    "procurar_valores_na_tabela": {
        "executor": _procurar_valores_na_tabela,
        "rotulo": "procurando os valores do registro nas colunas",
        "schema": {
            "type": "function",
            "function": {
                "name": "procurar_valores_na_tabela",
                "description": (
                    "PROVA qual coluna e' qual. Recebe valores de um registro REAL que o "
                    "usuario forneceu (leu de um PDF, print, ou digitou) e devolve em QUAL "
                    "COLUNA cada um aparece. Batida exata e' prova objetiva: se o nome do "
                    "produto do PDF esta na coluna 'dscr', entao 'dscr' e' o nome. "
                    "Use isto em vez de adivinhar pelo nome da coluna. Devolve nome de "
                    "coluna, nunca conteudo da tabela."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do banco staged."},
                        "tabela": {"type": "string", "description": "Tabela onde procurar."},
                        "valores": {
                            "type": "object",
                            "description": (
                                "{rotulo: valor} do registro real, ex: "
                                '{"nome do produto": "COCA COLA 2L", "preco": "12,50"}. '
                                "Rotulo e' como o usuario chamou; valor e' o conteudo."
                            ),
                        },
                    },
                    "required": ["job_id", "tabela", "valores"],
                },
            },
        },
    },
    "registrar_dono_do_banco": {
        "executor": _registrar_dono_do_banco,
        "rotulo": "guardando o dono do banco",
        "schema": {
            "type": "function",
            "function": {
                "name": "registrar_dono_do_banco",
                "description": (
                    "Grava qual USUARIO abre o banco de um sistema em modo embedded. "
                    "Use quando a leitura falhar com erro de LOGIN (ISC 335545106) e o "
                    "usuario disser qual conta a aplicacao usa. Fornecedor as vezes "
                    "trava a role SYSDBA; o engine embedded confia na identidade local "
                    "e abre como o dono, sem senha. Depois de gravar, a leitura passa a "
                    "tentar esse usuario sozinha — inclusive em bancos futuros."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sistema": {"type": "string", "description": "Sistema, ex: gfil."},
                        "usuario": {"type": "string", "description": "Dono do banco, ex: GFILMASTER."},
                        "resposta_do_usuario": {
                            "type": "string",
                            "description": "O que o usuario respondeu, com as palavras dele.",
                        },
                    },
                    "required": ["sistema", "usuario", "resposta_do_usuario"],
                },
            },
        },
    },
    "ensinar_tabela_da_entidade": {
        "executor": _ensinar_tabela_da_entidade,
        "rotulo": "aprendendo qual tabela guarda a entidade",
        "schema": {
            "type": "function",
            "function": {
                "name": "ensinar_tabela_da_entidade",
                "description": (
                    "Grava que UMA TABELA da origem guarda UMA ENTIDADE (ex: a tabela "
                    "'cli' guarda 'cliente'). Use quando criar_pacote_sistema_novo "
                    "devolver 'nenhuma_tabela_reconhecida' e o usuario disser qual e' "
                    "qual. Sistema legado costuma abreviar nome de tabela, e ai nenhuma "
                    "pista de nome casa. Sem gravar, o proximo banco do mesmo cliente "
                    "pergunta tudo de novo. Diferente de ensinar_mapeamento, que ensina "
                    "COLUNA. SO' CHAME DEPOIS QUE O USUARIO RESPONDER: nao e' para "
                    "registrar palpite seu — o caderno vira fato para toda conversa futura."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "entidade": {
                            "type": "string",
                            "description": "produto, cliente ou fornecedor.",
                        },
                        "tabela": {
                            "type": "string",
                            "description": "Nome da tabela na origem, como veio no schema.",
                        },
                        "job_id": {
                            "type": "string",
                            "description": (
                                "job_id do banco. SEMPRE passe: com ele eu confiro nos "
                                "dados antes de gravar, e recuso tabela vazia mesmo "
                                "que o usuario tenha afirmado que e' ela."
                            ),
                        },
                        "resposta_do_usuario": {
                            "type": "string",
                            "description": (
                                "O que o USUARIO respondeu, com as palavras dele. "
                                "Obrigatorio. Se ele ainda nao respondeu, nao chame "
                                "esta ferramenta — pergunte e espere."
                            ),
                        },
                    },
                    "required": ["entidade", "tabela", "resposta_do_usuario"],
                },
            },
        },
    },
    "validar_estrutura_da_migracao": {
        "executor": _validar_estrutura_da_migracao,
        "rotulo": "conferindo a estrutura do SQL gerado",
        "schema": {
            "type": "function",
            "function": {
                "name": "validar_estrutura_da_migracao",
                "description": (
                    "Camada 1 do protocolo de validacao: baixa o .sql gerado e confere "
                    "se TODA coluna dos INSERT existe em banco_novo.sql. Rode SEMPRE "
                    "antes de dizer que a migracao esta aprovada. Coluna inexistente nao "
                    "quebra a geracao do dump — quebra o import na maquina do cliente, "
                    "depois que todo mundo deu a migracao por boa."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "jobId da migracao concluida."}
                    },
                    "required": ["job_id"],
                },
            },
        },
    },
    "corrigir_anotacao": {
        "executor": _corrigir_anotacao,
        "rotulo": "corrigindo uma anotacao antiga do caderno",
        "schema": {
            "type": "function",
            "function": {
                "name": "corrigir_anotacao",
                "description": (
                    "Marca uma licao ANTERIOR do caderno como errada e grava a versao "
                    "certa. Use quando descobrir que algo que voce anotou no passado nao "
                    "se sustenta — codigo do worker provou o contrario, o usuario mostrou "
                    "que estava errado, ou a origem da informacao era ruim. A licao antiga "
                    "nao e' apagada (fica no historico), mas deixa de ser entregue. "
                    "Sem isso, uma conclusao errada volta como verdade para sempre."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "quando": {
                            "type": "string",
                            "description": "Timestamp exato da licao errada, como veio de consultar_caderno.",
                        },
                        "texto": {
                            "type": "string",
                            "description": (
                                "A versao correta, dizendo O QUE estava errado e QUAL "
                                "evidencia prova o contrario."
                            ),
                        },
                        "sistema": {"type": "string", "description": "Sistema, se a licao for de um."},
                    },
                    "required": ["quando", "texto"],
                },
            },
        },
    },
    "iniciar_migracao_banco": {
        "executor": _iniciar_migracao_banco,
        "rotulo": "enviando o banco para migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "iniciar_migracao_banco",
                "description": (
                    "Dispara a migracao de um banco JA staged, com o sistema e as "
                    "entidades confirmadas. Pode receber regras de execucao adaptativas. "
                    "Se 'entidades' vier vazio, o motor migra TUDO — confirme antes."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload do banco."},
                        "sistema": {
                            "type": "string",
                            "description": "Sistema de origem (pode vir de analisar_banco_enviado ou confirmado pelo usuario).",
                        },
                        "uf": {"type": "string", "description": "UF de 2 letras (ex: PA)."},
                        "entidades": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Entidades a migrar, exatamente como em listar_opcoes_de_migracao "
                                "(ex: [\"PRODUTO\",\"CLIENTE\"]). Vazio = tudo."
                            ),
                        },
                        "cidade": {"type": "string", "description": "Cidade padrao, opcional."},
                        "regime": {"type": "string", "enum": ["SIMPLES", "NORMAL"]},
                        "cnpj_destino": {"type": "string", "description": "So digitos, opcional."},
                        "pg_versao": {
                            "type": "string",
                            "description": (
                                "So' para origem PostgreSQL (.backup/.dump): versao do servidor "
                                "de origem (ex: '14'). O worker escolhe a imagem Docker do "
                                "pg_restore por ela. Pergunte ao usuario antes de migrar."
                            ),
                        },
                        "regras_execucao": {
                            "type": "object",
                            "description": (
                                "Regras adaptativas opcionais (transformacoes, defaults, validacoes). "
                                "Para banco, sao validadas e registradas; aplicacao completa nos "
                                "dados ainda depende de exportacao futura de registros transformados."
                            ),
                        },
                    },
                    "required": ["job_id", "sistema", "uf"],
                },
            },
        },
    },
    "ler_planilha_enviada": {
        "executor": _ler_planilha_enviada,
        "rotulo": "lendo a planilha enviada",
        "schema": {
            "type": "function",
            "function": {
                "name": "ler_planilha_enviada",
                "description": (
                    "Le uma planilha Excel (.xlsx/.xls) que o usuario anexou no chat: "
                    "abas disponiveis, nomes das colunas e uma pequena amostra de linhas. "
                    "Use SEMPRE que o usuario anexar um arquivo .xlsx/.xls (mensagem "
                    "traz '[arquivo enviado — job_id: ...]') antes de propor qualquer "
                    "mapeamento ou migracao. Nao confunda com job_id de migracao no "
                    "worker — planilha recem-enviada ainda nao foi migrada."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload (veio na mensagem do usuario)."},
                        "aba": {"type": "string", "description": "Nome da aba a ler. Omitir usa a primeira aba."},
                    },
                    "required": ["job_id"],
                },
            },
        },
    },
    "propor_mapeamento_planilha": {
        "executor": _propor_mapeamento_planilha,
        "rotulo": "propondo o mapeamento de colunas",
        "schema": {
            "type": "function",
            "function": {
                "name": "propor_mapeamento_planilha",
                "description": (
                    "Propoe, para os campos de uma entidade (produto/cliente/receber), "
                    "qual coluna da planilha corresponde, com nivel de confianca. Use "
                    "depois de ler a planilha. Campos em 'precisa_confirmacao_do_usuario' "
                    "DEVEM ser perguntados ao usuario antes de migrar — nunca decida "
                    "sozinha por ele."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload da planilha."},
                        "entidade": {
                            "type": "string",
                            "enum": ["produto", "cliente", "receber"],
                            "description": "O que esta planilha representa.",
                        },
                        "aba": {"type": "string", "description": "Nome da aba. Omitir usa a primeira aba."},
                    },
                    "required": ["job_id", "entidade"],
                },
            },
        },
    },
    "iniciar_migracao_planilha": {
        "executor": _iniciar_migracao_planilha,
        "rotulo": "enviando a planilha para migracao",
        "schema": {
            "type": "function",
            "function": {
                "name": "iniciar_migracao_planilha",
                "description": (
                    "Aplica o mapeamento JA CONFIRMADO PELO USUARIO sobre a planilha "
                    "inteira e dispara a migracao de verdade no motor. So chame depois "
                    "que o usuario confirmar explicitamente os campos ambiguos que "
                    "propor_mapeamento_planilha apontou. Devolve um jobId NOVO (do "
                    "motor de migracao, diferente do job_id do upload) — use esse novo "
                    "id com consultar_status_migracao para acompanhar."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "job_id do upload da planilha."},
                        "entidade": {
                            "type": "string",
                            "enum": ["produto", "cliente", "receber"],
                        },
                        "mapeamento": {
                            "type": "object",
                            "description": (
                                "Campo do importador -> nome da coluna na planilha. "
                                "Ex: {\"nome\": \"Descricao\", \"ncm\": \"NCM\"}."
                            ),
                            "additionalProperties": {"type": "string"},
                        },
                        "uf": {"type": "string", "description": "UF de 2 letras (ex: PA)."},
                        "cidade": {"type": "string", "description": "Cidade padrao, opcional."},
                        "regime": {"type": "string", "enum": ["SIMPLES", "NORMAL"]},
                        "cnpj_destino": {"type": "string", "description": "So digitos, opcional."},
                        "aba": {"type": "string", "description": "Nome da aba. Omitir usa a primeira aba."},
                        "regras_execucao": {
                            "type": "object",
                            "description": (
                                "REGRAS DINAMICAS da migracao, construidas a partir da intencao "
                                "do usuario. Ex: {\"transformacoes\": [{\"campo\": \"preco_venda\", "
                                "\"expressao\": \"preco_custo * 1.30\"}], \"defaults\": [{\"campo\": "
                                "\"preco_custo\", \"valor\": \"10.00\"}], \"validacoes\": [{\"campo\": "
                                "\"nome\", \"condicao\": \"nome != ''\", \"mensagem\": \"Nome obrigatorio\"}]}. "
                                "Se o usuario nao pedir nada de especial, omita este campo."
                            ),
                            "properties": {
                                "entidades": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": "Entidades selecionadas explicitamente pelo usuario."
                                },
                                "transformacoes": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "campo": {"type": "string"},
                                            "expressao": {"type": "string"},
                                        },
                                        "required": ["campo", "expressao"],
                                    },
                                },
                                "defaults": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "campo": {"type": "string"},
                                            "valor": {"type": "string"},
                                        },
                                        "required": ["campo", "valor"],
                                    },
                                },
                                "validacoes": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "campo": {"type": "string"},
                                            "condicao": {"type": "string"},
                                            "mensagem": {"type": "string"},
                                        },
                                        "required": ["campo", "condicao", "mensagem"],
                                    },
                                },
                            },
                        },
                    },
                    "required": ["job_id", "entidade", "mapeamento", "uf"],
                },
            },
        },
    },
}


def schemas() -> list[dict[str, Any]]:
    return [f["schema"] for f in FERRAMENTAS.values()]


def rotulo(nome: str) -> str:
    ferramenta = FERRAMENTAS.get(nome)
    return ferramenta["rotulo"] if ferramenta else f"executando {nome}"


async def executar(nome: str, argumentos: dict[str, Any]) -> str:
    """Roda a ferramenta e devolve o resultado ja serializado e limitado."""
    ferramenta = FERRAMENTAS.get(nome)
    if not ferramenta:
        # `mia-opcoes`, `mia-localidade` e `mia-acompanha` sao BLOCOS DE TEXTO
        # que a MIA escreve na resposta — nao ferramentas. Ela ja' confundiu os
        # dois (2026-08-27) e gastou uma rodada inteira numa chamada que nao
        # existe. Dizer isso aqui corrige na rodada seguinte em vez de deixar
        # ela tentar de novo.
        if nome.startswith("mia-") or nome.startswith("mia_"):
            return json.dumps(
                {
                    "erro": "isso_nao_e_ferramenta",
                    "detalhe": (
                        f"'{nome}' e' um bloco de TEXTO que voce escreve dentro da "
                        "resposta, entre crases, nao uma ferramenta para chamar. "
                        "Escreva o bloco na sua mensagem e o chat desenha os cartoes."
                    ),
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "erro": f"Ferramenta desconhecida: {nome}",
                "ferramentas_validas": sorted(FERRAMENTAS),
            },
            ensure_ascii=False,
        )
    try:
        resultado = await ferramenta["executor"](**argumentos)
    except TypeError as e:
        return json.dumps(
            {"erro": "argumentos_invalidos", "detalhe": str(e)[:200]}, ensure_ascii=False
        )
    except Exception as e:  # noqa: BLE001 - falha de ferramenta nao derruba a conversa
        return json.dumps(
            {"erro": "falha_na_ferramenta", "detalhe": str(e)[:300]}, ensure_ascii=False
        )

    return _serializar_com_limite(resultado)


def _encolher_listas(valor: Any, manter: int) -> Any:
    """Corta listas longas mantendo os primeiros itens, recursivamente."""
    if isinstance(valor, list):
        cortada = [_encolher_listas(v, manter) for v in valor[:manter]]
        if len(valor) > manter:
            cortada.append(f"... mais {len(valor) - manter} item(ns) omitido(s)")
        return cortada
    if isinstance(valor, dict):
        return {k: _encolher_listas(v, manter) for k, v in valor.items()}
    return valor


def _serializar_com_limite(resultado: Any) -> str:
    """Serializa cabendo no limite, SEM quebrar o JSON.

    A versao antiga fatiava a string ja serializada e devolvia JSON invalido
    ("Unterminated string") — o modelo recebia lixo e nao tinha como saber que
    faltava pedaco. Aqui o que encolhe e' o DADO: listas longas perdem itens do
    fim e ganham um marcador dizendo quantos sumiram. Se nem assim couber,
    devolve um envelope valido com previa em texto.
    """
    texto = json.dumps(resultado, ensure_ascii=False, default=str)
    if len(texto) <= LIMITE_RESPOSTA_CHARS:
        return texto

    for manter in (20, 10, 5, 3, 1):
        texto = json.dumps(
            _encolher_listas(resultado, manter), ensure_ascii=False, default=str
        )
        if len(texto) <= LIMITE_RESPOSTA_CHARS:
            return texto

    bruto = json.dumps(resultado, ensure_ascii=False, default=str)
    return json.dumps(
        {
            "truncado": True,
            "motivo": f"resultado tem {len(bruto)} chars, acima do limite de {LIMITE_RESPOSTA_CHARS}",
            "previa": bruto[: LIMITE_RESPOSTA_CHARS - 300],
        },
        ensure_ascii=False,
    )
