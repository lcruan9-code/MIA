# MEMÓRIA DE SESSÃO — MIA (Migração Inteligente Adaptativa)

> Atualizado em: 2026-08-26. Este arquivo existe para abrir uma sessão nova do
> Claude Code em `C:\PROJETOS\mia` e continuar exatamente de onde parou, sem
> precisar re-explicar contexto. Leia isto primeiro, depois `README.md` e
> `docs/MIA_Plano_Geral_Revisado.md`.

## STATUS MAIS RECENTE (ler primeiro)

### Rodada de 2026-08-26 (fim da sessão) — 3 correções

1. **"worker parado" era mentira.** O erro no chat acusava o worker de estar
   fora do ar, mas ele respondia HTTP 200. A causa real era **timeout de
   upload**: `/api/processar` era multipart único com 90s, e banco de GB não
   sobe nisso. **Corrigido:** banco agora sobe em **chunks de 40MB** (mesmo
   fluxo do portal/Excel), timeout próprio `MIA_UPLOAD_TIMEOUT` (padrão 1800s),
   e `TimeoutException` virou erro `timeout_no_upload` que diz a verdade.

2. **Seleção de sistema e entidades (pedido do Ruan).** Banco não vai mais
   direto pro motor — fica staged, e a MIA **pergunta** antes: de qual sistema
   é o banco, e quais entidades migrar. Sem isso o worker migrava tudo,
   possivelmente com os Steps do sistema errado. Novas ferramentas:
   `listar_opcoes_de_migracao` e `iniciar_migracao_banco`
   (`agent/app/tools/banco.py`). A seleção vai no campo `tabelas` (array) do
   finalize. `RECEBER` liga `CLIENTE` e `PAGAR` liga `FORNECEDORES`
   automaticamente — a MIA avisa isso no resumo.

3. **GDOOR possivelmente desatualizado** — o Ruan levantou que o pacote
   `syspdv/gdoor/` de onde extraí o dicionário pode não refletir a versão que
   os clientes usam hoje. **Conferir antes de confiar no `gdoor.json` para
   migração real.** Reforça a suspeita: `MigracaoGdoor6`/`7` existem como
   stubs vazios, sugerindo versões previstas e nunca implementadas.

**132/132 testes passando.** Precisa reiniciar o agente para valer.


O fluxo guiado de Excel está **funcionando de ponta a ponta em produção real**
(testado ao vivo pelo Ruan: upload → mapeamento conversado → confirmação →
migração → download). Dois incidentes reais apareceram no uso e foram
corrigidos, com teste de regressão para cada um — **130/130 testes
passando**:

1. **Preços zerados** — causa real: a MIA usava chaves abreviadas
   (`preco`/`custo`) em vez das chaves exatas do dicionário
   (`preco_venda`/`preco_custo`) ao montar o mapeamento pro worker. O worker
   ignora chave desconhecida em silêncio → campo fica vazio → 0. **Não era**
   o formato `"R$ 30,00"` (o worker já trata isso — confirmado lendo
   `ExcelValores.parseNumero`). Corrigido: `iniciar_migracao_planilha` agora
   valida as chaves do mapeamento contra o dicionário ANTES de enviar, e
   recusa com a lista de nomes certos se estiver errado. Também adicionada
   `domain/sanitizacao/estrategias/valor_monetario.py` como defesa extra
   (normaliza `"R$ 1.234,56"` → `"1234.56"` do lado da MIA, sem depender só
   do parser do worker).
2. **Estoque negativo** — a MIA afirmou que "o motor zera estoque negativo"
   sem verificar antes de falar (violação da própria regra de "sempre usar
   ferramenta para verificar fato"). Conferido linha a linha no código real
   (`ExcelAjusteGeralStep.java`): a afirmação **estava certa** — confirmado,
   não corrigido.

Lições gravadas em `caderno/aprendido/licoes.jsonl` (via `caderno.anotar()`,
não escritas à mão) para as próximas migrações usarem esse aprendizado.

**Pendência:** essas correções (mais o fix do SSE/OmniRoute da rodada
anterior) só valem depois de reiniciar a janela "MIA - Agente" — confirmar
com o Ruan se já reiniciou antes de assumir que o comportamento em produção
já reflete o código atual.

**Fase 4 (bootstrap dos sistemas) — EM ANDAMENTO.** Infraestrutura pronta:

- `docs/BOOTSTRAP_SISTEMA.md` — protocolo repetível (6 passos) para levar
  qualquer sistema do `worker-java` para `base_conhecimento/<sistema>.json`,
  com a tabela de status e a lista real dos 24 restantes.
- Testes do golden dataset **generalizados e parametrizados por sistema**:
  `tests/test_golden_dataset_sistemas.py` e
  `tests/test_golden_dataset_sistemas_variacoes_grafia.py` (substituíram os
  dois arquivos antigos específicos do HOST, que viraram duplicata —
  removidos). Bootstrapar um sistema novo agora é só acrescentá-lo ao dict
  `SISTEMAS` e ele passa a ser medido automaticamente nos dois cenários.
  Confirmado: números do HOST idênticos após a generalização (98% e 100%).
- **GDOOR: ✅ bootstrapado** — `base_conhecimento/gdoor.json`, 9 entidades,
  **100% (73/73)** no cenário de recuperação e **100% (26/26)** no de
  fuzzy-match, **sem nenhuma exceção** (verifiquei explicitamente que zero
  campos erram; exceção não usada mascara regressão, então o conjunto ficou
  vazio de propósito). 26 inconsistências do código-fonte registradas.

  **Armadilha capturada:** primeiro mandei extrair de
  `br/com/lcsistemas/gdoor/` — que é **pacote legado órfão** (não compila,
  ninguém importa). O GDOOR vivo é `syspdv/gdoor/`. Protocolo atualizado com
  os comandos de verificação; lição no caderno.

  **Achados de negócio do GDOOR (registrados, não corrigidos):**
  1. **GDOOR viola a regra geral de tributação por regime** — não lê regime
     nenhum da config, usa a heurística "NORMAL vence" que o `_geral.json`
     manda nunca usar. **DECISÃO DO RUAN (2026-08-26): é BUG a corrigir no
     worker**, não exceção legítima. Correção proposta documentada em
     `docs/BUGS_WORKER_A_CORRIGIR.md` (item 1), com o padrão correto já
     usado por arpa/esystem/linkpro/prodo/excel. **NÃO corrigido ainda** —
     o `worker-java` é outro projeto e exige confirmação explícita antes de
     alterar. Ao aplicar, atenção: muda o resultado de migrações GDOOR que
     hoje caem no ramo Normal por acidente.
  2. `produto.id_cest` é **sempre NULL** (hardcoded) → o `GdoorCestStep`
     inteiro é trabalho morto no pipeline.
  3. Só **MigracaoGdoor5** existe; Gdoor6/7 são stubs que lançam exceção e
     nunca são instanciados. Não prometer suporte a GDOOR 6.x/7.x.
  4. `ehPJ` do cliente conta caracteres da string **com máscara** (>=14) em
     vez de dígitos → CPF formatado vira PJ.

**Contagem corrigida:** são **29 sistemas roteados** (lista autoritativa =
`syspdv/adaptador/FabricaMigracao.java`, não nomes de diretório — estes
incluem infra como `mssql`/`mysqldump`/`postgres`/`icon`). 3 feitos,
**26 restantes**. `clipp` e `clippro` são sistemas separados; `lcweb` é
saída, não origem.

**BOOTSTRAP PAUSADO** (decisão do Ruan, 2026-08-26). Retomar quando ele
pedir — o protocolo (`docs/BOOTSTRAP_SISTEMA.md`) e os testes parametrizados
já estão prontos, é só escolher o próximo sistema dos 26 e seguir os 6 passos.

**Novo arquivo: `docs/BUGS_WORKER_A_CORRIGIR.md`** — 5 defeitos reais do
`worker-java` achados durante o bootstrap, com correção proposta e severidade.
Nenhum aplicado. Existe para o achado não se perder entre sessões.

## O que é o projeto

MIA é o assistente de migração de dados da LC Sistemas: um agente de IA que
conversa com a equipe/suporte, entende os ~26 sistemas de origem já migrados
manualmente (Java, pasta `worker-java` do `migrador-web-local`) e deve
eventualmente conseguir **guiar** uma migração ponta a ponta e **generalizar**
para um sistema novo (o 27º) sem alguém escrever 12 classes `Step.java` na mão.

Está isolado do `migrador-web-local` — não altera nenhuma linha lá, só lê o
código Java como fonte de verdade para extrair conhecimento.

## Como rodar / onde as coisas estão

- `INICIAR_MIA.bat` / `PARAR_MIA.bat` — únicos pontos de entrada/saída
- Chat: http://localhost:3010 · Agente: http://127.0.0.1:8090/health
- Motor de migração real: `worker-java` do
  `C:\PROJETOS\Ruan\NETBENAS - COWORK\migrador-web-local` (porta 8080)
- Venv Python único: `agent/.venv` (usado tanto pelo serviço FastAPI quanto
  pelo motor de inferência — ver seção de arquitetura abaixo)
- Rodar testes: a partir de `C:\PROJETOS\mia`, `agent/.venv/Scripts/python.exe -m pytest tests/ -v`

## Arquitetura (decisão já tomada e implementada)

Segue a árvore do plano ao pé da letra (decisão explícita do Ruan, não "acho
melhor assim"): `domain/`, `application/`, `infrastructure/`,
`base_conhecimento/` ficam na **raiz** do `mia/`, como pacote Python irmão
(`mia-engine`, `pyproject.toml`), instalado em **modo editável** dentro do
mesmo venv que `agent/app` usa (`-e ..` em `agent/requirements.txt`).

`caderno/` (memória evolutiva, já existia antes desta sessão) continua sendo
a fonte de verdade da memória — **não** foi criada uma `memoria_agente/`
paralela como o desenho original do plano sugeria, porque `caderno/` já
cumpre esse papel em produção.

## Estado atual — o que JÁ FOI FEITO nesta sessão

### Fase 1 do roadmap (`docs/MIA_Plano_Geral_Revisado.md`, seção 19) — **COMPLETA**

| # | Entregável | Arquivo |
|---|---|---|
| 1 | De/Para do sistema HOST em JSON (golden dataset) | `base_conhecimento/host.json` — 12 entidades, extraído campo a campo dos 15 `Step.java` reais de `host_hotline/step/` |
| 2 | Contratos Python (`prepare/execute/rollback/cleanup`) | `domain/contratos/` — `migration_step.py`, `source_adapter.py`, `target_adapter.py`, `memoria_repository.py`, `vision_adapter.py` |
| 3 | Sanitização portada do `StepBase.java` real, com testes | `domain/sanitizacao/` — `telefone.py` (fiel 1:1 ao Java, confirmado por code review linha a linha), `nulos.py`, `encoding.py`, `higienizador.py` |
| 4 | Motor heurístico (nome+tipo+estrutural) rodado contra o golden dataset | `domain/heuristica/` — `motor_score.py`, `threshold.py`, `estrategias/{nome,tipo,estrutural,conteudo}.py` |
| 5 | 6 skills (`SKILL/*.MD`) convertidas em memória estruturada | `caderno/aprendido/licoes.jsonl` — 8 lições, gravadas via a função real `caderno.anotar()` |

**Resultado dos testes do motor heurístico** (dois cenários, para não inflar
artificialmente a confiança — achado de code review):
- `tests/test_golden_dataset_host.py`: coluna candidata == sinônimo cadastrado
  (recuperação do De/Para conhecido) → **98%** (86/88)
- `tests/test_golden_dataset_host_variacoes_grafia.py`: coluna candidata com
  grafia DIFERENTE (truncamento estilo Firebird legado, sem underscore) →
  **100%** (46/46)

**56 → 60 testes, todos passando** (`pytest tests/ -q`).

Dois reviews (`python-reviewer`) já rodaram nesse código. Achados corrigidos:
type hints `dict` genéricos → `dict[str, Any]`; `Entidade.campos` era `dict`
mutável dentro de `frozen=True` → virou `MappingProxyType`; pesos do motor
(0.6/0.25/0.15) ganharam comentário explicando a origem; `conteudo.py` (stub
neutro, aguardando `SourceAdapter` real) ganhou teste próprio; teste do
golden dataset original tinha viés metodológico (média era quase só match
exato de string) → **documentado explicitamente** + segundo teste criado
para medir fuzzy-matching de verdade contra grafias diferentes.

### O que a Fase 1 NÃO fez (limitação conhecida, não escondida)

A estratégia de conteúdo (`domain/heuristica/estrategias/conteudo.py`) ainda
é **sempre neutra** — depende de `SourceAdapter.sample_data()`, que só tem
contrato (`domain/contratos/source_adapter.py`), nenhuma implementação
concreta ainda. É exatamente isso que a frente do Excel (abaixo) começa a
resolver.

## ATUALIZAÇÃO — frente do Excel: fluxo guiado IMPLEMENTADO

Depois de escrito o texto abaixo ("Onde a conversa parou"), o fluxo completo
foi construído nesta mesma sessão. Resumo do que mudou:

**Contrato do worker confirmado no código real** (não pela memória de 43
dias): o fluxo Excel usa as MESMAS rotas genéricas de upload —
`POST /api/chunk/{jobId}/{index}` (octet-stream, um pedaço do JSON por
chamada) + `POST /api/finalize/{jobId}` (JSON com
`{sistema:"excel", uf, cidade, regime, filename:"planilha.json", cnpjDestino}`).
O `jobId` é gerado no CLIENTE (`uuid4()`), não pelo servidor. Formato do
payload: `{"produtos":[...], "clientes":[...], "receber":[...]}`, todo valor
como STRING. Lista de campos de `produto` confirmada em
`ExcelProdutoStep.java` — inclui `preco_venda2`, que não estava na memória
antiga.

**Arquivos criados:**
- `infrastructure/loader/excel_reader.py` (`LeitorExcel`) — primeira
  implementação REAL de `SourceAdapter` (até então só existia o Protocol).
  Lê abas/colunas/amostra via `openpyxl`, sem tocar banco.
- `base_conhecimento/excel.json` — dicionário heurístico com 3 entidades
  (`produto`, `cliente`, `receber`), campos e sinônimos do importador Excel
  real (não confundir com `host.json`, que é o schema FINAL `lc_sistemas`).
- `application/use_cases/mapear_planilha.py` — roda o motor da Fase 1
  contra colunas de planilha real (primeiro uso fora de teste).
- `application/use_cases/montar_payload_excel.py` — aplica o mapeamento
  confirmado sobre as linhas e monta o JSON no formato exato do worker.
- `agent/app/uploads.py` — staging local (em memória de processo + disco)
  para `.xlsx`/`.xls` — esses arquivos NÃO vão mais direto pro worker.
- `agent/app/tools/planilha.py` — as 3 ferramentas novas do chat:
  `ler_planilha_enviada`, `propor_mapeamento_planilha`,
  `iniciar_migracao_planilha`.

**Arquivos alterados:**
- `agent/app/main.py` (`/upload`): agora, se o arquivo é `.xlsx`/`.xls`, faz
  **staging local** e devolve `status:"aguardando_mapeamento"` — NÃO chama
  mais `worker.processar_migracao` (que tentava abrir a planilha como banco
  Firebird e falhava com `ISC error 335544323`, o bug real da tela). Arquivo
  de banco (`.fdb`/`.fbk`) continua indo direto pro worker, sem mudança.
- `agent/app/tools/worker.py`: `enviar_planilha_excel()` (chunk+finalize) e
  `baixar_sql_resultado()` (download binário correto — a função antiga
  `download_resultado()` tinha um bug real, chama `.json()` numa resposta
  binária; não foi corrigida, só documentada, pra não mexer em comportamento
  usado em outro lugar sem confirmar).
- `agent/app/tools/registry.py`: 3 ferramentas novas registradas.
- `agent/app/loop.py`: prompt de identidade explica a diferença entre
  job_id de UPLOAD (staging) e job_id de MIGRAÇÃO (worker) — ambiguidade
  real que existia no design anterior.
- `.gitignore`: `agent/uploads/` adicionado (pode conter dado de cliente).

**Limitação conhecida, documentada no código:** `iniciar_migracao_planilha`
migra uma entidade por vez (produto OU cliente OU receber). O worker aceita
as três juntas numa mesma geração (importante pra `receber` casar com
`cliente` recém-criado), mas isso ainda não foi implementado — pro caso de
teste prático (planilha só de produtos) não faz diferença.

**Testes:** 97/97 passando (`pytest tests/ -q`), incluindo um teste de
integração (`tests/agent/test_upload_endpoint.py`) que trava especificamente
o bug original — se alguém reintroduzir o forward cego de `.xlsx` pro
worker, esse teste quebra.

**Segundo code review desta frente — 2 achados HIGH, ambos corrigidos:**

1. **Path traversal via `job_id`** — `uploads.localizar_planilha(job_id)`
   montava o caminho direto de um argumento que o LLM controla (ferramenta
   de chat), sem validar formato. Um `job_id` tipo `"../../Users/.../algo"`
   escaparia de `agent/uploads/` e leria qualquer `.xlsx` acessível no disco.
   **Fix:** `uploads.py` agora exige formato UUID estrito (`JobIdInvalido` se
   não for) em `salvar_planilha` e `localizar_planilha`.
2. **Sanitização declarada no dicionário nunca era aplicada** —
   `excel.json` dizia `"sanitizacao": "telefone"`/`"remover_pontuacao"` mas
   `montar_registros` só fazia `str(valor)`, sem chamar
   `domain/sanitizacao/higienizador.py`. Pior: a estratégia
   `"remover_pontuacao"` nem existia registrada (só `telefone` e
   `encoding_legado`). **Fix:** criada
   `domain/sanitizacao/estrategias/pontuacao.py` (port fiel do
   `REPLACE(',','')/REPLACE('.','')` do worker-java), registrada no
   higienizador; `montar_registros` agora recebe a `Entidade` e aplica a
   sanitização de cada campo antes de mandar pro worker.

Também corrigida uma dívida técnica apontada (não crítica, mas real):
`LeitorExcel` ganhou `todas_as_linhas()` dedicado — `iniciar_migracao_planilha`
não usa mais `sample_data(..., limite=10_000_000)` como gambiarra para "ler
tudo".

**109/109 testes passando** depois das correções.

**Testado AO VIVO com o `PROD-ITENS.xlsx` real** (o Ruan subiu a MIA e eu
testei pelo navegador): funcionou. O stream de eventos real do `/chat`
mostrou a MIA reconhecendo o arquivo anexado e chamando
`ler_planilha_enviada` sozinha, com sucesso (`ferramenta_ok`) — leu as
colunas reais da planilha (`COD, Produto, Códigos de Barras, Categoria,
CUSTO, Valor, Estoque`). O fluxo parou aí só porque o modelo free
(`minimax/minimax-m3:free`) bateu rate limit (429) do OpenRouter no meio da
segunda chamada — **não é bug do código**, é limite da API gratuita.

**Pedido do Ruan para o futuro (NÃO implementado ainda, só anotado):**
usar o OmniRoute (já instalado, ver `reference_omniroute.md` na memória
global) para trocar automaticamente de modelo `:free` quando um bater rate
limit, pulando pro próximo disponível — como o contexto/memória vivem no
`caderno/` (não no modelo), não precisa persistir nada específico do
modelo, só a troca de qual free model está ativo. Ideia: `MIA_LLM_MODEL`
deixa de ser fixo no `.env` e vira uma lista com fallback automático em
`llm.py` quando `completar()` recebe 429. **Instrução explícita do Ruan:
não alterar nada disso agora — ele ainda está testando a MIA manualmente.**

## ATUALIZAÇÃO — dois bugs reais achados no teste ao vivo do Ruan, corrigidos

O Ruan testou a migração do `PROD-ITENS.xlsx` de ponta a ponta pelo chat e
relatou dois problemas: (1) precisou perguntar "já terminou?" várias vezes
mesmo vendo que tinha acabado há tempo, e (2) no final a MIA não conseguiu
entregar o arquivo.

**Evidência real encontrada nos logs do worker** (não no chat — a página
recarregou sem querer e perdi a transcrição visual, mas os logs do worker
contam a história completa):
`worker-java/logs-migracoes/20260826_093627_excel_b1a4d9d7_CONCLUIDO.log`
— job `b1a4d9d7-613e-406a-b6ad-42fa577470e4`, 286 produtos, **10/10 steps OK**,
`.sql` de 260KB gerado com sucesso às 09:36:31. A migração funcionou
perfeitamente — o problema era 100% de entrega/comunicação, não do motor.

**Causa raiz 1 — sem espera real entre polls de status.** `loop.py` rodava
até `MAX_RODADAS_FERRAMENTA` (6) chamadas de ferramenta por turno, mas
sem NENHUM delay entre elas. Quando a MIA tentava checar
`consultar_status_migracao` repetidamente esperando a migração terminar,
ela disparava as 6 checagens em frações de segundo, estourava o limite e
desistia — antes da migração (que levava dezenas de segundos/minutos) ter
qualquer chance real de terminar. O usuário tinha que perguntar de novo
manualmente toda vez.
**Fix:** `loop.py` agora dá um `asyncio.sleep(config.INTERVALO_POLLING_SEGUNDOS)`
(padrão 5s, configurável via `MIA_POLLING_INTERVAL_SEG`) sempre que
`consultar_status_migracao`/`consultar_resultado_migracao` devolve um status
NÃO terminal, antes de tentar de novo. Testado em
`tests/agent/test_loop_polling.py` (confirma que dorme entre polls não
terminais, não dorme quando já terminou, e não dorme para ferramentas que
não são de status).

**Causa raiz 2 — entrega do arquivo sempre falhava.** `worker.download_resultado()`
(usado pela ferramenta `consultar_resultado_migracao`) chamava `.json()` numa
resposta que o worker devolve como BINÁRIO (`Content-Disposition: attachment`)
— sempre retornava `resposta_nao_json`, mesmo com o `.sql` pronto no disco.
**Fix:**
- `worker.py` ganhou `obter_bytes_resultado()` — busca o binário sem tentar
  interpretar como JSON, sem gravar em disco (usado pelo proxy HTTP).
- `main.py` ganhou a rota `GET /download/{job_id}` — proxy direto pro
  binário do worker, com `Content-Disposition` correto pro navegador salvar.
- `registry.py`: `consultar_resultado_migracao` agora confere o status e
  devolve um **link** (`{AGENTE_URL_PUBLICA}/download/{job_id}`) quando
  concluído — nunca tenta embutir o conteúdo do arquivo na resposta da
  ferramenta (250KB+ no contexto do LLM seria um desperdício e provavelmente
  quebraria o free tier).
- Nova config `MIA_AGENTE_URL_PUBLICA` (padrão `http://localhost:8090`).

**121/121 testes passando.**

**IMPORTANTE — o processo do agente rodando (porta 8090) está com o
código ANTIGO.** `INICIAR_MIA.bat` sobe o `uvicorn` sem `--reload`, então
essas correções só valem depois de reiniciar a janela "MIA - Agente" (Ctrl+C
nela e rodar `INICIAR_MIA.bat` de novo, ou só re-executar o comando
`uvicorn` naquela janela — não precisa reiniciar worker nem chat). Confirmei
que o job antigo (`b1a4d9d7-...`) ainda está vivo no worker e o `.sql` ainda
existe em disco — dá pra testar o `/download` novo assim que reiniciar.

**Limitação que continua existindo, não resolvida (fora de escopo por
enquanto):** mesmo com o throttling, isso é só uma mitigação — não existe
push/notificação real. Se a migração demorar mais que
`MAX_RODADAS_FERRAMENTA × INTERVALO_POLLING_SEGUNDOS` (hoje ~30s), a MIA
ainda desiste e o usuário precisa perguntar de novo (só que agora, pelo
menos, ela dá uma chance de verdade antes de desistir). Uma solução completa
exigiria push assíncrono (websocket/SSE proativo), fora do escopo desta
correção.

## ATUALIZAÇÃO — MIA trocada para o OmniRoute (roteamento automático entre provedores)

Depois de bater rate limit (429) do free tier do OpenRouter de novo, o Ruan
pediu pra usar o OmniRoute (já instalado e rodando localmente, porta 20128,
com vários provedores conectados via OAuth: Cline, Devin CLI, Kimi Code,
Grok Build, etc — dashboard em `http://localhost:20128`).

**Descoberta chave via `/v1/models` do OmniRoute:** existem aliases
`auto/*` — `auto/best-free`, `auto/best-coding`, `auto/smart`, etc — que
fazem roteamento inteligente + fallback automático entre TODOS os
provedores conectados, sem precisar configurar "combo" manualmente. Todos
com `tool_calling: true`. Escolhido `auto/best-free` para a MIA.

**Bug crítico encontrado e corrigido ANTES de trocar o `.env` de verdade:**
o OmniRoute devolve a resposta como **SSE** (`content-type: text/event-stream`)
**mesmo sem `stream:true` no pedido** — testado ao vivo, confirmado 2x com
provedores diferentes (StepFun, depois GLM — prova que o roteamento
automático está de fato alternando). O `llm.py` da MIA fazia `r.json()`
direto, que quebraria com "Resposta do provedor nao e' JSON valido" em toda
chamada. Corrigido:
- `llm.completar()` agora detecta `content-type` e, se for SSE, chama
  `_montar_mensagem_de_sse()` — reconstrói `content` e `tool_calls`
  (inclusive fatiados por índice, como o streaming real do OpenAI faz)
  a partir dos eventos `data: {...}`.
- `listar_modelos_free_com_ferramentas()` (usada por `/modelos`) agora
  entende os dois formatos de catálogo: `supported_parameters` (OpenRouter)
  e `capabilities.tool_calling` (OmniRoute) + inclui `auto/*` mesmo sem
  sufixo `:free`.
- Testado com **6 novos testes** (`tests/agent/test_llm.py`) cobrindo JSON
  puro, SSE com texto, SSE com tool_call fatiado, linha SSE corrompida, e
  os dois formatos de catálogo — **127/127 passando**.
- **Confirmado ao vivo** (fora do pytest): chamei `llm.completar()` de
  verdade contra `auto/best-free` pedindo pra usar uma ferramenta — o
  modelo respondeu certo e devolveu `tool_calls` corretamente reconstruído
  do SSE.

**`agent/.env` atualizado:**
```
MIA_LLM_BASE_URL=http://127.0.0.1:20128/v1
MIA_LLM_API_KEY=<chave "Mia" criada no dashboard do OmniRoute>
MIA_LLM_MODEL=auto/best-free
```
(comentário no arquivo já documenta como voltar pro OpenRouter se precisar).

**IMPORTANTE — precisa reiniciar o agente de novo** (o `.env` só é lido na
subida do processo, e o fix do `llm.py` só existe no código, não no
processo já rodando). Mesma instrução de antes: Ctrl+C na janela "MIA -
Agente" e rodar `uvicorn app.main:app --host 0.0.0.0 --port 8090` de novo
a partir de `agent/`.

**Não testado ainda:** o fluxo completo do chat (upload de planilha →
mapeamento → migração → download) rodando com o OmniRoute como cérebro,
ponta a ponta. Só o `completar()` isolado foi validado ao vivo. Próximo
teste real: repetir o fluxo do Excel com o agente reiniciado.

**Próximo passo imediato:** Ruan reinicia o agente pra pegar TUDO (fix do
polling + fix da entrega de arquivo + troca pro OmniRoute + fix do SSE) e
testa de novo. Depois: seguir pro que ele decidir (bootstrap dos 25
sistemas restantes, ou continuar ajustando o fluxo guiado).

## ATUALIZAÇÃO — teste ao vivo do Excel: bug de chaves de mapeamento, corrigido

O Ruan testou a migração Excel ponta a ponta pelo chat com o `PROD-ITENS.xlsx`
real (job `d8d7a752-b89a-4fc3-9f39-7bebce919625`). A MIA conduziu o fluxo
correto: leu as colunas, propôs mapeamento, pediu confirmação dos campos
ambíguos, disparou a migração (286 produtos, job `7b8c2899-...`). O `.sql`
foi gerado com sucesso pelo worker — **mas os preços de custo e venda vieram
todos zerados.**

**Hipótese inicial (errada):** "o formato 'R$ 30,00' cegou o motor". Com
base nisso, foi criada uma estratégia `valor_monetario` em
`domain/sanitizacao/estrategias/` e aplicada aos campos monetários do
`excel.json`.

**Causa raiz real (confirmada lendo o código do worker + payload enviado):**
a MIA usou chaves de mapeamento **abreviadas** (`preco`, `custo`) em vez
das chaves **exatas** do dicionário (`preco_venda`, `preco_custo`). O
`ExcelProdutoStep.java` do worker só lê pelo nome exato da chave — se não
bate, o campo fica vazio e vira zero, **sem nenhum erro visível**. O formato
"R$ 30,00" nunca chegou a ser interpretado porque o valor nunca foi lido.

**Importante:** o `ExcelValores.parseNumero` do worker **já trata**
"R$ 1.234,56" corretamente (remove símbolos, decide separador decimal pelo
último `,`/`.`). Não precisa sanitizar valores monetários no Python — o
worker faz isso. A estratégia `valor_monetario` foi **removida** (era código
desnecessário duplicando lógica que o worker já tem).

**O que ficou como correção real:**
- `agent/app/tools/planilha.py`: `iniciar_migracao_planilha` agora valida as
  chaves do `mapeamento` contra `entidade.campos` **antes** de montar os
  registros. Se tiver chave que não existe no dicionário, falha alto com
  `chaves_de_mapeamento_invalidas` e lista as chaves válidas — nunca mais
  manda dado incompleto pro worker em silêncio.
- `agent/app/loop.py` (`IDENTIDADE`): aviso explícito para o LLM nunca
  abreviar nomes de campo (ex: "preco_venda" e não "preco"), com menção ao
  incidente real de 2026-08-26. A ferramenta recusa chave inválida e diz
  quais são as certas — se isso acontecer, a MIA corrige e tenta de novo.
- `caderno/aprendido/licoes.jsonl`: lição do bug corrigida com a causa raiz
  real (chaves erradas, não parser de R$).
- `base_conhecimento/excel.json`: campos monetários (`preco_custo`,
  `preco_venda`, `preco_venda2`, `receber.valor`) agora têm `"observacao"`
  explicando que o worker já trata R$/vírgula/ponto — mandar o valor como
  veio na planilha, sem sanitizar no Python.

**O que a MIA acertou nessa migração (confirmado ao vivo):**
- Reconheceu o arquivo anexado e chamou `ler_planilha_enviada` sozinha.
- Propôs mapeamento com score e perguntou sobre campos ambíguos (COD vs
  Produto para código, CUSTO vs Valor).
- Identificou estoque negativo e disse que zeraria (confirmado:
  `AjusteGeralStep.java` do worker zera estoque < 0 de verdade).
- Identificou campos ausentes (NCM, CEST, CST, unidade, fabricante) e
  perguntou se era pra usar o padrão do LC — regra do caderno já aprendida.

**128/128 testes passando** (8 testes do `test_valor_monetario.py` foram
removidos junto com a estratégia — era código desnecessário).

**Próximo passo:** Ruan reinicia o agente (o processo rodando ainda tem
código antigo — `INICIAR_MIA.bat` sobe sem `--reload`) e re-testa a migração
do mesmo `PROD-ITENS.xlsx` pra confirmar que agora os preços vêm corretos.

## ATUALIZAÇÃO — id_cidade/id_estado zerados em clientes, corrigido

Depois da migração de produtos funcionar, o Ruan testou migração de
**clientes** (mesmo PROD-ITENS.xlsx, aba de clientes) com UF=PA e
cidade=Belém. Os campos `id_cidade`, `id_cidade2`, `id_estado` e
`id_estado2` saíram todos como **0** no .sql final.

**Causa raiz (confirmada no código real do ExcelClienteStep.java):** o
worker faz lookup de cidade/estado por nome+UF usando `ReferenceData`
(cache do banco destino) — mas **só quando o campo está presente no
registro**. Quando a planilha não tem colunas de cidade/estado (caso
mais comum), os registros vão sem esses campos, o worker cai no fallback
(`cidadeDef`/`estadoDef` do config), que pode ser 0 se os defaults não
estiverem configurados corretamente.

**Fix (sem mexer no worker):** `iniciar_migracao_planilha` agora injeta
`cidade` e `estado` em **cada registro de cliente** que não tiver esses
campos — usando os parâmetros que o usuário já informa (uf e cidade).
Assim o worker resolve pelo nome normalizado (`norm()`) via
`ReferenceData`: "PA" → id_estado correto, "Belém" → id_cidade correto.

- **Arquivo alterado:** `agent/app/tools/planilha.py` — bloco de 10 linhas
  depois de `montar_registros`, só para `entidade == "cliente"`. Não
  sobrescreve cidade/estado se já estiverem preenchidos na planilha.
- **2 testes novos** em `tests/agent/tools/test_planilha.py`:
  - `test_iniciar_migracao_planilha_cliente_injeta_cidade_estado_quando_ausentes`
    (planilha sem cidade/estado → injeta)
  - `test_iniciar_migracao_planilha_cliente_nao_sobrescreve_cidade_estado_existente`
    (planilha com cidade/estado preenchidos → preserva; vazios → injeta)
- **Lição nova no caderno** (`caderno/aprendido/licoes.jsonl`, linhas 12-13):
  duas entradas registrando que id_cidade nunca pode ser 0 e que o motor
  precisa resolver nome→ID antes do INSERT.

**130/130 testes passando.**

## ATUALIZAÇÃO — Motor de execução adaptativa (REGRAS_EXECUCAO), implementado

O guia `MIA — Diretrizes de Aprendizado Adaptativo e Execução Orientada por
Conversa.md` estabeleceu que a MIA deve evoluir de regras fixas para regras
construídas a partir da intenção do usuário. A primeira fatia dessa arquitetura
foi implementada e integrada no fluxo de planilha.

**Conceito central:** em vez de hard-codear transformações ("sempre zerar
estoque negativo", "sempre markup de 30%"), a MIA recebe a intenção do usuário,
monta um dict de `REGRAS_EXECUCAO` e aplica sobre os registros antes de enviar
pro worker. Ordem de prioridade respeitada: **decisão do usuário > regras
aprendidas > heurística > defaults do worker**.

**Estrutura das regras:**
```json
{
  "entidades": ["produto"],
  "transformacoes": [
    {"campo": "preco_venda", "expressao": "preco_custo * 1.30"},
    {"campo": "estoque", "expressao": "max(0, estoque)"}
  ],
  "defaults": [
    {"campo": "preco_custo", "valor": "10.00"}
  ],
  "validacoes": [
    {"campo": "nome", "condicao": "nome != ''", "mensagem": "Nome obrigatorio"}
  ]
}
```

**Arquivos criados/alterados:**
- `domain/mapeamento/regras_execucao.py` — motor central. Avalia expressões de
  forma segura via AST restrita (aritmética, comparações, `max`/`min`/`abs`/
  `round`, referências a campos do registro). Falha alto com `ExpressaoInvalida`
  ou `ValidacaoFalhou`.
- `application/use_cases/aplicar_regras_execucao.py` — caso de uso que converte
  o dict vindo do chat em `RegrasExecucao` e aplica.
- `agent/app/tools/planilha.py` — `iniciar_migracao_planilha` aceita o parâmetro
  opcional `regras_execucao`, valida coerência de entidade, aplica defaults,
  transformações e validações nos registros. Erros retornam como
  `expressao_invalida`/`validacao_falhou`/`entidade_incoerente_com_regras` sem
  chamar o worker.
- `agent/app/tools/registry.py` — schema da ferramenta atualizado para expor
  `regras_execucao` ao modelo.
- `agent/app/loop.py` (`IDENTIDADE`) — instruções para o LLM interpretar a
  intenção do usuário e montar regras dinâmicas inline; exemplos concretos de
  markup, default e validação; reforço para perguntar quando não tiver certeza.

**Testes novos:**
- `tests/domain/mapeamento/test_regras_execucao.py` — 14 testes unitários do
  motor (transformação, defaults, validações, segurança AST, funções permitidas,
  ordem defaults→transformações).
- `tests/application/use_cases/test_aplicar_regras_execucao.py` — 4 testes do
  caso de uso.
- `tests/agent/tools/test_planilha.py` — 4 testes de integração:
  - markup de 30% sobre preço de custo;
  - default de custo quando coluna está ausente;
  - validação falha antes de chamar worker;
  - entidade incoerente com `entidades` das regras.

**168/168 testes passando.**

**Próximo passo:** validar a nova tool ao vivo no chat (reiniciar o agente,
pois `INICIAR_MIA.bat` sobe sem `--reload`). A MIA deve conseguir receber
pedidos do tipo "aplica 30% no preço de venda" ou "se não tiver custo, use 10"
e traduzir sozinha em `regras_execucao` dentro de `iniciar_migracao_planilha`.

## Onde a conversa parou — a frente ATUAL (Excel)

O Ruan testou a MIA no chat real e subiu um `.xlsx` (`PROD-ITENS.xlsx`). A
MIA **diagnosticou corretamente** que o worker tentou abrir o Excel como se
fosse banco Firebird e falhou (`ISC error 335544323`) — mas ela **não tem
ferramenta para agir**: hoje só tem 5 tools de leitura (fila, status,
sistemas conhecidos, ler caderno, anotar caderno). Não existe ainda
`analisar_schema`/`mapear_campos`/`gerar_migracao` como *tool* que o LLM
pode chamar durante a conversa — o motor da Fase 1 (`domain/`/`application/`)
está testado via `pytest`, mas **não está conectado ao loop de chat**.

**Decisão do Ruan (nesta conversa):** trabalhar as Fases 2/3/4 do plano em
paralelo, mas começar pelo caso mais prático de testar: **o fluxo guiado do
Excel**, porque:

1. Corrige o bug real que apareceu na tela.
2. Não depende de driver de banco (Firebird/MySQL) — só leitura de planilha.
3. **Já existe em produção** um importador de Excel completo no
   `migrador-web-local` (não é greenfield) — ver
   `reference_excel_importer.md` (memória global, ~43 dias, pode estar
   levemente desatualizada, mas é o ponto de partida): o **portal** hoje lê
   o `.xlsx` no navegador (SheetJS), monta um JSON
   `{produtos:[...], clientes:[...], receber:[...]}` com chaves fixas
   (`nome`, `referencia`, `codigo_barras`, `ncm`, `cest`, `cst`,
   `preco_custo`, `preco_venda`, `estoque`, `unidade`, `categoria`,
   `fabricante`, `pis`, `pis_aliquota`, `cofins`, `cofins_aliquota`,
   `codigo`, `balanca`, entre outros — conferir lista completa e nomes
   exatos no código real) e envia para o worker com `sistema:"excel"`. O
   worker tem um tipo de origem `excel` que **não conecta banco nenhum**:
   só lê esse JSON (`LeitorPlanilha.ler()`) e roda os steps
   (`ExcelNcmStep`, `ExcelProdutoStep`, etc — pacote isolado
   `syspdv/excel/`).

**O objetivo desta frente:** a MIA passa a fazer, por conversa, o que hoje o
usuário faz clicando na tela `/excel` do portal — ler os cabeçalhos da
planilha, propor o mapeamento coluna→campo usando o **motor heurístico já
pronto da Fase 1** (é literalmente o primeiro uso real do
`application/use_cases/mapear_campos.py` contra dado de verdade, não só
teste), confirmar com o usuário os campos ambíguos (fila de revisão humana,
seção 9 do plano — `domain/heuristica/threshold.py` já implementa as faixas),
montar o JSON no formato exato que o worker espera, e disparar a migração
via `sistema:"excel"`.

### Investigação em andamento (pode já ter terminado — checar notificação)

Foi disparado um agente em background para confirmar, **lendo o código real
atual** (não confiar só na memória de 43 dias), o contrato exato:
1. Rotas HTTP do worker (`AppWorker.java` ou equivalente) para upload/chunk/
   finalize/status/download.
2. Como o `sistema:"excel"` é recebido — via upload de um `.json` fingindo
   ser o "banco de origem", ou rota dedicada.
3. Formato EXATO do JSON esperado (chaves por linha de produto/cliente/
   receber, tipos, obrigatoriedade) — conferindo contra `ExcelProdutoStep.java`
   e `ExcelValores.java` reais, não só a memória.
4. Como o portal (`portal/src/app/excel/page.tsx`) monta essa chamada hoje,
   pra replicar exatamente em Python.
5. Como consultar status e baixar o `.sql` final.

**Quando essa investigação voltar**, os próximos passos são:

1. `base_conhecimento/excel_produto.json` (e `excel_cliente.json`,
   `excel_receber.json` se der tempo) — dicionário heurístico com as chaves
   REAIS confirmadas pelo agente (não as da memória de 43 dias, que pode
   estar desatualizada).
2. `infrastructure/loader/excel_reader.py` — implementa `SourceAdapter` para
   `.xlsx`/`.xls` via `openpyxl` (já adicionado a `agent/requirements.txt` e
   instalado no venv): `get_tables()` → nomes das abas, `get_columns()` →
   cabeçalho, `sample_data()` → poucas linhas de amostra (nunca a planilha
   inteira — regra de ouro do projeto).
3. `application/use_cases/mapear_planilha.py` — usa
   `domain.heuristica.motor_score` contra os cabeçalhos reais da planilha
   vs. o dicionário `excel_produto.json`.
4. Cliente HTTP Python que replica a chamada do portal ao worker
   (`agent/app/tools/worker.py` ganha função nova, ou um `excel_client.py`
   dedicado) — monta o JSON no formato confirmado e chama o endpoint real
   com `sistema:"excel"`.
5. Novas *tools* no loop de chat (`agent/app/tools/registry.py` +
   `agent/app/loop.py`): `ler_planilha(job_id)`, `mapear_colunas_planilha(job_id,
   entidade)`, `confirmar_mapeamento_e_migrar(job_id, mapeamento, entidade,
   uf, regime, ...)`. A MIA passa a poder, na conversa, detectar que o
   arquivo é Excel, ler as colunas, propor o mapeamento com score, perguntar
   sobre os campos abaixo do threshold de auto-aceite, e só migrar quando o
   usuário confirmar explicitamente (regra já no `IDENTIDADE` do
   `loop.py`: "só executa ou cancela migração quando o usuário PEDIR
   EXPLICITAMENTE").
6. Testar end-to-end com o `PROD-ITENS.xlsx` real que gerou o bug original.

## Depois do Excel — o resto do objetivo final do Ruan

Objetivo declarado: *"ela deve aprender o sentido desses 26 [sistemas],
conseguir guiar a migração desses 26 e caso tenha um novo sistema ela com
base no que já sabe guiar a migração para criar sozinha o 27º e descobrir
como migrar todos os pontos que podem ser destacados pelo cliente."*

Isso mapeia para o roadmap do plano geral assim:

- **Fase 2** (parcialmente pronta): threshold + fila de revisão humana
  (`domain/heuristica/threshold.py` já existe) — falta a fila de verdade
  no chat (ver item 5 acima); memória evolutiva estruturada (já existe via
  `caderno/`); resolução topológica automática (ainda não começou —
  `domain/ordenacao/topologico.py` está vazio, só o `__init__.py`).
- **Fase 4 (Autonomia)**, que é o núcleo do pedido do Ruan: bootstrap do
  dicionário heurístico dos outros **25 sistemas** restantes (só HOST tem
  `base_conhecimento/host.json` hoje), do mesmo jeito que foi feito com o
  HOST nesta sessão (ler os `Step.java` reais, extrair De/Para, gerar JSON,
  medir acerto do motor contra golden dataset). **Decisão explícita do Ruan:
  um sistema de cada vez, com revisão entre cada um — não usar orquestração
  multi-agente em lote para isso** (perguntei explicitamente e ele preferiu
  ritmo controlável a velocidade).
- Depois dos 25 sistemas bootstrapados, a generalização pro sistema #27
  (nunca visto) vira: rodar o motor heurístico genérico (sem golden dataset
  disponível) contra o schema do sistema novo, aplicar threshold + fila de
  revisão humana pros campos ambíguos, e gravar em `caderno/aprendido/` o
  que for confirmado pelo humano — fechando o ciclo de aprendizado contínuo
  que o plano descreve na seção 11.

## Arquivos-chave para retomar

- `docs/MIA_Plano_Geral_Revisado.md` — plano completo (arquitetura, fases,
  seção 19 = próximos passos concretos originais, já cumpridos)
- `docs/MIA_Plano_Acao_Chat.md` — plano tático da fase de testes (túnel,
  Vercel — ainda não tocado nesta sessão)
- `base_conhecimento/host.json` — golden dataset de referência de como um
  dicionário heurístico completo deve ficar, para replicar nos outros 25
  sistemas
- `caderno/aprendido/licoes.jsonl` — lições já estruturadas
- `tests/` — suíte completa, sempre rodar antes de considerar algo pronto
