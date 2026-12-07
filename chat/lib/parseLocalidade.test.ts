import { describe, expect, it } from "vitest";

import { parseLocalidade } from "@/lib/parseLocalidade";

describe("parseLocalidade", () => {
  it("extrai o bloco e tira ele do texto", () => {
    const bruto = [
      "Vamos definir o destino.",
      "```mia-localidade",
      '{"pergunta": "Qual a cidade?", "uf_sugerida": "pa", "cidade_sugerida": "Belem"}',
      "```",
    ].join("\n");

    const { texto, localidade } = parseLocalidade(bruto);

    expect(texto).toBe("Vamos definir o destino.");
    expect(localidade).toEqual({
      pergunta: "Qual a cidade?",
      ufSugerida: "PA",
      cidadeSugerida: "Belem",
    });
  });

  it("ignora UF fora do formato de duas letras", () => {
    const bruto = '```mia-localidade\n{"pergunta": "Onde?", "uf_sugerida": "Para"}\n```';
    expect(parseLocalidade(bruto).localidade?.ufSugerida).toBeNull();
  });

  it("some em silencio quando o JSON esta quebrado", () => {
    const bruto = "Texto normal.\n```mia-localidade\n{quebrado\n```";
    const { texto, localidade } = parseLocalidade(bruto);
    expect(localidade).toBeNull();
    expect(texto).toBe("Texto normal.");
  });

  it("exige pergunta", () => {
    const bruto = '```mia-localidade\n{"pergunta": "  "}\n```';
    expect(parseLocalidade(bruto).localidade).toBeNull();
  });

  it("nao mexe em texto sem o bloco", () => {
    const bruto = "Migracao concluida.";
    expect(parseLocalidade(bruto)).toEqual({ texto: bruto, localidade: null });
  });
});
