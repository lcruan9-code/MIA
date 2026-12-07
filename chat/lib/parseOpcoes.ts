import type { BlocoOpcoes, Opcao, Tom } from "@/lib/tipos";

/** O bloco cercado que a MIA emite no fim de uma pergunta de escolha. */
const PADRAO_BLOCO = /```mia-opcoes\s*\n([\s\S]*?)\n?```/;

const MAX_OPCOES = 8;
const TONS: ReadonlySet<string> = new Set(["ok", "alerta", "erro", "neutro"]);

function ehObjeto(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === "object" && valor !== null && !Array.isArray(valor);
}

function textoNaoVazio(valor: unknown): string | null {
  return typeof valor === "string" && valor.trim() !== "" ? valor.trim() : null;
}

function validarOpcao(bruta: unknown): Opcao | null {
  if (!ehObjeto(bruta)) return null;

  const id = textoNaoVazio(bruta.id);
  const titulo = textoNaoVazio(bruta.titulo);
  if (id === null || titulo === null) return null;

  // A chave `envia` precisa existir: string manda mensagem, null devolve o foco
  // ao campo de digitação. Ausente significa que o modelo errou o formato.
  if (!("envia" in bruta)) return null;
  const envia = bruta.envia;
  if (envia !== null && typeof envia !== "string") return null;
  if (typeof envia === "string" && envia.trim() === "") return null;

  const tomBruto = bruta.tom;
  const tom: Tom = typeof tomBruto === "string" && TONS.has(tomBruto) ? (tomBruto as Tom) : "neutro";

  return {
    id,
    titulo,
    descricao: textoNaoVazio(bruta.descricao),
    tom,
    envia: envia === null ? null : envia.trim(),
  };
}

function validarBloco(bruto: unknown): BlocoOpcoes | null {
  if (!ehObjeto(bruto)) return null;

  const pergunta = textoNaoVazio(bruto.pergunta);
  if (pergunta === null) return null;

  if (!Array.isArray(bruto.opcoes)) return null;
  if (bruto.opcoes.length === 0 || bruto.opcoes.length > MAX_OPCOES) return null;

  const opcoes: Opcao[] = [];
  const vistos = new Set<string>();
  for (const bruta of bruto.opcoes) {
    const opcao = validarOpcao(bruta);
    if (opcao === null) return null;
    if (vistos.has(opcao.id)) return null;
    vistos.add(opcao.id);
    opcoes.push(opcao);
  }

  return { pergunta, multipla: bruto.multipla === true, opcoes };
}

/**
 * Separa o bloco de opções do texto da resposta.
 *
 * Falha em silêncio de propósito: o modelo do free tier erra o formato de vez em
 * quando, e isso não pode virar erro na tela nem apagar a resposta. Bloco
 * inválido devolve `opcoes: null` e o texto continua legível, sem o JSON.
 */
export function parseOpcoes(texto: string): { texto: string; opcoes: BlocoOpcoes | null } {
  const achado = PADRAO_BLOCO.exec(texto);
  if (achado === null) return { texto, opcoes: null };

  const limpo = (texto.slice(0, achado.index) + texto.slice(achado.index + achado[0].length)).trim();

  let bruto: unknown;
  try {
    bruto = JSON.parse(achado[1]);
  } catch {
    return { texto: limpo, opcoes: null };
  }

  return { texto: limpo, opcoes: validarBloco(bruto) };
}
