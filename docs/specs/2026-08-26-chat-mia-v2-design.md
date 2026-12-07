# Chat da MIA v2 — interação visual com cartões clicáveis

Data: 2026-08-26
Status: aprovado para planejamento

## Problema

O chat da MIA (`mia/chat`) funciona, mas a interação com o usuário é ruim:

1. As respostas chegam como **markdown cru**. O front usa `white-space: pre-wrap`
   e joga o texto direto na tela, então o usuário lê `**Preço de Custo**` com os
   asteriscos, e tabelas markdown viram um monte de `|` desalinhado.
2. Toda decisão exige **digitação**. A MIA pergunta cinco coisas de uma vez
   ("mapeio isso? descarto aquilo? qual a UF?") e o usuário precisa responder
   tudo em texto livre, sujeito a erro de digitação e ambiguidade.
3. Todo o render vive dentro de um único `page.tsx` de ~360 linhas que também
   cuida de estado, upload, SSE e health check.

## Escopo

**Dentro:** `mia/chat/` (front Next.js) e a constante `IDENTIDADE` em
`mia/agent/app/loop.py` (o system prompt da MIA).

**Fora — não tocar:** `worker-java`, `app/tools/*`, `registry.py`, `uploads.py`,
`caderno.py`, `llm.py`, `main.py`, e qualquer fluxo de migração. Nenhuma
ferramenta nova, nenhuma assinatura de ferramenta alterada.

## Decisões tomadas

| Decisão | Escolha |
|---|---|
| Tema visual | Claro / minimalista — o tema atual, refinado |
| Formato dos botões | Cartões clicáveis (título + descrição + tom) |
| Blocos informativos | Tabelas formatadas com CSS |
| Render de texto | Componentes React próprios (sem `react-markdown`) |
| Refatoração | Quebrar `page.tsx` em componentes antes de estilizar |
| Origem das opções | Bloco JSON emitido pela MIA via system prompt |
| Efeito do clique | Vira mensagem normal do usuário |
| Validação | Rota `/demo` + navegação no chat real |

---

## Parte 1 — Protocolo `mia-opcoes`

### Contrato

Quando a MIA fizer uma pergunta com respostas previsíveis, ela encerra a
resposta com um bloco cercado:

````
```mia-opcoes
{
  "pergunta": "Preço Consumidor Final parece ser o preço de venda. Mapeio?",
  "multipla": false,
  "opcoes": [
    {
      "id": "sim",
      "titulo": "Sim, mapear",
      "descricao": "Preço Consumidor Final → preco_venda",
      "tom": "ok",
      "envia": "Sim, mapeie Preço Consumidor Final para preco_venda"
    },
    {
      "id": "nao",
      "titulo": "Não, descartar",
      "descricao": "A coluna não vira preço",
      "tom": "erro",
      "envia": "Não, descarte essa coluna"
    },
    {
      "id": "outro",
      "titulo": "Outro campo",
      "descricao": "Eu digito qual",
      "tom": "neutro",
      "envia": null
    }
  ]
}
```
````

### Campos

| Campo | Tipo | Obrigatório | Significado |
|---|---|---|---|
| `pergunta` | string | sim | Título mostrado acima dos cartões |
| `multipla` | boolean | não (padrão `false`) | `true` = cartões viram toggle |
| `opcoes` | array (1..8) | sim | As escolhas |
| `opcoes[].id` | string | sim | Único dentro do bloco; usado como `key` do React |
| `opcoes[].titulo` | string | sim | Texto principal do cartão |
| `opcoes[].descricao` | string | não | Linha secundária |
| `opcoes[].tom` | `"ok"` \| `"alerta"` \| `"erro"` \| `"neutro"` | não (padrão `neutro`) | Cor da borda e do ícone |
| `opcoes[].envia` | string \| null | sim (a chave existe) | Texto enviado ao clicar. `null` = não envia nada, só devolve o foco ao campo de digitação |

### Comportamento no front

- O bloco é **removido do texto** antes do render. O usuário nunca vê o JSON.
- `multipla: false` → clicar num cartão envia `envia` imediatamente como
  mensagem do usuário, exatamente como se ele tivesse digitado.
- `multipla: true` → os cartões alternam entre marcado/desmarcado e aparece um
  botão **Confirmar**, que envia uma frase agregada no formato
  `"<pergunta sem interrogação>: <titulo1>, <titulo2>"`. Continua sendo uma
  única mensagem de usuário.
- Depois de responder, os cartões daquela mensagem ficam **desabilitados** e a
  escolha feita fica destacada. Não dá para responder duas vezes a mesma
  pergunta.
- Cartões só ficam ativos na **última** mensagem da MIA. Mensagens antigas
  mostram os cartões em estado inerte (histórico legível, sem clique).

### Degradação

Se o bloco não vier, vier malformado, ou o JSON não passar na validação, a
mensagem renderiza normalmente **sem cartões** e o usuário digita como hoje.
Nenhum erro é mostrado na tela; a falha de parse é silenciosa por design — um
modelo do free tier vai errar o formato às vezes, e isso não pode quebrar a
conversa.

### Mudança no system prompt

Uma seção nova é acrescentada a `IDENTIDADE` em `loop.py`, documentando o
formato acima e instruindo:

- Emitir o bloco **sempre que** a resposta terminar numa pergunta de escolha.
- Fazer **uma pergunta por vez** quando houver várias decisões pendentes,
  em vez de listar cinco perguntas numeradas numa mensagem só.
- Sempre incluir uma opção de escape (`envia: null`) quando nenhuma das
  alternativas cobrir o caso.
- Nunca inventar opções que mudem o significado do que ela perguntou em texto.

Nenhuma outra parte do prompt é alterada.

---

## Parte 2 — Componentes

### Estrutura de arquivos

```
mia/chat/
  app/
    page.tsx              container: estado, SSE, upload, health
    demo/page.tsx         galeria de blocos com dados fixos
    globals.css
  components/
    Cabecalho.tsx         marca, avatar, pílulas de saúde
    Composicao.tsx        textarea, anexo, botão enviar
    Trilha.tsx            passos "consultando…"
    BalaoUsuario.tsx
    MensagemMia.tsx       orquestra parse → blocos → cartões
    CartoesOpcao.tsx      os cartões clicáveis
    blocos/
      Paragrafo.tsx
      Titulo.tsx
      Lista.tsx
      Tabela.tsx
      Destaque.tsx
      Codigo.tsx
  lib/
    parseResposta.ts      markdown da MIA → árvore de blocos tipados
    parseOpcoes.ts        extrai e valida o bloco mia-opcoes
    tipos.ts              tipos compartilhados
  public/
    mia-avatar.png        rosto da MIA (arquivo a ser fornecido)
```

`page.tsx` mantém a lógica de estado, streaming SSE, upload e health check que
já existe hoje — ela funciona e não muda. O que sai de lá é só o JSX de render.

### O parser

`parseResposta(texto: string): Bloco[]` — função pura, sem dependência externa.
O projeto hoje tem só `next` e `react` como dependências de runtime, e continua
assim.

Blocos reconhecidos, porque são o que a MIA realmente emite:

| Entrada | Bloco |
|---|---|
| `## Título` / `### Título` | `titulo` |
| `**negrito**` dentro de texto | marcação inline em `paragrafo` |
| `` `código` `` inline | marcação inline em `paragrafo` |
| `- item` / `1. item` | `lista` |
| `\| a \| b \|` + separador | `tabela` |
| ` ```lang ... ``` ` | `codigo` |
| `---` | `separador` |
| Linha começando com ✅ ⚠️ ❌ | `destaque` com o tom correspondente |
| Resto | `paragrafo` |

`parseOpcoes(texto: string): { texto: string; opcoes: BlocoOpcoes | null }` —
extrai o bloco ```` ```mia-opcoes ````, valida contra o contrato acima e devolve
o texto já limpo. Validação rejeita: JSON inválido, `opcoes` vazio ou com mais
de 8 itens, `id` duplicado, `titulo` ausente, `envia` ausente da chave.

### Estilo dos blocos

- **Tabela**: cabeçalho com fundo suave, linhas zebradas, borda arredondada,
  scroll horizontal próprio em telas estreitas. Célula que contém só um número
  entre 0 e 1 vira um chip colorido de score (verde ≥ 0.75, âmbar ≥ 0.50,
  vermelho abaixo).
- **Destaque**: caixa com borda lateral colorida por tom.
- **Cartão de opção**: borda 1px que ganha cor e leve elevação no hover; tom
  define a cor da borda-esquerda e do ícone.
- Todos os tokens de cor saem das variáveis CSS que já existem em
  `globals.css` (`--ok`, `--alerta`, `--erro`, `--marca`), estendidas conforme
  necessário.

### Acessibilidade

- Cartões são `<button type="button">`, navegáveis por Tab e acionáveis por
  Enter/Espaço.
- Grupo de cartões tem `role="group"` com `aria-label` igual à `pergunta`.
- No modo `multipla`, cada cartão carrega `aria-pressed`.
- Cartões desabilitados usam o atributo `disabled`, não só estilo.

---

## Parte 3 — Testes e validação

### Unitários

`parseResposta` e `parseOpcoes` são funções puras e recebem testes com fixtures
tiradas de respostas reais da MIA, incluindo a resposta de mapeamento de
planilha que motivou este trabalho.

Casos que precisam estar cobertos:

- Tabela markdown completa vira bloco `tabela` com cabeçalho e linhas certos.
- `**texto**` some da saída e vira marcação.
- Bloco `mia-opcoes` é extraído e o texto devolvido não contém mais o JSON.
- JSON malformado → `opcoes: null` e texto intacto.
- `opcoes` vazio → rejeitado.
- `id` duplicado → rejeitado.
- Texto sem nenhum markdown → um único bloco `paragrafo`.

O projeto não tem runner de teste hoje. O plano de implementação decide qual
adicionar (`vitest` é o candidato natural para Next 15) — é dependência de
desenvolvimento, não de runtime.

### Visual

Rota `/demo` renderiza uma galeria com todos os blocos e todas as variações de
cartão, usando dados fixos. Serve para conferir o visual sem depender do
backend rodando.

### Fim a fim

Subir `next dev`, abrir o chat, mandar mensagens de exemplo e conferir na tela
real que o markdown sumiu e os cartões respondem ao clique.

---

## Pendência

O arquivo de imagem do rosto da MIA ainda não está no projeto. Até ele chegar,
`Cabecalho.tsx` usa um avatar de fallback com as iniciais. Colocar o arquivo em
`mia/chat/public/mia-avatar.png` é a única ação necessária para ativá-lo.
