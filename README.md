# MIA — Migração Inteligente Adaptativa

Assistente de migração de dados da LC Sistemas. Projeto **isolado**: não altera
nenhuma linha do `migrador-web-local`.

## Como rodar

```
INICIAR_MIA.bat
```

É o único ponto de entrada. Ele confere a chave do modelo, cria o ambiente
Python, instala o que faltar, avisa se o motor de migração está parado e sobe os
dois serviços. Para derrubar tudo: `PARAR_MIA.bat`.

| Serviço | Endereço |
|---|---|
| Chat | http://localhost:3010 |
| Agente | http://127.0.0.1:8090/health |

## Configuração

A chave do modelo fica em `agent/.env` (criado automaticamente a partir de
`agent/.env.example` no primeiro `INICIAR_MIA.bat`). Esse arquivo está no
`.gitignore` e nunca deve ser versionado.

```
MIA_LLM_API_KEY=<sua chave do OpenRouter>
MIA_LLM_MODEL=minimax/minimax-m3:free
```

**Padrão atual (recomendado): OmniRoute local**, que roteia sozinho entre
todos os provedores conectados no dashboard (`localhost:20128`) e troca
automaticamente quando um bate rate limit — usa o alias `auto/best-free`
(roteamento inteligente + fallback, com suporte a tool use):

```
MIA_LLM_BASE_URL=http://127.0.0.1:20128/v1
MIA_LLM_API_KEY=<chave criada em Gerenciador API no dashboard do OmniRoute>
MIA_LLM_MODEL=auto/best-free
```

**Pegadinha (já corrigida no código, documentada aqui pra não se repetir):**
o OmniRoute devolve a resposta sempre como SSE (`text/event-stream`), mesmo
sem `stream:true` no pedido — `agent/app/llm.py` detecta isso pelo
`content-type` e reconstrói a mensagem (texto e `tool_calls`, inclusive
fatiados por índice) a partir dos eventos. Sem esse tratamento, toda
chamada quebraria com "Resposta do provedor nao e' JSON valido".

Nem todo modelo gratuito suporta ferramentas. Para ver quais servem:

```
curl http://127.0.0.1:8090/modelos
```

## Arquitetura

```
[Chat :3010]  Next.js
     │  POST /chat  (SSE de eventos)
     ▼
[Agente :8090]  FastAPI ──► provedor de modelo (OpenAI-compatível)
     │
     │  HTTP somente-leitura
     ▼
[worker-java :8080]  ← projeto existente, NÃO modificado
```

Três fronteiras sustentam o desenho:

1. **O agente nunca toca banco de origem.** Só fala com o worker por HTTP.
2. **O worker não sabe que existe LLM.** Usamos apenas endpoints que ele já
   expõe em produção.
3. **A MIA trabalha com metadado, nunca com dado de cliente.** Toda ferramenta
   devolve schema, contagem ou agregado — nunca linhas.

O `INICIAR_MIA.bat` funciona com o worker parado: a MIA sobe, avisa na tela que o
motor está fora e continua respondendo o que não depende dele.

## Caderno de anotações

A memória evolutiva, dividida por procedência — para sempre dar para responder
"isso a MIA aprendeu ou alguém ensinou?":

```
caderno/
  semente/     conhecimento extraído do que já existe (Steps, pasta SKILL/,
               memórias por sistema). A MIA só lê.
    _geral.json    regras que valem para qualquer migração
    host.json      um arquivo por sistema documentado
  aprendido/   o que a MIA descobriu nas conversas. Só a MIA escreve.
    licoes.jsonl   append-only: nada é sobrescrito nem apagado
```

## Estado atual

Nível 2 (execução assistida), fatia do Excel implementada. A MIA já consegue,
via chat, guiar o upload de `.xlsx`, propor mapeamento coluna→campo, aplicar
**regras de execução adaptativas** construídas a partir da intenção do usuário
e disparar a migração no worker. Ferramentas ativas incluem fila, status,
sistemas conhecidos, caderno, leitura/mapeamento/migração de planilha.

Ainda não implementado: leitura de schema do banco de origem, migração narrada
ponta a ponta de banco Firebird/MySQL, mapeamento assistido de sistema
completamente novo.

### Regras de execução adaptativa

Nova camada (`domain/mapeamento/regras_execucao.py`) que permite à MIA receber
intenções do tipo "aplica 30% no preço de venda" ou "se não tiver custo, use 10"
e traduzi-las em regras seguras (AST restrita) aplicadas nos registros antes de
enviar ao worker. A ferramenta `iniciar_migracao_planilha` aceita o parâmetro
opcional `regras_execucao` com `entidades`, `transformacoes`, `defaults` e
`validacoes`. Ver `MEMORIA.md` para detalhes.

### Motor de inferência (Fase 1 do `docs/MIA_Plano_Geral_Revisado.md`)

Pacote irmão `domain/`/`application`/`infrastructure`/`base_conhecimento` na raiz
do `mia/` (instalado em modo editável no venv do `agent/`, via `-e ..` em
`agent/requirements.txt`). Rodar `pytest` a partir da raiz do `mia/`.

- [x] Contratos (`domain/contratos/`): `MigrationStep` (espelha 1:1 a interface
      Java real), `SourceAdapter`, `TargetAdapter`, `MemoriaRepository`, `VisionAdapter`
- [x] Sanitização portada de `StepBase.java` (telefone, nulos por tipo, encoding
      legado CP1252) com testes de regressão contra os casos reais documentados
- [x] `base_conhecimento/host.json` — golden dataset da Fase 1: De/Para completo
      das 12 entidades do sistema HOST, extraído campo a campo dos 15 Steps Java
      reais (`worker-java/.../host_hotline/step/`)
- [x] Motor heurístico (`domain/heuristica/`: estratégias de nome/tipo/estrutural
      + `motor_score.py` + `threshold.py`) rodando contra o schema do HOST e
      comparado com o golden dataset, em **dois cenários** (achado de code
      review — o primeiro sozinho inflava a robustez percebida):
      - `test_golden_dataset_sistemas.py`: coluna candidata == sinônimo cadastrado
        (recuperação do De/Para conhecido) — HOST: **98%** (86/88)
      - `test_golden_dataset_sistemas_variacoes_grafia.py`: coluna candidata com
        grafia DIFERENTE do sinônimo (truncamento estilo Firebird legado,
        sem underscore — ruído sintático real de sistema de origem) —
        HOST: **100%** (46/46)
      Ambos acima da meta do plano (≥ 90%); a estratégia de conteúdo
      (`estrategias/conteudo.py`) ainda é neutra — depende de amostra real via
      `SourceAdapter`, que só tem contrato, sem implementação (Fase 2)
- [x] Conversão das 6 skills documentadas (`SKILL/*.MD`) em
      `caderno/aprendido/licoes.jsonl` estruturado (8 lições, via `caderno.anotar()`)

Rodar `pytest tests/test_golden_dataset_sistemas*.py -v -s` para ver os números
de acerto atualizados sempre que o dicionário ou o motor mudar. Os dois testes
são parametrizados por sistema — ao bootstrapar um sistema novo, basta
acrescentá-lo ao dicionário `SISTEMAS` em `tests/test_golden_dataset_sistemas.py`
e ele passa a ser medido automaticamente nos dois cenários.

### Bootstrap de um sistema novo (protocolo)

Ver `docs/BOOTSTRAP_SISTEMA.md` — o passo a passo repetível usado para levar
cada um dos ~26 sistemas do `worker-java` para `base_conhecimento/<sistema>.json`.
