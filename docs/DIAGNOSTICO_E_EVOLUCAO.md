# Diagnóstico e Plano de Evolução — MIA

> Levantamento técnico e teste de uso real executados em **2026-12-07**.

## 1. Visão Geral da Arquitetura

A **MIA (Migração Inteligente Adaptativa)** é composta por três blocos principais no workspace `mia/`, integrados via HTTP ao `worker-java` (porta `8080`) do projeto `migrador-web-local`:

1. **Frontend Chat (`chat/`, Next.js 15 / React 19, porta `3010`)**
   - Interface conversacional via SSE (`POST /chat`) com barra de saúde (`Cabecalho.tsx`), cartões clicáveis (`CartoesOpcao.tsx`), combobox UF/Cidade (`ComboLocalidade.tsx`), acompanhamento de migração (`AcompanhaMigracao.tsx`) e galeria `/demo`.
2. **Serviço Agente (`agent/`, FastAPI, porta `8090`)**
   - Endpoints REST/SSE: `/health`, `/modelos`, `/caderno`, `/localidades/estados`, `/localidades/cidades`, `/upload`, `/chat`, `/status/{job_id}`, `/download/{job_id}`.
   - Loop de tool use (`agent/app/loop.py`) com até 14 rodadas, throttling real de polling e prompt dinâmico alimentado por RAG local (`fastembed` ONNX `paraphrase-multilingual-MiniLM-L12-v2` com fallback lexical).
   - Cliente LLM OpenAI-compatível (`agent/app/llm.py`) com cadeia de fallback entre modelos e parser SSE para `content` e `tool_calls`.
   - Caderno evolutivo (`caderno/`): 33 sementes em `caderno/semente/`, dicionário dinâmico em `caderno/aprendido/dicionario.json` e lições append-only com retificação em `caderno/aprendido/licoes.jsonl`.
3. **Motor Python (`domain/`, `application/`, `infrastructure/`, `base_conhecimento/`)**
   - Contratos (`MigrationStep`, `SourceAdapter`, `TargetAdapter`, `MemoriaRepository`, `VisionAdapter`).
   - Sanitização (telefone, nulos, encoding CP1252, moeda), motor heurístico de score, regras de execução via AST segura (`domain/mapeamento/regras_execucao.py`), ordenação topológica (`domain/ordenacao/topologico.py`), analisador de logs JDBC (`domain/diagnostico/analisador_log_worker.py`) e 28 sistemas em `base_conhecimento/*.json`.
   - Leitores locais: `LeitorExcel`, parser streaming de dump `.sql` (`amostra_dados.py`), detector de SGBD/ODS (`detectar_sgbd.py`) e `FirebirdAdapter` via helper Java/Jaybird.

---

## 2. Resultado dos Testes Executados (2026-12-07)

### Testes Automatizados
- **Python (`pytest`)**: **324 testes passando** quando executados por suíte:
  - `tests/domain`, `tests/application`, `tests/infrastructure` + golden datasets: **155 passed** (`1.51s`).
  - `tests/agent`: **169 passed, 11 warnings** (`17.68s`).
  - Observação: `tests/agent/tools/test_banco.py` emite `PytestUnhandledThreadExceptionWarning` (`UnicodeDecodeError: 'utf-8' codec can't decode byte 0xca`) na leitura de stdout/stderr de subprocessos no Windows.
- **Frontend (`chat/`: `npm test` / `vitest run`)**: **falhou ao iniciar** porque o binário `chat/node_modules/@esbuild/win32-x64/esbuild.exe` está ausente.

### Teste Real de Uso (API + Tools + Navegador)
Executado com `worker-java` ativo na porta `8080`, agente FastAPI na porta `8090`, chat Next.js na porta `3010` e OmniRoute (`127.0.0.1:20128`) fora do ar:

- `GET /health` → `200 OK` (`motor_disponivel: true`, `sistemas_no_caderno: 33`).
- `GET /localidades/estados` e `/localidades/cidades?uf=PA&filtro=belem` → OK (`28` estados; Belém `id_cidade: "184"`).
- `POST /upload` com `.xlsx` e `.sql` (`laboratorio/sysnova.sql`) → staging OK (`aguardando_mapeamento` e `aguardando_sistema_e_entidades`).
- `POST /chat` e UI em `http://localhost:3010` → carregou sem erros de console/hidratação, mostrou as 3 pílulas de status, enviou mensagem via `Enter`, exibiu `pensando…` e retornou balão de erro claro porque o OmniRoute (`127.0.0.1:20128`) estava offline.
- `http://localhost:3010/demo` → cartões e tabelas renderizaram e responderam via teclado; o card de acompanhamento exibiu **JSON bruto e `NaN%`** (`{"erro":"Job não encontrado"} · NaN%`) quando `/status/{job_id}` devolveu `INDISPONIVEL`.
- Execução direta das tools (`registry.executar`):
  - `validar_estrutura_da_migracao` falhou com `{"erro": "falha_na_ferramenta", "detalhe": "'bytes'"}`.
  - `propor_mapeamento_planilha` em planilha de 6 colunas produziu `preco_venda` e `preco_venda2` na mesma coluna (`Preco Venda`) e 13 falsos positivos em `precisa_confirmacao_do_usuario` (ex.: `cofins -> Codigo`, `balanca -> EAN`).
  - `LeitorExcel` manteve o `.xlsx` travado no Windows (`PermissionError: [WinError 32]`).
  - `analisar_banco_enviado`, `avaliar_tabelas_candidatas`, `perfilar_colunas` e `seguir_relacionamentos` executaram em `sysnova.sql`.

---

## 3. Bugs Encontrados e Pontos de Melhoria

### Prioridade Crítica
1. **`validar_estrutura_da_migracao` quebrada (`KeyError: 'bytes'`)**
   - `agent/app/tools/worker.py` (`obter_bytes_resultado`) retorna `{"ok": True, "conteudo": ...}`, enquanto `agent/app/tools/registry.py` (`_validar_estrutura_da_migracao`) acessa `bruto["bytes"]`.
2. **Geração Java e Self-Healing desconectados do `worker-java`**
   - `gerador_java.py` grava e compila em `syspdv/gerado/<sistema>/`, porém `FabricaMigracao.java` no `worker-java` não referencia `syspdv.gerado` (qualquer sistema novo cai no `default` e executa `MigracaoSyspdv`).
   - O código Java gerado emite sempre `CAST(... AS VARCHAR(255) CHARACTER SET OCTETS)` (sintaxe exclusiva do Firebird), mesmo quando a origem é dump MySQL, não preenche colunas `NOT NULL` obrigatórias no destino e não gera classe `AdaptadorMigracao`.
   - `self_healing.py` aplica patch de `VALOR_NULO` procurando `octets(rs, "<coluna_destino>")` (quando o `ResultSet` traz o nome da coluna de origem), mistura `fornecedor`/`fornecedores` no nome do Step e recompila apenas em `syspdv/gerado/_classes` sem recarregar o worker.
3. **Mapeamento heurístico de planilhas com duplicatas e excesso de falsos positivos**
   - `application/use_cases/mapear_campos.py` avalia cada campo de destino de forma isolada, sem exclusividade para colunas já aceitas com alta confiança nem filtro contra reutilização ruidosa.
4. **Card `AcompanhaMigracao` exibe `NaN%` e JSON bruto em `INDISPONIVEL`**
   - `/status/{job_id}` em `agent/app/main.py` não envia `progresso: null, total: null` quando retorna `INDISPONIVEL`, e `AcompanhaMigracao.tsx` testa apenas `=== null` (não `== null` / `typeof === "number"`), calculando `undefined / undefined` → `NaN%`.

### Prioridade Média
5. **Vazamento de file handle no `LeitorExcel`**: `openpyxl.load_workbook(..., read_only=True)` não é fechado (`workbook.close()`), mantendo `.xlsx` travado em `agent/uploads/` no Windows.
6. **Descoberta de tabelas/relacionamentos presa a dumps `.sql`**: `_seguir_relacionamentos` (`registry.py`) e `avaliar_candidatas.py` chamam `amostra_dados.linhas_de_todas_as_tabelas(caminho)` diretamente em vez de usar `FonteDeLinhas`, deixando `.fdb` Firebird de fora.
7. **Encoding em subprocesso Windows (`firebird_adapter.py`)**: `subprocess.run(..., text=True)` sem `encoding="utf-8", errors="replace"` causa `UnicodeDecodeError` na thread leitora com mensagens CP1252/CP850.
8. **34 crash logs `hs_err_pid*.log` e `replay_pid*.log` na raiz** por OOM da JVM ao invocar `java`/`javac` sem `-Xmx` controlado.
9. **Testes do frontend (`chat/`) quebrados** por ausência de `node_modules/@esbuild/win32-x64/esbuild.exe`.
10. **UX e consistência menores**:
    - `ComboLocalidade.tsx` compara `c.nome === bloco.cidadeSugerida` de forma sensível a caixa/acento (`"Belem"` vs `"Belém"`).
    - `ComboLocalidade` não está incluído na galeria `/demo`.
    - `planilha.py` exige `nome` apenas para `cliente` e migra uma entidade por chamada.

---

## 4. Roadmap de Evolução (O que Falta)

1. **Correções rápidas de confiabilidade (curto prazo)**
   - Corrigir `bruto["conteudo"]` em `_validar_estrutura_da_migracao` + adicionar teste de integração do wrapper.
   - Corrigir `AcompanhaMigracao.tsx` e `/status/{job_id}` para nunca gerar `NaN%` nem expor JSON bruto ao usuário; incluir `ComboLocalidade` em `/demo` e normalizar comparação de cidade.
   - Fechar explicitamente o workbook em `LeitorExcel` (context manager / `close()`).
   - Eliminar duplicatas e falsos positivos no `mapear_campos.py` / `propor_mapeamento_planilha`.
   - Adicionar `encoding="utf-8", errors="replace"` em `firebird_adapter.py` e definir `-Xmx` conservador nas chamadas `java`/`javac`.
   - Restaurar `@esbuild/win32-x64` no `chat/` para voltar a rodar `vitest`.
2. **Integração real de pacotes gerados e self-healing no `worker-java`**
   - Gerar código compatível por SGBD (Firebird, MySQL, PostgreSQL) respeitando colunas `NOT NULL` e `JOIN`s descobertos por `seguir_relacionamentos`.
   - Definir mecanismo oficial de carregamento/registro de pacotes gerados e recompilação no `worker-java`, fechando o loop de auto-correção em runtime (incluindo `FOREIGN_KEY`, `DUPLICIDADE`, `COLUNA_INEXISTENTE` e trava de `DESCARTE_TOTAL`).
3. **Sidecar de schema/amostra no worker para `.bak`, `.mdf` e `.backup`**
   - Expor leitura de metadados/amostra pelo próprio `worker-java` (que já gerencia containers Docker e drivers JDBC) para eliminar o ponto cego atual de SQL Server e PostgreSQL na fase de investigação.
4. **Completar recursos parciais do motor**
   - Suporte multi-entidade na migração de planilhas (`produtos` + `clientes` + `receber` no mesmo payload).
   - Aplicar `regras_execucao` também em migrações de banco (não só validação de metadados).
   - Integrar `perfil_semantico.py` à estratégia `domain/heuristica/estrategias/conteudo.py` no fluxo principal de mapeamento.
   - Atualizar `MEMORIA.md` (desatualizado desde 26/08 frente aos 28 sistemas em `base_conhecimento/` e 33 sementes em `caderno/semente/`).
