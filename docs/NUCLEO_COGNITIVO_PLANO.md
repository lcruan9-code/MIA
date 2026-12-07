# Núcleo Cognitivo da MIA — Plano de Evolução

**Projeto:** MIA — Migração Inteligente Adaptativa  
**Repositório:** https://github.com/lcruan9-code/MIA  
**Status:** especificação de produto e arquitetura; implementação ainda não iniciada  
**Estratégia:** incremental, preservando o motor Java e os fluxos existentes

---

## 1. Decisão central

A MIA deve possuir identidade, procedimentos, conhecimento técnico e memória operacional independentes da LLM utilizada.

> A LLM é o mecanismo de raciocínio. A identidade, as regras de trabalho, o conhecimento validado e o estado das migrações pertencem à aplicação MIA.

Trocar o provedor, atingir a cota gratuita, reiniciar o agente ou limpar o histórico do chat não pode apagar quem é a MIA nem fazê-la perder o ponto de uma migração.

A missão principal é operacional: descobrir, analisar, mapear, preparar, executar e validar migrações de dados, além de prestar o suporte técnico estritamente necessário a esse serviço. A MIA não deve priorizar conversa social nem manter histórico conversacional sem utilidade para a operação.

## 2. Separação das memórias

A memória será dividida em cinco camadas, com responsabilidades diferentes.

### 2.1 Identidade permanente — `MIA.md`

Documento central, versionado e revisado por humanos. Deve definir:

- quem é a MIA e qual é sua missão;
- o que ela deve e não deve fazer;
- princípios de segurança e privacidade;
- regras de uso das ferramentas;
- critérios de evidência, confiança e aprovação;
- como carregar procedimentos e memória operacional;
- como agir quando não sabe ou quando uma ferramenta falha.

O `MIA.md` será a porta de entrada para o restante da documentação. O runtime deverá carregá-lo no prompt de sistema; apenas criar o arquivo não faz um modelo obedecê-lo automaticamente.

### 2.2 Procedimentos — `procedimentos/*.md`

Manuais pequenos e especializados, carregados sob demanda:

- analisar banco enviado;
- identificar sistema de origem;
- descobrir entidades e tabelas;
- mapear colunas;
- descobrir relacionamentos;
- gerar e compilar Steps;
- preparar e executar migração;
- validar resultado;
- tratar falhas e retomar operações.

Cada procedimento deve informar objetivo, pré-condições, ferramentas disponíveis, sequência recomendada, evidências esperadas, decisões que exigem aprovação, condições de parada e critérios de sucesso.

### 2.3 Conhecimento técnico

Preservar a separação já existente no caderno:

- `caderno/semente/`: conhecimento extraído de fontes confiáveis, documentação e Steps existentes; somente leitura pela MIA.
- `caderno/aprendido/`: descobertas feitas durante o trabalho.

Toda lição aprendida deve possuir procedência, data, sistema relacionado, evidência e situação. Uma hipótese não pode ser promovida a fato. Correções devem retificar lições anteriores sem apagar a trilha histórica.

### 2.4 Memória operacional

É a memória de uma migração em andamento. Deve ser estruturada e persistida pela aplicação, não depender do contexto da LLM nem ficar somente no histórico do navegador.

Um checkpoint de operação deve registrar, no mínimo:

- identificador do projeto e da operação;
- identificador do upload e identificador do job real do worker, quando existirem;
- sistema de origem e destino;
- etapa atual e etapas concluídas;
- entidades descobertas e aprovadas;
- mapeamentos, versão e evidências;
- pendências e aprovações aguardadas;
- última ação executada e resultado da ferramenta;
- próxima ação permitida;
- estado real conhecido do worker;
- datas, tentativas e versão do procedimento.

O checkpoint não deve armazenar linhas brutas de clientes. Deve privilegiar metadados, contagens, agregados e referências seguras aos arquivos.

### 2.5 Histórico de atendimento

Não é memória central da MIA. O histórico conversacional pode ser transitório e limitado ao necessário para compreender a interação atual. Quando uma resposta do operador tiver consequência técnica, ela deve ser convertida em um dado estruturado da operação ou em conhecimento validado — não preservada apenas como uma mensagem perdida no chat.

## 3. Protocolo de retomada

Ao iniciar ou retomar uma operação, a MIA deverá:

1. carregar a identidade e as regras permanentes;
2. localizar o checkpoint da operação;
3. recuperar somente os procedimentos e conhecimentos relevantes à etapa;
4. consultar o worker para verificar o estado real do job;
5. comparar o estado persistido com o estado efetivo;
6. identificar a próxima ação segura;
7. continuar sem repetir operações concluídas indevidamente.

Depois de cada operação importante, a aplicação deverá atualizar o checkpoint. A LLM não será a única responsável por lembrar de salvar.

A retomada deve ser idempotente sempre que possível. Antes de repetir uma ação, a MIA precisa verificar se ela já foi executada. Ações destrutivas, ambíguas ou sem recuperação segura exigem aprovação conforme a política do procedimento.

## 4. Arquitetura de LLMs

### 4.1 Um agente, vários provedores possíveis

A recomendação é manter uma única MIA coordenadora. Não criar vários agentes autônomos em paralelo nesta primeira etapa.

A MIA deve usar uma abstração de provedores, permitindo alternar entre:

- Groq;
- Google Gemini;
- OpenRouter;
- Ollama local, como alternativa futura.

A lista é de candidatos, não uma decisão definitiva de fornecedor. Cotas gratuitas, modelos disponíveis, suporte a tool calling, limites de contexto e políticas de dados devem ser novamente verificados antes de habilitar cada integração.

### 4.2 Papel da LLM principal

A LLM principal deve:

- interpretar o objetivo da migração;
- selecionar a ferramenta adequada;
- decidir a próxima etapa a partir de evidências;
- explicar resultados e problemas;
- formular perguntas estritamente necessárias;
- devolver decisões estruturadas para validação pela aplicação.

Ela não deve executar diretamente operações de banco, modificar estado crítico sem validação nem inventar resultados.

### 4.3 Modelo revisor

Uma segunda LLM poderá revisar mapeamentos ou decisões de risco quando isso agregar valor. Não deverá ser chamada para toda operação. Seu uso será seletivo para conter consumo e latência.

### 4.4 Fallback entre provedores

O fallback futuro deve funcionar entre provedores com chaves e endpoints independentes, não apenas entre modelos diferentes no mesmo endpoint.

O gerenciador deverá considerar:

- disponibilidade e latência;
- cota, rate limit e erros de autenticação;
- suporte a chamadas de ferramentas;
- contexto necessário para a tarefa;
- custo, quando aplicável;
- política de privacidade e retenção;
- compatibilidade do formato de mensagens e tool calls.

Ao trocar de provedor no meio de uma operação, a MIA deverá reconstruir o contexto a partir da identidade, procedimentos, checkpoint, resultados necessários e resumo operacional. Não deve depender da manutenção literal de uma sessão proprietária do provedor anterior.

## 5. Eficiência e consumo

A LLM não deve executar tarefas que o código determinístico consegue executar melhor.

Perfilamento, parsing de schema, contagem, comparação de tipos, estatísticas, validação de formatos, ordenação e verificações repetitivas devem ficar no Python/Java sempre que possível.

A LLM recebe evidências resumidas e solicita raciocínio apenas quando necessário.

Outras diretrizes:

- recuperar apenas os trechos de documentação pertinentes;
- carregar ferramentas relevantes para a etapa atual;
- limitar e resumir resultados extensos;
- registrar checkpoints em vez de reenviar conversas longas;
- evitar polling repetitivo da LLM para acompanhar jobs;
- não insistir em provedor que retornou rate limit;
- manter limites por operação, provedor e modelo.

## 6. Segurança e privacidade

- Chaves de API ficam apenas em `agent/.env`, nunca em arquivos versionados.
- O repositório contém somente exemplos com valores vazios ou fictícios.
- Não enviar dados identificáveis de clientes às LLMs por padrão.
- Perfilamento deve ocorrer localmente; enviar formatos, estatísticas e agregados.
- A política de dados de cada provedor/modelo deve ser avaliada separadamente.
- Ferramentas determinísticas validam os argumentos e as permissões antes da execução.
- Conhecimento aprendido não altera automaticamente identidade ou procedimentos oficiais.
- Logs e checkpoints não devem expor segredos ou dados pessoais desnecessários.

## 7. Diagnóstico do ponto de partida no repositório

A revisão estática identificou componentes que podem ser reaproveitados:

| Arquivo / módulo | Situação observada |
|---|---|
| `agent/app/llm.py` | Cliente OpenAI-compatível com retry e fallback entre modelos na configuração atual |
| `agent/app/config.py` | Uma URL, uma chave e uma lista de modelos; ainda não configura provedores independentes |
| `agent/app/loop.py` | Identidade e regras extensas embutidas no código; recebe histórico do frontend |
| `agent/app/caderno.py` | Separa semente e aprendizado, registra lições e retificações |
| `agent/app/prompt_secoes.py` e recuperação contextual | Base para recuperar instruções relevantes |
| `agent/app/tools/registry.py` | Catálogo central de ferramentas e executores |
| `agent/app/main.py` | Endpoint de chat recebe histórico; não foi identificado ali um protocolo completo de checkpoint operacional |

A existência desses módulos foi verificada por leitura de arquivos, mas esta especificação não representa teste de execução. A implementação deverá começar com auditoria dos fluxos reais e testes de integração.

## 8. Estratégia incremental

### Etapa A — Preparar as credenciais

Criar variáveis locais separadas para as chaves Groq e Gemini, protegidas pelo `.gitignore`. Nesta etapa, apenas preparar o arquivo. O código atual ainda usa `MIA_LLM_BASE_URL`, `MIA_LLM_API_KEY` e `MIA_LLM_MODEL`.

### Etapa B — Formalizar identidade e procedimentos

Criar `MIA.md` e os manuais especializados. Definir quais documentos são oficiais, quais são aprendidos e quem pode aprová-los. Depois, substituir gradualmente as instruções embutidas no código por carregamento versionado de arquivos.

### Etapa C — Memória operacional

Criar contratos de operação e checkpoint persistente. Integrar a atualização do estado aos executores das ferramentas e ao worker. Testar reinício do agente durante uma migração.

### Etapa D — Gerenciador multi-provedor

Criar adaptadores independentes para Groq e Gemini, mantendo o cliente atual como compatibilidade. Adicionar seleção, fallback entre provedores, verificação de capacidades e telemetria.

### Etapa E — Continuidade entre modelos

Testar uma operação que começa em um provedor e retoma em outro, com perda deliberada do histórico do chat. Garantir que a operação continue a partir do checkpoint.

### Etapa F — Aprendizado controlado

Classificar conhecimento por procedência e confiança, permitir retificação, revisão humana e promoção de lições para procedimentos oficiais.

## 9. Critérios de aceite

A arquitetura estará validada quando:

1. A MIA recuperar identidade e procedimentos após reinicialização.
2. Uma operação puder ser retomada sem depender do histórico do chat.
3. Uma LLM diferente conseguir continuar uma operação a partir do mesmo checkpoint.
4. A troca de provedor preservar chamadas de ferramentas e resultados necessários.
5. A indisponibilidade ou cota esgotada de um provedor não apagar o estado.
6. Mapeamentos e lições apresentarem evidências e procedência.
7. A MIA não executar ações que exigem aprovação sem obtê-la.
8. Nenhuma chave real estiver versionada.
9. Testes de privacidade confirmarem que dados sensíveis não são enviados desnecessariamente.
10. Sistemas e Steps já suportados continuarem funcionando após cada etapa.

## 10. Decisões de produto

- Uma única identidade da MIA, independente de modelo.
- Uma LLM coordenadora e fallback para outras LLMs.
- Segunda LLM revisora apenas em tarefas selecionadas.
- Markdown como formato de identidade e procedimentos legíveis por humanos.
- Estado operacional estruturado, persistido pela aplicação.
- Conhecimento técnico separado de conversa.
- Memória aprendida com procedência, retificação e aprovação.
- Python/Java executam operações determinísticas; LLM interpreta e coordena.
- Migração gradual, sem reescrever o worker Java.
- Nenhuma implementação estrutural nesta etapa de planejamento.

---

**Próximo passo recomendado:** concluir a preparação local das chaves e, na etapa seguinte, escrever e revisar o primeiro `MIA.md`. Só depois implementar o carregamento desse documento pelo runtime.
