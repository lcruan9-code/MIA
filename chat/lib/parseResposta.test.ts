import { describe, expect, it } from "vitest";
import { parseInline, parseResposta } from "@/lib/parseResposta";

describe("parseInline", () => {
  it("devolve uma unica parte de texto quando nao ha marcacao", () => {
    expect(parseInline("bom dia")).toEqual([{ tipo: "texto", valor: "bom dia" }]);
  });

  it("tira os asteriscos do negrito", () => {
    expect(parseInline("o campo **nome** e obrigatorio")).toEqual([
      { tipo: "texto", valor: "o campo " },
      { tipo: "negrito", valor: "nome" },
      { tipo: "texto", valor: " e obrigatorio" },
    ]);
  });

  it("reconhece codigo entre crases", () => {
    expect(parseInline("use `preco_custo` aqui")).toEqual([
      { tipo: "texto", valor: "use " },
      { tipo: "codigo", valor: "preco_custo" },
      { tipo: "texto", valor: " aqui" },
    ]);
  });

  it("reconhece negrito e codigo na mesma linha", () => {
    expect(parseInline("**Resumo:** mapeie `codigo`")).toEqual([
      { tipo: "negrito", valor: "Resumo:" },
      { tipo: "texto", valor: " mapeie " },
      { tipo: "codigo", valor: "codigo" },
    ]);
  });

  it("devolve texto vazio para entrada vazia", () => {
    expect(parseInline("")).toEqual([{ tipo: "texto", valor: "" }]);
  });
});

describe("parseResposta", () => {
  it("trata texto simples como um paragrafo", () => {
    expect(parseResposta("bom dia")).toEqual([
      { tipo: "paragrafo", partes: [{ tipo: "texto", valor: "bom dia" }] },
    ]);
  });

  it("reconhece titulo de nivel 2 e 3", () => {
    expect(parseResposta("## Resumo\n### Detalhe")).toEqual([
      { tipo: "titulo", nivel: 2, texto: "Resumo" },
      { tipo: "titulo", nivel: 3, texto: "Detalhe" },
    ]);
  });

  it("reconhece separador", () => {
    expect(parseResposta("---")).toEqual([{ tipo: "separador" }]);
  });

  it("junta linhas seguidas num paragrafo so", () => {
    expect(parseResposta("linha um\nlinha dois")).toEqual([
      { tipo: "paragrafo", partes: [{ tipo: "texto", valor: "linha um linha dois" }] },
    ]);
  });

  it("separa paragrafos por linha em branco", () => {
    expect(parseResposta("um\n\ndois")).toEqual([
      { tipo: "paragrafo", partes: [{ tipo: "texto", valor: "um" }] },
      { tipo: "paragrafo", partes: [{ tipo: "texto", valor: "dois" }] },
    ]);
  });

  it("reconhece lista nao ordenada", () => {
    expect(parseResposta("- um\n- dois")).toEqual([
      {
        tipo: "lista",
        ordenada: false,
        itens: [
          [{ tipo: "texto", valor: "um" }],
          [{ tipo: "texto", valor: "dois" }],
        ],
      },
    ]);
  });

  it("reconhece lista ordenada e aplica marcacao inline nos itens", () => {
    expect(parseResposta("1. **um**\n2. dois")).toEqual([
      {
        tipo: "lista",
        ordenada: true,
        itens: [
          [{ tipo: "negrito", valor: "um" }],
          [{ tipo: "texto", valor: "dois" }],
        ],
      },
    ]);
  });

  it("reconhece tabela com cabecalho e linhas", () => {
    const entrada = [
      "| Campo do LC | Coluna da planilha |",
      "|-------------|--------------------|",
      "| `nome` | Produto |",
      "| `codigo` | Codigo |",
    ].join("\n");

    expect(parseResposta(entrada)).toEqual([
      {
        tipo: "tabela",
        cabecalho: ["Campo do LC", "Coluna da planilha"],
        linhas: [
          ["`nome`", "Produto"],
          ["`codigo`", "Codigo"],
        ],
      },
    ]);
  });

  it("nao trata linha com pipe como tabela sem o separador", () => {
    expect(parseResposta("| isso nao e tabela |")).toEqual([
      { tipo: "paragrafo", partes: [{ tipo: "texto", valor: "| isso nao e tabela |" }] },
    ]);
  });

  it("reconhece bloco de codigo com linguagem", () => {
    expect(parseResposta("```sql\nselect 1\n```")).toEqual([
      { tipo: "codigo", linguagem: "sql", conteudo: "select 1" },
    ]);
  });

  it("reconhece bloco de codigo sem linguagem", () => {
    expect(parseResposta("```\nabc\n```")).toEqual([
      { tipo: "codigo", linguagem: null, conteudo: "abc" },
    ]);
  });

  it("transforma linha com emoji de status em destaque", () => {
    expect(parseResposta("✅ Aceito automatico")).toEqual([
      {
        tipo: "destaque",
        tom: "ok",
        partes: [{ tipo: "texto", valor: "Aceito automatico" }],
      },
    ]);
  });

  it("reconhece os tres tons de destaque", () => {
    const blocos = parseResposta("⚠️ cuidado\n\n❌ descartado");
    expect(blocos).toEqual([
      { tipo: "destaque", tom: "alerta", partes: [{ tipo: "texto", valor: "cuidado" }] },
      { tipo: "destaque", tom: "erro", partes: [{ tipo: "texto", valor: "descartado" }] },
    ]);
  });

  it("devolve lista vazia para texto vazio", () => {
    expect(parseResposta("   ")).toEqual([]);
  });
});
