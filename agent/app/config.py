"""Configuracao da MIA. Tudo por variavel de ambiente — nada hard-coded."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / "agent" / ".env")

# --- Cerebro (OpenAI-compativel: OpenRouter hoje, OmniRoute/Claude depois) ---
LLM_BASE_URL = os.getenv("MIA_LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
LLM_API_KEY = os.getenv("MIA_LLM_API_KEY", "")
# MIA_LLM_MODEL aceita UM modelo ou uma CADEIA separada por virgula. A cadeia
# existe porque o roteador automatico do gateway nao e' confiavel: em
# 2026-08-27 o `auto/best-free` tentou 4 provedores free e todos devolveram
# 502/429, e a MIA morreu na primeira falha. Com cadeia, ela desce a lista ate
# alguem responder. O primeiro da lista continua sendo o preferido.
LLM_MODELOS = tuple(
    m.strip()
    for m in os.getenv("MIA_LLM_MODEL", "minimax/minimax-m3:free").split(",")
    if m.strip()
) or ("minimax/minimax-m3:free",)
# Modelo preferido — o que aparece no /health e o que ferramentas de uma
# chamada so' (visao) usam.
LLM_MODEL = LLM_MODELOS[0]

# --- Motor de migracao (worker-java existente — NUNCA modificado) ---
WORKER_URL = os.getenv("MIA_WORKER_URL", "http://127.0.0.1:8080").rstrip("/")
WORKER_ADMIN_SENHA = os.getenv("MIA_WORKER_ADMIN_SENHA", "")

# --- Servico ---
PORTA = int(os.getenv("MIA_PORT", "8090"))
# Teto de chamadas de ferramenta numa unica resposta. Era 6, dimensionado
# quando a MIA tinha meia duzia de ferramentas de consulta. Descobrir um sistema
# novo hoje gasta mais que isso so' no caminho legitimo: caderno -> analisar ->
# avaliar candidatas -> perfilar colunas -> seguir relacionamentos -> conferir a
# escolha -> ensinar -> gerar pacote. Com 6, ela era interrompida no meio do
# trabalho e o usuario via "entrei em loop" — quando nao havia loop nenhum.
MAX_RODADAS_FERRAMENTA = int(os.getenv("MIA_MAX_TOOL_ROUNDS", "14"))
TIMEOUT_LLM = float(os.getenv("MIA_LLM_TIMEOUT", "120"))
# Timeout granular: `connect` curto separa "gateway parado" (falha em 5s, da'
# para tentar o proximo modelo) de "modelo pensando" (pode levar 2 minutos e e'
# normal). Com um numero unico de 120s, gateway fora do ar prendia a conversa
# por dois minutos antes de tentar o proximo da cadeia.
TIMEOUT_LLM_CONEXAO = float(os.getenv("MIA_LLM_TIMEOUT_CONEXAO", "5"))
# Tentativas no MESMO modelo antes de descer a cadeia. 502/429/timeout do
# provedor sao frequentemente instantaneos e passageiros; trocar de modelo na
# primeira falha desperdicava o modelo que estava funcionando.
TENTATIVAS_POR_MODELO = int(os.getenv("MIA_LLM_TENTATIVAS", "2"))
# Espera entre as tentativas do mesmo modelo.
ESPERA_ENTRE_TENTATIVAS = float(os.getenv("MIA_LLM_ESPERA_RETRY", "1.5"))

# Provedor explicito em vez de adivinhar pela URL. `openrouter` em
# MIA_LLM_BASE_URL era o unico sinal para mandar HTTP-Referer/X-Title — um
# proxy local apontando para o OpenRouter nao seria reconhecido.
LLM_PROVEDOR = os.getenv(
    "MIA_LLM_PROVEDOR",
    "openrouter" if "openrouter" in LLM_BASE_URL else "generico",
).strip().lower()
TIMEOUT_WORKER = float(os.getenv("MIA_WORKER_TIMEOUT", "30"))
# Upload de banco de origem pode levar minutos (arquivos de GB). Separado de
# TIMEOUT_WORKER porque consulta de status precisa ser rapida, upload nao.
TIMEOUT_UPLOAD = float(os.getenv("MIA_UPLOAD_TIMEOUT", "1800"))  # 30 min

# URL pela qual o CHAT (porta 3010, outra origem) alcanca o agente (porta
# 8090) para baixar arquivos — ex.: o .sql gerado por uma migracao. Separado
# de PORTA porque em producao o agente pode estar atras de outro host/porta
# publica diferente do bind local.
AGENTE_URL_PUBLICA = os.getenv("MIA_AGENTE_URL_PUBLICA", f"http://localhost:{PORTA}").rstrip("/")

# Intervalo real de espera (segundos) entre duas checagens seguidas de status
# de migracao AINDA EM ANDAMENTO, dentro da mesma resposta. Sem isso, o loop
# de ferramentas consulta o status varias vezes em fracoes de segundo, estoura
# MAX_RODADAS_FERRAMENTA quase instantaneamente e desiste antes da migracao
# ter tido qualquer chance real de terminar — obrigando o usuario a perguntar
# de novo manualmente mesmo com o job pronto ha muito tempo (bug real
# observado: job concluido em ~1min, MIA nunca contou pro usuario sozinha).
INTERVALO_POLLING_SEGUNDOS = float(os.getenv("MIA_POLLING_INTERVAL_SEG", "5"))

# --- Caderno de anotacoes (memoria evolutiva) ---
CADERNO_DIR = Path(os.getenv("MIA_CADERNO_DIR", str(RAIZ / "caderno")))

# Origem declarada ao OpenRouter (exigido pelo free tier para ranking/limites)
APP_TITULO = "MIA - Migracao Inteligente Adaptativa"
APP_URL = os.getenv("MIA_APP_URL", "http://localhost:3010")


# Valor que o .env.example traz; conta como "nao configurado".
_PLACEHOLDER = "cole-sua-chave"


def configurada() -> bool:
    """True so quando existe uma chave de verdade.

    O placeholder do .env.example passaria num teste de "nao vazio" e a falha
    apareceria so' na primeira pergunta, como 401 incompreensivel.
    """
    chave = LLM_API_KEY.strip()
    return bool(chave) and _PLACEHOLDER not in chave
