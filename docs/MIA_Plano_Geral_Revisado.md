# PLANO GERAL — MIA (Migração Inteligente Adaptativa)
### Agente Adaptativo de Migração de Dados — v2 (revisado a partir do `migrador-web-local`)

---

## 0. O QUE MUDOU NESTA VERSÃO

A v1 deste plano descrevia o MIA como um sistema a ser construído do zero. Depois de analisar o
código real do **`migrador-web-local`** (portal Next.js + worker Java + engine de steps), ficou claro que:

- **O MIA não começa do zero.** Ele começa com um corpus de produção: **25+ sistemas de origem já
  migrados manualmente** (gdoor, sgbr, clipp, hiper, sti3, digisat, sicnet, gestores, sief, athenas,
  trido, arpa, acmil, yzidro, host, host_hotline, entre outros), cada um com seus próprios `Step`
  hard-coded herdando de `StepBase`.
- **O contrato de execução segura que eu pedia no plano v1 já existe e já roda em produção**:
  a interface `MigracaoStep` (`prepare → execute → rollback → cleanup`) é exatamente o padrão de
  transação/rollback por unidade de trabalho que faltava no plano original.
- **A ordem topológica de tabelas também já existe**, só que hard-coded (`LcSchema.TABLE_ORDER`) —
  o MIA precisa generalizar isso, não inventá-lo.
- **As "lições aprendidas" já estão documentadas** na pasta `SKILL/` do próprio projeto (telefone,
  correção de nulos, tributação, parser JDBC, arquitetura ETL) — isso é literalmente o formato de
  memória evolutiva que o plano v1 propunha em teoria, só que hoje é markdown estático lido por
  humanos, não uma memória que o agente consulta e atualiza sozinho.

**Conclusão estratégica:** o MIA não é uma reescrita do migrador-web-local. É a camada de
**generalização** que pega o que os 25 pacotes `Step` fazem manualmente (ler schema, mapear campo,
resolver FK, sanitizar, decidir ordem) e transforma isso em inferência + memória, mantendo o motor
de execução (H2 staging, dump MySQL, contrato de step) que já está validado em produção.

---

## 1. VISÃO ESTRATÉGICA

Construir um **Agente Autônomo de Migração de Dados** capaz de interpretar sistemas legados
**sem exigir que um humano escreva um pacote `[Sistema]*Step.java` novo para cada cliente**,
usando:

- Dicionário heurístico estruturado (fonte primária) — **semente inicial extraída dos 25 sistemas já migrados**
- Análise de banco de dados (fonte principal)
- Visão computacional (fonte secundária de validação)
- Memória evolutiva (aprendizado contínuo) — **sucessora estruturada da pasta `SKILL/` atual**

> O objetivo final: quando chegar o sistema de origem #26, o MIA propõe o mapeamento
> (campo a campo, com score) em vez de alguém copiar `MigracaoSgbr.java` e reescrever 12 Steps na mão.

---

## 2. DIAGNÓSTICO DO SISTEMA ATUAL (baseline real)

### 2.1 O que já funciona e deve ser **reaproveitado**, não recriado

| Componente real | Papel | Decisão para o MIA |
|---|---|---|
| `MigracaoStep` (prepare/execute/rollback/cleanup) | Contrato de execução segura por entidade | **Adotar como o contrato de `application/use_cases`** |
| H2 in-memory (`MODE=MySQL`) como staging | Permite JOINs/validação antes do dump final | **Manter como staging layer em `infrastructure`** |
| `LcSchema.TABLE_ORDER` | Ordem manual de tabelas para evitar erro de FK no dump | **Vira caso particular (fallback) do resolvedor topológico automático** |
| `StepBase` (helpers: `extrairNumeros`, `limparTelefone`, `addTempColumn`, `execIgnore`) | Sanitização e utilitários JDBC comuns | **Migra para `domain/sanitizacao/` como estratégias reutilizáveis, não mais coladas em cada Step** |
| Pasta `SKILL/*/SKILL.MD` | Lições aprendidas por problema (telefone, nulos, tributação, parser, ETL) | **Vira o formato de entrada da memória evolutiva — precisa virar dado estruturado, não só prosa** |
| `banco_novo.sql` como Source of Truth do destino | DDL fixo do schema de destino | **Continua sendo o contrato de destino — o dicionário heurístico mapeia PARA esse schema** |

### 2.2 O que dói hoje (motivação quantificada do MIA)

- **25 pacotes de sistema, ~10-12 Steps cada** ⇒ **250-300 classes Java hand-written** só para
  mapeamentos de campo que, na maioria dos casos, seguem os mesmos padrões (telefone, CPF/CNPJ,
  NULL→0, FK por nome de coluna similar).
- Cada sistema novo repete o mesmo checklist manual (ver `MEMORIA.md` seção 4): criar 12 Steps,
  copiar um adaptador existente, ajustar índices Firebird temporários. **Zero reaproveitamento
  automático de padrão entre sistemas.**
- A ordem de execução correta (ex: `GrupoTributacaoStep` **precisa** ser o último, depois de
  `AjustePosMigracaoStep`) foi descoberta por tentativa e erro e documentada em prosa
  (`GRUPOTRIBUTACAO/SKILL.MD`, seção "Lições Aprendidas GDOOR 1.0") — isso é exatamente o tipo de
  regra que devia estar em memória estruturada e consultável, não em markdown que só humano lê.
- Sanitização de telefone teve uma versão errada em produção (`replace` de prefixo hardcoded)
  que **truncava dados e quebrava inserts** (`Data truncation: Data too long for column`) antes de
  ser corrigida para extração por regex. Isso é prova real de que sanitização hard-coded por
  sistema é frágil — heurística com estratégia única e testada (`extrairNumeros`) é mais segura.

Esse diagnóstico é o argumento de negócio pro MIA: não é "ter uma IA bonita", é **parar de escrever
250 classes Java na mão toda vez que aparece um cliente com um ERP diferente**.

---

## 3. PRINCÍPIOS FUNDAMENTAIS

### 3.1 Fonte de Verdade (prioridade)

1. Dicionário heurístico (semeado com os padrões reais dos 25 sistemas)
2. Banco de dados de origem (schema + amostra de dados)
3. Imagem (OCR / visão) — apoio, nunca decide sozinho

### 3.2 Filosofia

- Inferência baseada em evidências, nunca "achismo"
- Score de confiança explícito, com **threshold de decisão** (novo — ver seção 9)
- Baixo acoplamento entre módulos
- Aprendizado contínuo, mas **memória nunca sobrescreve o dicionário primário, só ajusta peso** (novo — ver seção 11.3)
- Execução seguindo o contrato **prepare → execute → rollback → cleanup** já validado no worker-java (novo — ver seção 8)
- Dry-run obrigatório antes de qualquer escrita real (novo)

---

## 4. ARQUITETURA — CLEAN ARCHITECTURE

```
mia/
│
├── domain/                ← Núcleo (regra de negócio pura)
├── application/           ← Casos de uso / orquestração / contrato de step
├── infrastructure/        ← DB origem+destino, staging H2, OCR, memória
├── interface/              ← CLI / API / UI
│
├── base_conhecimento/     ← Dicionário heurístico (semeado dos 25 sistemas)
├── memoria_agente/        ← Memória persistente (sucessora da pasta SKILL/)
│
└── main.py
```

A diferença estrutural em relação à v1: **`application/` agora carrega explicitamente o contrato
de execução segura** (prepare/execute/rollback/cleanup) como cidadão de primeira classe, porque é
isso que já roda em produção no worker-java e é o pedaço mais crítico de não perder ao generalizar.

---

## 5. CAMADAS DETALHADAS

### 5.1 DOMAIN

```
domain/
│
├── entidades/
│   ├── entidade.py
│   └── campo.py
│
├── heuristica/
│   ├── motor_score.py
│   ├── estrategias/
│   │   ├── nome.py            # similaridade de nome de coluna/tabela
│   │   ├── tipo.py            # tipo de dado
│   │   ├── conteudo.py        # regex / range de valores amostrados
│   │   └── estrutural.py      # FK / relacionamento
│
├── mapeamento/
│   └── mapper.py
│
├── sanitizacao/
│   ├── higienizador.py
│   └── estrategias/
│       ├── telefone.py        # extração por regex — portado 1:1 de StepBase.limparTelefone
│       ├── documento.py       # CPF/CNPJ
│       ├── nulos.py           # NULL → default, por tipo de coluna (ver seção 12)
│       └── encoding.py        # ISO-8859-1 / Windows-1252 → UTF-8, portado de PARSER_JDBC
│
├── ordenacao/
│   └── topologico.py          # NOVO — resolve ordem de tabelas via grafo de FK
│
└── contratos/
    ├── source_adapter.py      # leitura (equivalente ao antigo DatabaseAdapter)
    ├── target_adapter.py      # NOVO — escrita (create_schema, bulk_insert, upsert, transação)
    ├── vision_adapter.py
    ├── memoria_repository.py
    └── migration_step.py      # NOVO — prepare/execute/rollback/cleanup, herdado do MigracaoStep real
```

### 5.2 APPLICATION

```
application/
│
├── use_cases/
│   ├── analisar_schema.py
│   ├── executar_reverse_lookup.py
│   ├── resolver_ordem_execucao.py   # NOVO
│   ├── gerar_migracao.py
│   ├── validar_dados.py
│   └── revisar_ambiguidades.py      # NOVO — fila de decisão humana
│
└── orchestrator.py                  # equivalente generalizado do MigracaoEngine.java
```

O `orchestrator.py` assume o papel do `MigracaoEngine.java`: monta a lista de "steps" — só que
agora os steps não são mais classes hard-coded por sistema, são **instâncias geradas a partir do
mapeamento heurístico + ordem topológica**, executando sempre pelo mesmo contrato
`prepare/execute/rollback/cleanup`.

### 5.3 INFRASTRUCTURE

```
infrastructure/
│
├── database/
│   ├── firebird_adapter.py
│   ├── mysql_adapter.py
│   ├── postgres_adapter.py
│   └── sqlserver_adapter.py
│
├── staging/
│   └── h2_staging.py                # NOVO — porta o papel do H2 in-memory MODE=MySQL do worker-java
│
├── loader/
│   └── restaurador_banco.py         # .bak/.fbk restore — já existe validado (GerenciadorFirebird.java)
│
├── vision/
│   └── ocr_adapter.py
│
└── memoria/
    └── json_repository.py
```

**Por que manter staging H2 explícito:** o worker-java já provou em produção que rodar tudo em
memória com um MySQL-compatible engine (H2 `MODE=MySQL`) resolve o problema de JOINs complexos
durante a migração sem depender de instalação externa. Não há motivo para o MIA abrir mão disso —
é reaproveitamento direto, não teoria.

---

## 6. DICIONÁRIO HEURÍSTICO — SEMENTE REAL

Diferente da v1 (que tinha um exemplo genérico de "produto"), a semente inicial do MIA deve vir
**diretamente dos De/Para já validados nos 25 sistemas**. Exemplo extraído do `contexto.MD` (sistema HOST):

```json
{
  "entidades": {
    "cliente": {
      "sinonimos": ["clientes", "cliente"],
      "peso": 1.0,
      "campos": {
        "telefone": {
          "sinonimos": ["fone", "telefone", "celular", "tel_comercial"],
          "tipo": "texto",
          "sanitizacao": "telefone",
          "peso": 0.7
        },
        "documento": {
          "sinonimos": ["cpf", "cnpj", "cpf_cnpj"],
          "tipo": "texto",
          "sanitizacao": "documento",
          "peso": 0.9
        },
        "cidade": {
          "sinonimos": ["codigo_municipio", "id_cidade"],
          "tipo": "fk_externa",
          "resolucao": "lookup_por_codigo_ibge",
          "peso": 0.8,
          "fallback": "cidade_padrao_configurada_na_ui"
        }
      }
    },
    "produto": {
      "sinonimos": ["produtos", "produto", "mercadoria", "item"],
      "peso": 1.0,
      "campos": {
        "ncm": {
          "sinonimos": ["ncm"],
          "tipo": "texto",
          "sanitizacao": "remover_pontuacao",
          "peso": 1.0
        },
        "cest": {
          "sinonimos": ["cest"],
          "tipo": "texto",
          "validacao": "exatos_7_digitos_e_maior_que_zero",
          "peso": 0.9
        },
        "barras": {
          "sinonimos": ["barras", "gtin", "codigo_barras"],
          "tipo": "texto",
          "regra_conflito": "se_igual_a_referencia_ou_codigo_entao_limpar",
          "peso": 0.85
        }
      }
    }
  }
}
```

Isso não é um exemplo hipotético — é o comportamento documentado e já em produção do
`HostProdutoStep`/`HostClienteStep`. Extrair esses padrões dos 25 pacotes existentes vira uma
tarefa concreta de bootstrap (seção 15).

---

## 7. MOTOR HEURÍSTICO

Estratégias (mantidas da v1):

- Nome (similaridade)
- Tipo de dado
- Conteúdo (regex / range) — ex: CEST só é válido com 7 dígitos e `> 0` (regra real do sistema HOST)
- Estrutura (FK / relacionamento)

Resultado: **campo identificado + score de confiança + estratégia que decidiu** (novo — explicabilidade,
sem isso não dá pra debugar por que o motor errou).

---

## 8. CONTRATO DE EXECUÇÃO SEGURA (NOVO — CRÍTICO)

Este é o ajuste mais importante desta revisão. Portado diretamente da interface `MigracaoStep`
real, já validada em produção:

```python
class MigrationStep(Protocol):
    def nome(self) -> str: ...

    def prepare(self, ctx: MigrationContext) -> None:
        """Limpa staging, adiciona colunas auxiliares na origem se necessário."""

    def execute(self, ctx: MigrationContext) -> None:
        """Lê da origem (já mapeada pelo motor heurístico) e escreve no staging."""

    def rollback(self, ctx: MigrationContext) -> None:
        """Desfaz o que prepare/execute escreveram. Chamado automaticamente em erro."""

    def cleanup(self, ctx: MigrationContext) -> None:
        """Remove colunas auxiliares, libera recursos. Sempre roda, com ou sem erro."""
```

Regras de orquestração (`orchestrator.py`):

- Cada step roda dentro de uma transação isolada por entidade.
- Se `execute()` falhar, `rollback()` roda automaticamente antes de propagar o erro.
- `cleanup()` **sempre** roda, em qualquer cenário (sucesso ou falha) — padrão try/finally.
- **Modo dry-run**: `execute()` roda contra o staging (H2), nunca contra o destino final, até
  aprovação explícita de geração do dump/commit final.
- Idempotência: reexecutar um step já aplicado não deve duplicar dados (checagem por chave natural
  ou hash antes do insert).

---

## 9. THRESHOLD DE CONFIANÇA E REVISÃO HUMANA (NOVO)

O motor heurístico não decide sozinho em qualquer score. Regra proposta:

| Score | Ação |
|---|---|
| ≥ 0.85 | Auto-aceita o mapeamento, sem intervenção |
| 0.50 – 0.84 | Vai para fila de revisão humana (CLI/UI mostra origem, destino, score, estratégia vencedora) |
| < 0.50 | Descarta a inferência, marca campo como "não mapeado", não gera SQL para ele |

Isso é o "freio de mão" que faltava no plano v1 — sem ele, o agente autônomo decide sozinho em cima
de dado real de cliente, o que é o mesmo risco que já se provou real no bug de telefone
(`Data truncation`) quando uma sanitização mal calibrada rodou sem revisão.

---

## 10. ORDEM TOPOLÓGICA DE EXECUÇÃO (NOVO)

Hoje isso é uma lista manual (`LcSchema.TABLE_ORDER`) e regras descritas em prosa
(`ARQUITETURA_ETL/SKILL.MD`: dicionários base → entidades menores → parceiros → núcleo → lançamentos
→ ajustes → tributação). O MIA deve:

1. Construir um grafo de dependências a partir das FKs detectadas no schema de origem e destino.
2. Resolver ordem topológica automaticamente (Kahn's algorithm ou equivalente).
3. Permitir **override manual** por regra de negócio quando a FK não é suficiente — como o caso real
   documentado: `GrupoTributacaoStep` precisa rodar depois do `AjustePosMigracaoStep` mesmo sem uma
   FK formal entre eles, porque é uma dependência de *dado consolidado*, não de schema.
4. Esse tipo de regra "não-FK" vira entrada explícita no dicionário/memória (`depende_de:
   ["ajuste_pos_migracao"]`), não fica só documentada em markdown como está hoje.

---

## 11. MEMÓRIA EVOLUTIVA — SUCESSORA ESTRUTURADA DA PASTA `SKILL/`

### 11.1 Estrutura

```
memoria_agente/
  generico.json              # padrões válidos para qualquer sistema
  sistema_x.json              # ajustes específicos aprendidos por sistema
  licoes_aprendidas.json      # NOVO — versão estruturada do que hoje é SKILL/*/SKILL.MD
```

### 11.2 Exemplo de entrada estruturada (baseada em lição real do GRUPOTRIBUTACAO)

```json
{
  "regra": "grupotributacao_deve_rodar_por_ultimo",
  "origem": "GDOOR",
  "tipo": "dependencia_de_dado_consolidado",
  "descricao": "GrupoTributacaoStep depende de AjustePosMigracaoStep já ter rodado, senão CST/CFOP/CEST retornam nulos",
  "acao_no_orchestrator": "forcar_ordem_apos:ajuste_pos_migracao",
  "confianca": 1.0,
  "fonte": "incidente_documentado_producao"
}
```

### 11.3 Política de conflito (resposta à lacuna apontada na v1)

- A memória **nunca substitui** o dicionário heurístico primário.
- A memória pode **ajustar peso** de uma estratégia para um sistema específico (ex: "para sistemas
  Firebird 2.5, priorizar estratégia de conteúdo sobre nome").
- A memória pode **adicionar regra de ordem** (como o exemplo acima), mas não pode **redefinir**
  o mapeamento de um campo que o dicionário primário já classificou com score alto.
- Toda entrada de memória carrega `fonte` (de onde veio o aprendizado) — sem isso, memória vira
  caixa preta indebugável, o mesmo problema que a pasta `SKILL/` tem hoje (prosa sem estrutura).

---

## 12. SANITIZAÇÃO — PADRÕES PORTADOS DO PROJETO REAL

| Regra | Fonte real | Implementação no MIA |
|---|---|---|
| Telefone: extrair somente dígitos, truncar ao tamanho da coluna destino | `TELEFONE/SKILL.MD`, `StepBase.limparTelefone` | `domain/sanitizacao/estrategias/telefone.py` — regex `[^0-9]`, nunca `replace` de prefixo |
| Encoding legado (ISO-8859-1/Windows-1252) em dumps Firebird do Windows | `PARSER_JDBC/SKILL.MD` | `domain/sanitizacao/estrategias/encoding.py` — leitura byte a byte com charset explícito, nunca assumir UTF-8 |
| NULL → 0.000 em campos monetários (custo, preço, margem) | `CORRECAONULOO/SKILL.MD` | Regra por **tipo de coluna**, não por tabela específica — generalizar a partir dos UPDATEs documentados |
| NCM: remover pontuação (`,` e `.`) antes de inserir | `contexto.MD` (HOST) | Estratégia de conteúdo reutilizável para qualquer campo tipado como "código fiscal" |
| CEST: só migrar se tiver exatamente 7 dígitos e valor > 0 | `contexto.MD` (HOST) | Validação de conteúdo com regra de range/formato — vira parâmetro do dicionário, não código hard-coded |

Regra geral herdada do incidente real de produção (bug do telefone com `replace` de prefixo):
**toda sanitização de texto livre deve ser feita por extração positiva (regex de whitelist), nunca
por remoção de padrões conhecidos** — remoção por blacklist já provou ser frágil.

---

## 13. CONECTORES MULTI-SGBD

### 13.1 Contrato de leitura (já era assim na v1, mantido)

```
SourceAdapter:
  - connect()
  - get_tables()
  - get_columns()
  - sample_data()
```

### 13.2 Contrato de escrita (NOVO — lacuna crítica da v1)

```
TargetAdapter:
  - connect()
  - create_schema_if_needed()
  - begin_transaction() / commit() / rollback()
  - bulk_insert(tabela, registros)
  - upsert(tabela, chave, registros)
```

### 13.3 Bancos suportados

- Firebird (1.x → 4.x) — já validado (Jaybird em produção)
- MySQL (4 → 8) — destino já validado, incluindo modo dump MySQL 5.5.38 legado
- PostgreSQL (8.2 → 18)
- SQL Server

### 13.4 Loader de arquivos

- `.fbk` → restore automático (já validado: `GerenciadorFirebird.java`)
- `.mdf/.ldf` → attach
- Firebird `.fdb` → acesso direto

### 13.5 Staging interno

- H2 em memória, `MODE=MySQL`, papel exclusivo de rascunho/validação — **nunca é a entrega final**
  (regra já validada e documentada no `SDD_MigradorWeb.md` original: "o dump final não deve expor
  sintaxe H2").

---

## 14. MULTIMODALIDADE

Sem mudanças de princípio em relação à v1:

- Validar inferência, reduzir ambiguidade
- Nunca substitui o dicionário como fonte principal
- Casos concretos de uso a definir na Fase 3: print de tela de sistema legado sem acesso a banco,
  relatório impresso digitalizado, planilha exportada como imagem

---

## 15. MOTOR DE MAPEAMENTO

```json
{
  "produto": {
    "origem": ["PRODUTO", "PRODUTOS", "MERCADORIA"],
    "campos": {
      "descricao": ["nome", "descricao"],
      "preco_venda": ["valor", "preco"],
      "ncm": ["ncm"],
      "barras": ["barras", "gtin", "codigo_barras"]
    }
  }
}
```

---

## 16. FLUXO OPERACIONAL (revisado)

```
1. Carregar dicionário heurístico (+ memória evolutiva do sistema, se já conhecido)
2. Conectar/restaurar banco de origem
3. Ler schema de origem e destino
4. Aplicar reverse lookup (heurística: nome → tipo → conteúdo → estrutura)
5. Calcular score heurístico por campo
6. Aplicar threshold: auto-aceitar / enviar para revisão humana / descartar
7. Resolver ordem topológica de execução (FK + regras de dependência de dado da memória)
8. Rodar em modo DRY-RUN contra staging H2 (prepare → execute)
9. Sanitizar dados conforme estratégias do dicionário
10. Validar integridade no staging (contagens, FKs resolvidas, nulos tratados)
11. Apresentar resumo para aprovação humana (dry-run report)
12. Se aprovado: commit real (execute definitivo + cleanup), gerar dump/SQL final
13. Se erro em qualquer step: rollback automático do step, cleanup sempre roda
14. Atualizar memória evolutiva (novos mapeamentos aceitos, regras de ordem descobertas)
```

O passo 8/11 (dry-run + aprovação) é a inserção mais importante desta revisão: nenhuma escrita
definitiva acontece sem um relatório prévio revisável — isso não existia no fluxo v1.

---

## 17. ROADMAP (revisado — migração incremental, não reescrita)

### FASE 1 — MVP: Prova de conceito sobre sistema já conhecido
- Contratos (`SourceAdapter`, `TargetAdapter`, `MigrationStep`)
- Dicionário heurístico semeado com o De/Para real do sistema **HOST** (já documentado em detalhe no `contexto.MD` — melhor candidato para validar porque o mapeamento correto já é conhecido)
- Rodar o motor heurístico sobre o schema do HOST **sem consultar o de/para conhecido**, comparar o resultado do score contra o `MigracaoHost` real (`HostProdutoStep`, `HostClienteStep`, etc.) como golden dataset
- Meta de aceite: motor heurístico bate ≥ 90% dos mapeamentos campo-a-campo que os Steps hard-coded já fazem

### FASE 2 — INTELIGÊNCIA
- Threshold de confiança + fila de revisão humana
- Memória evolutiva estruturada (bootstrap a partir da pasta `SKILL/` atual — converter as 6 lições documentadas em entradas estruturadas)
- Resolução topológica automática, validada contra `LcSchema.TABLE_ORDER` como golden reference

### FASE 3 — MULTIMODAL
- OCR como validação secundária
- Casos de uso concretos definidos (print de tela / relatório digitalizado)

### FASE 4 — AUTONOMIA
- Extrair dicionário heurístico automaticamente dos outros 24 sistemas já migrados (gdoor, sgbr, clipp, hiper, sti3, digisat, sicnet, gestores, sief, athenas, trido, arpa, acmil, yzidro, ...) — cada um vira um caso de teste de regressão
- Schema drift: detectar quando um sistema já mapeado muda de versão
- Autoaprendizado com aprovação humana decrescente conforme confiança sobe

---

## 18. DIFERENCIAL

> O MIA não migra dados. Ele generaliza um motor de migração que já funciona em produção para
> 25 sistemas diferentes, substituindo "escrever 12 classes Java por sistema novo" por
> "inferir o mapeamento com score, revisar o que for ambíguo, e aprender para a próxima vez".

---

## 19. PRÓXIMOS PASSOS CONCRETOS

1. Extrair para JSON estruturado o De/Para do sistema **HOST** (já 100% documentado em `contexto.MD`) — vira o primeiro dicionário heurístico real e o golden dataset da Fase 1.
2. Implementar os contratos (`SourceAdapter`, `TargetAdapter`, `MigrationStep`) em Python, espelhando 1:1 a interface `MigracaoStep` real do worker-java.
3. Portar as estratégias de sanitização de `StepBase` (telefone, encoding, nulos) para `domain/sanitizacao/estrategias/`, com testes usando os casos reais documentados (`(0xx) 9-1234-5678`, etc.).
4. Rodar o motor heurístico contra o schema do HOST e comparar com os 12 Steps reais (`NcmStep`, `CestStep`, `CategoriaStep`, ..., `ReceberStep`) para calibrar os pesos das estratégias antes de tentar um sistema desconhecido.
5. Converter as 6 skills documentadas (`ARQUITETURA_ETL`, `PARSER_JDBC`, `GRUPOTRIBUTACAO`, `CORRECAONULOO`, `TELEFONE`, `UI_NETBEANS`) em entradas estruturadas de `memoria_agente/licoes_aprendidas.json`.

---

FIM DO DOCUMENTO
