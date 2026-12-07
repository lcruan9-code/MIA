import type { BlocoLocalidade } from "@/lib/tipos";

/** Bloco que a MIA emite quando precisa de cidade/UF do destino. */
const PADRAO_BLOCO = /```mia-localidade\s*\n([\s\S]*?)\n?```/;

const UF = /^[A-Za-z]{2}$/;

function textoNaoVazio(valor: unknown): string | null {
  return typeof valor === "string" && valor.trim() !== "" ? valor.trim() : null;
}

/**
 * Separa o bloco de localidade do texto da resposta.
 *
 * Mesma politica dos outros parsers: bloco invalido some em silencio em vez de
 * virar erro na tela. Sem o combobox o usuario ainda consegue responder
 * digitando, como fazia antes — degrada, nao quebra.
 */
export function parseLocalidade(texto: string): {
  texto: string;
  localidade: BlocoLocalidade | null;
} {
  const achado = PADRAO_BLOCO.exec(texto);
  if (achado === null) return { texto, localidade: null };

  const limpo = (
    texto.slice(0, achado.index) + texto.slice(achado.index + achado[0].length)
  ).trim();

  let bruto: unknown;
  try {
    bruto = JSON.parse(achado[1]);
  } catch {
    return { texto: limpo, localidade: null };
  }
  if (typeof bruto !== "object" || bruto === null) {
    return { texto: limpo, localidade: null };
  }

  const dados = bruto as Record<string, unknown>;
  const pergunta = textoNaoVazio(dados.pergunta);
  if (pergunta === null) return { texto: limpo, localidade: null };

  const uf = textoNaoVazio(dados.uf_sugerida);
  return {
    texto: limpo,
    localidade: {
      pergunta,
      // UF fora do formato de 2 letras nao pre-seleciona nada, em vez de
      // deixar o <select> num estado que nao existe na lista.
      ufSugerida: uf !== null && UF.test(uf) ? uf.toUpperCase() : null,
      cidadeSugerida: textoNaoVazio(dados.cidade_sugerida),
    },
  };
}
