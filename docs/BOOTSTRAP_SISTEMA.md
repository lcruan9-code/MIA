# Protocolo: bootstrap de um sistema no dicionário heurístico

Como levar um sistema do `worker-java` (código Java hard-coded, feito à mão)
para `base_conhecimento/<sistema>.json` (dicionário heurístico estruturado que
a MIA consulta e mede).

Este é o trabalho central da **Fase 4 (Autonomia)** do
`MIA_Plano_Geral_Revisado.md`: quanto mais sistemas bootstrapados, mais o motor
tem base para propor o mapeamento de um sistema **nunca visto** (o 27º).

> **Decisão do Ruan (2026-08-26):** um sistema de cada vez, com revisão entre
> cada um. Não usar orquestração em lote/paralelo para isso — ritmo controlável
> vale mais que velocidade aqui, porque cada dicionário errado envenena o motor.

## Estado atual

| Sistema | Status | Arquivo |
|---|---|---|
| HOST / HOTLINE (`hotline`) | ✅ feito (98% / 100%) | `base_conhecimento/host.json` |
| Excel (importador genérico) | ✅ feito | `base_conhecimento/excel.json` |
| GDOOR | ✅ feito (100% / 100%, sem exceções) | `base_conhecimento/gdoor.json` |

**Lista autoritativa dos sistemas** = o que `syspdv/adaptador/FabricaMigracao.java`
realmente roteia (não a lista de diretórios — ela inclui infraestrutura como
`mssql`, `mysqldump`, `postgres`, `icon`, que não são sistemas de origem):

```bash
grep -oE 'equalsIgnoreCase\("[a-z_0-9]+"\)|"[a-z_0-9]+"\.equals' syspdv/adaptador/FabricaMigracao.java
```

**29 sistemas roteados**, 3 feitos, **26 restantes**:
`acmil` · `arpa` · `athenas` · `better` · `clipp` · `clippro` · `conectpdv` ·
`digisat` · `esystem` · `gestores` · `gfil` · `hiper` · `lcweb` ·
`linkpro` · `moderniza` · `prodo` · `resulth` · `rm` · `salepro` · `sgbr` ·
`sicnet` · `sief` · `sti3` · `supermarket` · `trido` · `vrsystem` · `yzidro`

Notas: `clipp` (legado) e `clippro` (CLIP PRO / CLIPP STORE) são **sistemas
separados**, cada um com seu pacote e adaptador. `lcweb` é saída, não origem —
confirmar antes de tratar como sistema de origem.

## Passo a passo

### 1. Localizar o pacote VIVO do sistema

```
worker-java/src/br/com/lcsistemas/syspdv/<sistema>/
```
Exceção conhecida: `host_hotline` fica um nível acima (`br/com/lcsistemas/`),
não dentro de `syspdv/`.

> ⚠️ **Armadilha real (aconteceu com o GDOOR, 2026-08-26):** existem pacotes
> **legados órfãos** com o mesmo nome do sistema. `br/com/lcsistemas/gdoor/`
> (sem `syspdv`) não compila — importa `FabricaMigracao`, `MigracaoConfig`,
> `GerenciadorFirebird` que não existem nele — e ninguém o importa. O GDOOR
> real é `syspdv/gdoor/` (9 steps `Gdoor*Step.java`). Extrair De/Para de
> código morto envenena o dicionário heurístico.

**Sempre confirmar que o pacote é o vivo, antes de ler qualquer step:**

```bash
# 1. O sistema aparece no roteamento real?
grep -n "<sistema>" syspdv/adaptador/FabricaMigracao.java

# 2. Alguém fora do próprio pacote importa dele? (vazio = órfão)
grep -rl "br\.com\.lcsistemas\.<pacote>\." --include=*.java . | grep -v "^./<pacote>/"
```

Arquivos que interessam: `step/*.java` (incluindo o `StepBase.java` **daquele
pacote** — não presumir que é igual ao de outro sistema), o adaptador
(`MigracaoXxx.java`), e o `buildSteps` que define a ordem real. Alguns
sistemas têm **várias versões** de adaptador (ex: `MigracaoGdoor5/6/7`) —
conferir o que difere entre elas.

### 2. Extrair o De/Para lendo o código real

Não confiar em memória, documentação antiga ou `.md` de contexto — eles
divergem do código com frequência (já aconteceu: `contexto.MD` dizia Firebird,
os comentários dos Steps diziam MySQL). **A fonte de verdade é o `.java`.**

Para cada step, extrair:

1. Tabela origem → tabela destino
2. Por campo de destino: coluna(s) de origem, tipo, transformação/sanitização
   exata (citando o método usado), peso de confiança (0.5–1.0), validações
3. Regras de FK/lookup (cidade por IBGE, unidade por descrição, etc)
4. Ordem de execução e dependências — inclusive as **de dado consolidado**,
   que não aparecem em FK (ex: `GrupoTributacaoStep` depois de
   `AjustePosMigracaoStep`)
5. Filtros de linha (`WHERE`) na leitura da origem
6. Colunas temporárias criadas/removidas no cleanup
7. IDs fixos/constantes — registrar o **literal realmente usado no SQL**, não a
   constante declarada em `StepBase` (elas divergem em vários sistemas)
8. Inconsistências reais do código — registrar como estão, **não consertar**

### 3. Escrever `base_conhecimento/<sistema>.json`

Espelhar a estrutura de `host.json` (referência canônica): `sistema`,
`nome_completo`, `fonte`, `entidades{}` com `campos{}` (cada um com
`sinonimos`, `tipo`, `peso`, e opcionalmente `sanitizacao`, `validacao`,
`fallback`, `regra_conflito`, `observacao`), `ordem_execucao`,
`dependencias_de_dado`, `ids_fixos_reais_usados`,
`inconsistencias_detectadas_no_codigo_fonte`.

Sanitizações referenciadas em `"sanitizacao"` precisam existir registradas em
`domain/sanitizacao/higienizador.py` — hoje: `telefone`, `encoding_legado`,
`remover_pontuacao`, `valor_monetario`. Referenciar uma que não existe faz
`sanitizar()` levantar `EstrategiaDesconhecida` (falha alto, de propósito).

### 4. Medir contra o motor

Acrescentar o sistema ao dicionário `SISTEMAS` em
`tests/test_golden_dataset_sistemas.py` (com o conjunto de pares
`(entidade, campo)` cujo mapeamento correto é deliberadamente anti-intuitivo
por nome, se houver — campos de peso baixo por ambiguidade).

```bash
pytest tests/test_golden_dataset_sistemas.py tests/test_golden_dataset_sistemas_variacoes_grafia.py -v -s
```

Os dois testes são parametrizados: o sistema novo entra automaticamente nos
dois cenários (recuperação e fuzzy-match com grafia diferente).

Meta do plano: **≥ 90%** no primeiro cenário. Se ficar abaixo, **não forçar o
número** — investigar se é limitação real do motor (aí vira insumo para a
estratégia de conteúdo, hoje neutra) ou erro no dicionário.

### 5. Registrar o que foi aprendido

Lições novas descobertas no processo vão para `caderno/aprendido/licoes.jsonl`
**via `caderno.anotar()`**, nunca escrevendo o arquivo à mão — o formato real
(`quando`/`tipo`/`sistema`/`texto`/`fonte`) é definido pela função.

### 6. Rodar a suíte inteira e revisar

```bash
pytest tests/ -q
```

Antes de dar por concluído, revisar o dicionário gerado com o Ruan.
