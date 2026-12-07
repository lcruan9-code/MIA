import { describe, expect, it } from "vitest";
import { parseOpcoes } from "@/lib/parseOpcoes";

function comBloco(json: string): string {
  return `Segue a analise.\n\n\`\`\`mia-opcoes\n${json}\n\`\`\``;
}

const VALIDO = JSON.stringify({
  pergunta: "Mapeio Preco Consumidor Final para preco_venda?",
  opcoes: [
    { id: "sim", titulo: "Sim, mapear", descricao: "vira preco_venda", tom: "ok", envia: "Sim, mapeie" },
    { id: "nao", titulo: "Nao, descartar", tom: "erro", envia: "Nao, descarte" },
    { id: "outro", titulo: "Eu digito", tom: "neutro", envia: null },
  ],
});

describe("parseOpcoes", () => {
  it("devolve opcoes nulas quando nao ha bloco", () => {
    const r = parseOpcoes("mensagem comum");
    expect(r.opcoes).toBeNull();
    expect(r.texto).toBe("mensagem comum");
  });

  it("extrai o bloco e tira o json do texto", () => {
    const r = parseOpcoes(comBloco(VALIDO));
    expect(r.texto).toBe("Segue a analise.");
    expect(r.opcoes?.pergunta).toBe("Mapeio Preco Consumidor Final para preco_venda?");
    expect(r.opcoes?.opcoes).toHaveLength(3);
  });

  it("aplica os padroes de multipla, descricao e tom", () => {
    const r = parseOpcoes(comBloco(VALIDO));
    expect(r.opcoes?.multipla).toBe(false);
    expect(r.opcoes?.opcoes[1].descricao).toBeNull();
    expect(r.opcoes?.opcoes[1].tom).toBe("erro");
  });

  it("cai para tom neutro quando o tom e invalido", () => {
    const json = JSON.stringify({
      pergunta: "p",
      opcoes: [{ id: "a", titulo: "A", tom: "roxo", envia: "A" }],
    });
    expect(parseOpcoes(comBloco(json)).opcoes?.opcoes[0].tom).toBe("neutro");
  });

  it("preserva envia nulo", () => {
    const r = parseOpcoes(comBloco(VALIDO));
    expect(r.opcoes?.opcoes[2].envia).toBeNull();
  });

  it("le multipla verdadeiro", () => {
    const json = JSON.stringify({
      pergunta: "quais entidades?",
      multipla: true,
      opcoes: [{ id: "p", titulo: "Produtos", envia: "produtos" }],
    });
    expect(parseOpcoes(comBloco(json)).opcoes?.multipla).toBe(true);
  });

  it("rejeita json malformado sem derrubar o texto", () => {
    const r = parseOpcoes(comBloco("{ isso nao e json"));
    expect(r.opcoes).toBeNull();
    expect(r.texto).toBe("Segue a analise.");
  });

  it("rejeita lista de opcoes vazia", () => {
    const json = JSON.stringify({ pergunta: "p", opcoes: [] });
    expect(parseOpcoes(comBloco(json)).opcoes).toBeNull();
  });

  it("rejeita mais de oito opcoes", () => {
    const opcoes = Array.from({ length: 9 }, (_, i) => ({
      id: `o${i}`,
      titulo: `Opcao ${i}`,
      envia: `${i}`,
    }));
    expect(parseOpcoes(comBloco(JSON.stringify({ pergunta: "p", opcoes }))).opcoes).toBeNull();
  });

  it("rejeita id duplicado", () => {
    const json = JSON.stringify({
      pergunta: "p",
      opcoes: [
        { id: "a", titulo: "A", envia: "a" },
        { id: "a", titulo: "B", envia: "b" },
      ],
    });
    expect(parseOpcoes(comBloco(json)).opcoes).toBeNull();
  });

  it("rejeita opcao sem titulo", () => {
    const json = JSON.stringify({ pergunta: "p", opcoes: [{ id: "a", envia: "a" }] });
    expect(parseOpcoes(comBloco(json)).opcoes).toBeNull();
  });

  it("rejeita bloco sem pergunta", () => {
    const json = JSON.stringify({ opcoes: [{ id: "a", titulo: "A", envia: "a" }] });
    expect(parseOpcoes(comBloco(json)).opcoes).toBeNull();
  });

  it("rejeita quando a chave envia nao existe", () => {
    const json = JSON.stringify({ pergunta: "p", opcoes: [{ id: "a", titulo: "A" }] });
    expect(parseOpcoes(comBloco(json)).opcoes).toBeNull();
  });

  // Saida REAL do minimax/minimax-m2.7:free em 2026-08-26, colada sem editar.
  // Serve de regressao: se mexerem no prompt ou no validador, este teste diz
  // se o contrato ainda casa com o que o modelo de verdade produz.
  it("aceita a resposta real do modelo em producao", () => {
    const real = [
      "Entendi. A coluna **Preco Consumidor Final** esta na sua planilha e preciso saber o que fazer com ela.",
      "",
      "```mia-opcoes",
      "{",
      '  "pergunta": "O que fazer com a coluna \'Preco Consumidor Final\'?",',
      '  "multipla": false,',
      '  "opcoes": [',
      "    {",
      '      "id": "preco_venda",',
      '      "titulo": "Mapear para preco_venda",',
      '      "descricao": "Usar o valor dessa coluna como preco de venda no LC",',
      '      "tom": "ok",',
      '      "envia": "Sim, mapeie Preco Consumidor Final para preco_venda"',
      "    },",
      "    {",
      '      "id": "descartar",',
      '      "titulo": "Descartar",',
      '      "descricao": "Ignorar essa coluna",',
      '      "tom": "erro",',
      '      "envia": "Nao, descarte a coluna Preco Consumidor Final"',
      "    },",
      "    {",
      '      "id": "outro",',
      '      "titulo": "Outro campo",',
      '      "descricao": "Eu digito qual campo do LC usar",',
      '      "tom": "neutro",',
      '      "envia": null',
      "    }",
      "  ]",
      "}",
      "```",
    ].join("\n");

    const r = parseOpcoes(real);

    expect(r.opcoes).not.toBeNull();
    expect(r.opcoes?.opcoes).toHaveLength(3);
    expect(r.opcoes?.multipla).toBe(false);
    expect(r.opcoes?.opcoes.map((o) => o.tom)).toEqual(["ok", "erro", "neutro"]);
    // A opcao de escape precisa sobreviver ao parse: e' o que devolve o
    // teclado ao usuario quando nenhuma alternativa serve.
    expect(r.opcoes?.opcoes[2].envia).toBeNull();
    // E o JSON nao pode vazar para a tela.
    expect(r.texto).not.toContain("mia-opcoes");
    expect(r.texto).toContain("Preco Consumidor Final");
  });
});
