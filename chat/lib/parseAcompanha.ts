import type { BlocoAcompanha } from "@/lib/tipos";

/** Bloco que a MIA emite logo depois de disparar uma migracao. */
const PADRAO_BLOCO = /```mia-acompanha\s*\n([\s\S]*?)\n?```/;

/** jobId do motor e' UUID. Validar evita o chat ficar consultando lixo. */
const PADRAO_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function textoNaoVazio(valor: unknown): string | null {
  return typeof valor === "string" && valor.trim() !== "" ? valor.trim() : null;
}

/**
 * Separa o bloco de acompanhamento do texto da resposta.
 *
 * Mesma politica do parseOpcoes: bloco invalido nao vira erro na tela. Sem o
 * cartao de progresso o usuario ainda consegue perguntar "ficou pronta?" como
 * fazia antes — degrada, nao quebra.
 */
export function parseAcompanha(texto: string): {
  texto: string;
  acompanha: BlocoAcompanha | null;
} {
  const achado = PADRAO_BLOCO.exec(texto);
  if (achado === null) return { texto, acompanha: null };

  const limpo = (
    texto.slice(0, achado.index) + texto.slice(achado.index + achado[0].length)
  ).trim();

  let bruto: unknown;
  try {
    bruto = JSON.parse(achado[1]);
  } catch {
    return { texto: limpo, acompanha: null };
  }

  if (typeof bruto !== "object" || bruto === null || Array.isArray(bruto)) {
    return { texto: limpo, acompanha: null };
  }

  const registro = bruto as Record<string, unknown>;
  const jobId = textoNaoVazio(registro.jobId);
  if (jobId === null || !PADRAO_UUID.test(jobId)) {
    return { texto: limpo, acompanha: null };
  }

  return { texto: limpo, acompanha: { jobId, titulo: textoNaoVazio(registro.titulo) } };
}
