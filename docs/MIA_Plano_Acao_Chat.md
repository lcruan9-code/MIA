# PLANO DE AÇÃO — Chat MIA (Fase de Testes)
### Frontend Vercel + Backend local (sua máquina) + OpenRouter

---

## 0. DECISÕES JÁ TRAVADAS NESTA FASE

- **Frontend**: Next.js no Vercel (gratuito, sempre no ar, sem sleep)
- **Backend**: roda na sua máquina (onde já tem poder de processamento pra bancos de 2GB+), exposto publicamente via túnel
- **Modelo de IA**: OpenRouter, modelo `:free`, só para esta fase de testes
- **Memória evolutiva**: fica local (arquivos/SQLite na sua máquina) — não precisa de Postgres na nuvem ainda, porque quem acessa os dados é o próprio backend local
- **Claude API**: fica pra depois — o código já nasce preparado pra troca, mas não ativamos agora
- **Regra de ouro mantida**: o modelo nunca recebe dado bruto do banco, só schema + amostra — isso já vale desde o primeiro teste, não é algo pra "ajustar depois"

---

## 1. FLUXO GERAL DESTA FASE

```
[Você/testador]
      │
      ▼
[Chat no Vercel] ──HTTPS──▶ [Túnel público] ──▶ [Backend na sua máquina]
                                                        │
                                                        ├─▶ [Motor de migração (worker-java ou MIA Python)]
                                                        ├─▶ [Memória evolutiva local]
                                                        └─▶ [OpenRouter API] (tool use / decisões)
```

O ponto-chave: **sua máquina precisa estar ligada e com o backend + túnel ativos** sempre que alguém (você ou outra pessoa) for usar o chat publicado. Isso é esperado e aceitável nesta fase — é o preço de não ter custo de hospedagem ainda.

---

## 2. FASE 1 — Backend local como servidor de agente

### Objetivo
Transformar a engine de migração num serviço HTTP que expõe **ferramentas** (não formulários) para o modelo chamar.

### Passos

1. **Criar um serviço HTTP simples** (recomendo Python + FastAPI, ou Node + Express — o que for mais rápido pra você mexer). Ele expõe:
   - `POST /chat` — recebe a mensagem do usuário, roda o loop de tool use com o OpenRouter, devolve a resposta (com streaming, se possível)
   - `POST /upload` — recebe o arquivo (banco `.fdb`/`.fbk` ou planilha Excel), salva localmente, devolve um `job_id`
   - `GET /status/{job_id}` — consulta progresso (reaproveita o que o `worker-java` já expõe hoje)

2. **Definir as ferramentas (tools) que o modelo pode chamar**, uma por uma, cada uma chamando a engine real por trás:

   | Ferramenta | O que faz | Chama hoje (worker-java) |
   |---|---|---|
   | `analisar_schema(job_id)` | Lê tabelas/colunas da origem, devolve metadados (nunca os dados em si) | `GerenciadorFirebird` / leitura de schema |
   | `mapear_campos(job_id, entidade)` | Roda o motor heurístico numa entidade, devolve mapeamento + score | novo — usa o dicionário heurístico |
   | `resolver_ordem_execucao(job_id)` | Devolve a ordem topológica das entidades a migrar | equivalente ao `LcSchema.TABLE_ORDER`, generalizado |
   | `rodar_step_dry_run(job_id, entidade)` | Executa `prepare→execute` contra o staging H2, sem gravar destino final | Steps existentes, em modo dry-run |
   | `revisar_ambiguidade(job_id, campo, resposta_usuario)` | Registra a decisão humana quando o score cai na faixa 0.5–0.84 | novo |
   | `gerar_migracao(job_id)` | Roda o `cleanup` e gera o dump final (`TabelasParaImportacao.sql`) | `SqlFileWriter` |

3. **Cada tool retorna só o necessário pro modelo decidir** — nunca a tabela inteira. Ex: `analisar_schema` devolve nomes de coluna, tipos, contagem de linhas, 10-20 linhas de amostra por tabela. Isso é o que mantém o custo de API baixo independente do tamanho do banco.

### Entregável desta fase
Um serviço rodando em `localhost:8080` (ou porta que preferir) respondendo a essas rotas, testável via `curl`/Postman antes de conectar qualquer IA.

---

## 3. FASE 2 — Orquestração com OpenRouter

### Objetivo
O modelo decide quando chamar cada ferramenta, narra o progresso, e para para perguntar quando necessário.

### Passos

1. **Criar conta no OpenRouter**, gerar API key (sem cartão, como confirmamos).
2. **Filtrar modelos `:free` que suportam tool use** — nem todos suportam; verificar na própria listagem do OpenRouter (`supported_parameters=tools`).
3. **Implementar o loop de tool use**:
   ```
   1. Envia: mensagem do usuário + definição das 6 ferramentas
   2. Modelo responde com texto e/ou pedido de chamada de ferramenta
   3. Backend executa a ferramenta pedida (chama a engine real)
   4. Resultado da ferramenta volta pro modelo
   5. Repete até o modelo responder só com texto (sem novo tool_call)
   ```
4. **Configurar por variável de ambiente**, não hard-coded:
   ```
   AI_PROVIDER=openrouter
   AI_MODEL=<modelo-free-escolhido>
   AI_API_KEY=<sua-key-openrouter>
   ```
   Isso é o "botão de troca" — quando decidirem usar Claude, só muda `AI_PROVIDER` e `AI_MODEL`, o resto do código não muda (a API do OpenRouter é compatível no formato).

### Entregável desta fase
Você manda uma mensagem tipo *"analisa esse banco que subi"* no terminal/Postman e o modelo já chama `analisar_schema` sozinho e responde em linguagem natural.

---

## 4. FASE 3 — Expor o backend publicamente

### Objetivo
Sua máquina vira acessível de fora, sem custo, pro frontend no Vercel conseguir falar com ela.

### Passos

1. **Instalar Cloudflare Tunnel** (`cloudflared`) — gratuito, mais estável que ngrok pra uso contínuo.
2. **Criar um túnel nomeado** (não o "quick tunnel", que muda de endereço toda vez que reinicia) — assim você tem uma URL fixa tipo `mia-backend.seudominio.com` ou um subdomínio gratuito do Cloudflare.
3. **Adicionar autenticação simples no backend** — um token fixo que o frontend manda em todo request (`Authorization: Bearer <token>`). Sem isso, qualquer pessoa que descobrir a URL pode bater no seu servidor local.
4. **Testar de outro dispositivo/rede** (ex: celular no 4G) pra confirmar que a URL pública realmente funciona antes de conectar o frontend.

### Entregável desta fase
Uma URL pública estável que responde exatamente como o `localhost` respondia.

---

## 5. FASE 4 — Frontend de chat no Vercel

### Objetivo
Interface de chat simples, com upload de arquivo, publicada e compartilhável.

### Passos

1. **Criar (ou adaptar) um projeto Next.js** com:
   - Tela de chat (histórico de mensagens + input)
   - Botão de anexar arquivo (banco ou planilha) — upload vai direto pro endpoint `/upload` do backend (via URL pública do túnel), não passa pela Vercel
   - Indicador de progresso durante o processamento (polling em `/status/{job_id}` ou streaming)
2. **Configurar a URL do backend como variável de ambiente** (`NEXT_PUBLIC_BACKEND_URL`) — assim, se o túnel mudar de endereço, você só atualiza uma variável na Vercel, sem tocar em código.
3. **Deploy no Vercel** (gratuito, conecta direto no seu repositório Git).
4. **Tratar o caso de backend offline com clareza**: se sua máquina estiver desligada, o frontend deve mostrar uma mensagem clara ("o servidor de teste está offline no momento") em vez de travar silenciosamente — importante quando outras pessoas forem testar sem você por perto.

### Entregável desta fase
Link público (`seu-projeto.vercel.app`) que qualquer pessoa acessa, mas que só funciona com sua máquina ligada.

---

## 6. FASE 5 — Memória e primeiros testes reais

### Objetivo
Começar a acumular a memória evolutiva de verdade, com bancos diferentes.

### Passos

1. Rodar o fluxo completo (upload → análise → mapeamento → revisão de ambiguidade → dry-run → geração) com **um sistema de origem já conhecido primeiro** (ex: HOST, que já está 100% documentado) — serve de golden test antes de ir pra sistemas desconhecidos.
2. Repetir com bancos de outros sistemas dos 25 que vocês já têm mapeados manualmente — cada um vira um teste de regressão: o motor heurístico bateu com o que o `Step` hard-coded já fazia?
3. A cada teste, garantir que a memória local está de fato registrando: mapeamentos aceitos, regras de ordem descobertas, ajustes de peso por sistema.
4. Manter um log simples de "o que o motor errou" — isso vira a lista de prioridades pra calibrar os pesos das estratégias heurísticas.

---

## 7. CHECKLIST OPERACIONAL (toda vez que for testar ou compartilhar o link)

- [ ] Backend local rodando (`localhost:8080` respondendo)
- [ ] Túnel ativo e apontando pro backend
- [ ] Testar a URL pública uma vez antes de mandar o link pra alguém
- [ ] Confirmar que a `AI_API_KEY` do OpenRouter ainda é válida e não bateu no limite diário
- [ ] Se for uma sessão mais longa de testes, ficar de olho no rate limit (~20 req/min) — cada chamada de ferramenta conta como uma requisição

---

## 8. QUANDO "SUBIR PODER" (referência futura, não fazer agora)

Quando decidirem migrar pra API do Claude:
1. Trocar só `AI_PROVIDER=anthropic` e `AI_MODEL=<modelo-claude>` nas variáveis de ambiente
2. Nenhuma mudança de código nas ferramentas nem no frontend
3. Nesse momento também vale revisitar hospedagem do backend (sair da sua máquina), já discutido antes (Render pago, ou streaming pra caber no free)

---

## 9. ORDEM RECOMENDADA DE EXECUÇÃO

```
1. Fase 1 (backend + ferramentas)      ← começar por aqui
2. Fase 2 (loop OpenRouter)
3. Fase 3 (túnel público)
4. Fase 4 (frontend Vercel)
5. Fase 5 (testes reais + memória)
```

Cada fase é testável isoladamente antes de avançar pra próxima — não precisa ter o túnel funcionando pra testar o loop de tool use, por exemplo.

---

FIM DO DOCUMENTO
