import { describe, expect, it } from "vitest";
import { parseAcompanha } from "@/lib/parseAcompanha";

const JOB = "345d9d53-5c6a-41f4-82d4-04cb18e5e0cb";

function comBloco(json: string): string {
  return `Migracao disparada.\n\n\`\`\`mia-acompanha\n${json}\n\`\`\``;
}

describe("parseAcompanha", () => {
  it("devolve nulo quando nao ha bloco", () => {
    const r = parseAcompanha("mensagem comum");
    expect(r.acompanha).toBeNull();
    expect(r.texto).toBe("mensagem comum");
  });

  it("extrai o jobId e tira o json do texto", () => {
    const r = parseAcompanha(comBloco(JSON.stringify({ jobId: JOB, titulo: "198 produtos" })));
    expect(r.acompanha).toEqual({ jobId: JOB, titulo: "198 produtos" });
    expect(r.texto).toBe("Migracao disparada.");
  });

  it("aceita bloco sem titulo", () => {
    const r = parseAcompanha(comBloco(JSON.stringify({ jobId: JOB })));
    expect(r.acompanha?.titulo).toBeNull();
  });

  it("rejeita jobId que nao e uuid", () => {
    // Sem isso o chat ficaria consultando /status/ com lixo, de 10 em 10s.
    const r = parseAcompanha(comBloco(JSON.stringify({ jobId: "job-123" })));
    expect(r.acompanha).toBeNull();
    expect(r.texto).toBe("Migracao disparada.");
  });

  it("rejeita bloco sem jobId", () => {
    expect(parseAcompanha(comBloco(JSON.stringify({ titulo: "x" }))).acompanha).toBeNull();
  });

  it("rejeita json malformado sem derrubar o texto", () => {
    const r = parseAcompanha(comBloco("{ nao e json"));
    expect(r.acompanha).toBeNull();
    expect(r.texto).toBe("Migracao disparada.");
  });

  it("nao confunde com o bloco de opcoes", () => {
    const texto = "Escolha.\n\n```mia-opcoes\n{\"pergunta\":\"p\"}\n```";
    const r = parseAcompanha(texto);
    expect(r.acompanha).toBeNull();
    expect(r.texto).toBe(texto);
  });
});
