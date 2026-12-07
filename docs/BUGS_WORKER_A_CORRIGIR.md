# Bugs do worker-java descobertos no bootstrap da MIA

Defeitos reais encontrados lendo o código do `worker-java` durante a extração
dos dicionários heurísticos. **Nada aqui foi corrigido** — o `worker-java` é
outro projeto e alterá-lo exige confirmação explícita do Ruan.

Este arquivo existe para que o achado não se perca entre uma sessão e outra.

---

## 1. GDOOR ignora o regime tributário do portal (CONFIRMADO COMO BUG)

**Classificação:** bug a corrigir (decisão do Ruan, 2026-08-26).
**Severidade:** alta — afeta CST e CFOP de **todo** produto migrado do GDOOR.
**Arquivo:** `worker-java/src/br/com/lcsistemas/syspdv/gdoor/step/GdoorProdutoStep.java`
**Linhas:** 147–157

### O que o código faz hoje

```java
Integer idCstSN = mapaCstB.get(stNorm);                       // Simples  (tabela B)
int idCfopSN = ("60".equals(stNorm) || "500".equals(stNorm)) ? 355 : 289;

String cstNorm = stNorm.length() == 3 ? stNorm.substring(1) : stNorm;
Integer idCstN = mapaCstA.get(cstNorm);                       // Normal   (tabela A)
int idCfopN = ("60".equals(stNorm) || "500".equals(stNorm) || "560".equals(stNorm)) ? 355 : 289;

Integer idCstFinal  = (idCstN != null) ? idCstN  : idCstSN;   // <-- "NORMAL vence"
int     idCfopFinal = (idCstN != null) ? idCfopN : idCfopSN;
if (idCstFinal == null) idCstFinal = 1;
```

O regime **nunca é lido**. A escolha entre Normal e Simples é inferida por
qual mapa resolve primeiro — a heurística "NORMAL vence".

### Por que é bug

Contraria a regra geral do projeto, registrada em
`caderno/semente/_geral.json` (assunto `tributacao_por_regime`):

> id_cst e id_cfop do produto ramificam pelo REGIME escolhido no portal
> (SIMPLES ou NORMAL). **Nunca por heurística do tipo 'normal vence'.**

Essa regra veio de uma correção real de produção (2026-06-30, sistema
HOST/HOTLINE), onde a mesma heurística gerava tributação errada **sem erro
visível** — o dado saía plausível e errado.

Consequência concreta no GDOOR: um cliente do **Simples Nacional** cujo
código `ST` também exista na tabela A recebe CST/CFOP de **Regime Normal**,
silenciosamente.

### Padrão correto (já usado por outros sistemas)

`arpa`, `esystem`, `linkpro`, `prodo`, `excel` fazem certo. Exemplo de
`ArpaProdutoStep.java:42`:

```java
boolean simples = !"NORMAL".equalsIgnoreCase(ctx.getConfig().getRegimeTributario());
```

...e daí ramificam explicitamente entre `mapaCstB` (Simples) e `mapaCstA`
(Normal), como o `HostProdutoStep` também faz.

### Correção proposta

Substituir a inferência por leitura explícita do regime:

```java
boolean simples = !"NORMAL".equalsIgnoreCase(ctx.getConfig().getRegimeTributario());

Integer idCstFinal;
int idCfopFinal;
if (simples) {
    idCstFinal  = mapaCstB.get(stNorm);
    idCfopFinal = ("60".equals(stNorm) || "500".equals(stNorm)) ? 355 : 289;
} else {
    String cstNorm = stNorm.length() == 3 ? stNorm.substring(1) : stNorm;
    idCstFinal  = mapaCstA.get(cstNorm);
    idCfopFinal = ("60".equals(stNorm) || "500".equals(stNorm) || "560".equals(stNorm)) ? 355 : 289;
}
if (idCstFinal == null) idCstFinal = 1;  // fallback atual, manter
```

**Atenção ao aplicar:** isso **muda o resultado** de migrações GDOOR que hoje
caem no ramo Normal por acidente. Vale conferir com uma migração real antes
de publicar, e avisar quem já usou o GDOOR recentemente.

---

## 2. GDOOR: `ehPJ` conta caracteres da máscara, não dígitos

**Severidade:** média — classifica pessoa física como jurídica.
**Arquivo:** `syspdv/gdoor/step/GdoorClienteStep.java`

```java
boolean ehPJ = fit(cnpj, 19).length() >= 14;
```

Avalia o comprimento da **string com máscara**. Um CPF formatado
`"123.456.789-01"` tem 14 caracteres → classificado como **PJ**, o que muda
`razao_social`, `ie` e `rg`.

**Correção:** contar dígitos, não caracteres —
`extrairNumeros(cnpj).length() == 14` (o `StepBase` já tem `extrairNumeros`).

---

## 3. GDOOR: índices temporários ficam órfãos em caso de erro

**Severidade:** média — deixa lixo no banco Firebird **do cliente**.
**Arquivo:** `syspdv/gdoor/MigracaoGdoor5.java`

`removerIndicesTemporarios()` é chamado só no caminho feliz, depois do laço
de steps. Se qualquer step lançar `MigracaoException`, os 10 índices criados
em `ESTOQUE`, `FORNECEDOR` e `CLIENTE` permanecem no banco de origem.

**Correção:** mover a chamada para um bloco `finally`.

---

## 4. GDOOR: `cleanup()` é chamado duas vezes no caminho de erro

**Severidade:** baixa.
**Arquivo:** `syspdv/gdoor/MigracaoGdoor5.java`

No caminho de exceção, `step.cleanup(ctx)` roda no `catch` **e** de novo no
`finally`.

---

## 5. GDOOR: `GdoorCestStep` é trabalho morto

**Severidade:** baixa (desperdício, não erro de dado).
**Arquivo:** `syspdv/gdoor/step/GdoorProdutoStep.java`

`id_cest` do produto é **sempre NULL** (hardcoded). Logo o `GdoorCestStep`
inteiro, o mapa `mapaCest` e o índice `IDX_EST_CEST` rodam sem afetar o
resultado. `ESTOQUE.COD_CEST` é lido e descartado.

**Decisão pendente:** implementar de verdade (resolver o CEST via a FK) ou
remover o step morto?

---

## Outras inconsistências registradas (sem ação proposta)

As demais divergências encontradas por sistema ficam nos próprios
dicionários, no campo `inconsistencias_detectadas_no_codigo_fonte`:

- `base_conhecimento/gdoor.json` — 26 itens
- `base_conhecimento/host.json` — 6 itens
