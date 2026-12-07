import type { Bloco, MarcaInline, Tom } from "@/lib/tipos";

/** Captura `**negrito**` ou `` `codigo` ``, o que vier primeiro. */
const PADRAO_INLINE = /\*\*[^*]+\*\*|`[^`]+`/g;

/**
 * Quebra uma linha em partes com marcação. É o que faz os `**` sumirem da tela:
 * a MIA emite markdown e o front nunca mostra o caractere de marcação, só o efeito.
 */
export function parseInline(texto: string): MarcaInline[] {
  const partes: MarcaInline[] = [];
  let ultimo = 0;

  for (const achado of texto.matchAll(PADRAO_INLINE)) {
    const inicio = achado.index ?? 0;
    if (inicio > ultimo) {
      partes.push({ tipo: "texto", valor: texto.slice(ultimo, inicio) });
    }
    const bruto = achado[0];
    if (bruto.startsWith("**")) {
      partes.push({ tipo: "negrito", valor: bruto.slice(2, -2) });
    } else {
      partes.push({ tipo: "codigo", valor: bruto.slice(1, -1) });
    }
    ultimo = inicio + bruto.length;
  }

  if (ultimo < texto.length) {
    partes.push({ tipo: "texto", valor: texto.slice(ultimo) });
  }

  return partes.length > 0 ? partes : [{ tipo: "texto", valor: "" }];
}

const PADRAO_TITULO = /^(#{2,3})\s+(.*)$/;
const PADRAO_SEPARADOR = /^\s*---+\s*$/;
const PADRAO_ITEM_LISTA = /^\s*[-*]\s+(.*)$/;
const PADRAO_ITEM_ORDENADO = /^\s*\d+[.)]\s+(.*)$/;
const PADRAO_LINHA_TABELA = /^\s*\|.*\|\s*$/;
/** Linha de separação da tabela markdown: só pipes, hifens, dois-pontos e espaço. */
const PADRAO_SEPARADOR_TABELA = /^\s*\|[\s:|-]+\|\s*$/;
const PADRAO_CERCA = /^\s*```\s*([A-Za-z0-9_+-]*)\s*$/;

/** Emoji no começo da linha vira caixa de destaque com o tom correspondente. */
const PREFIXOS_TOM: ReadonlyArray<readonly [string, Tom]> = [
  ["✅", "ok"],
  ["⚠️", "alerta"],
  ["⚠", "alerta"],
  ["❌", "erro"],
];

function celulas(linha: string): string[] {
  return linha
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

/**
 * Converte o markdown que a MIA emite numa árvore de blocos tipados.
 * Cobre só o que ela realmente usa — não é um parser de markdown completo.
 */
export function parseResposta(texto: string): Bloco[] {
  const linhas = texto.split("\n");
  const blocos: Bloco[] = [];
  let paragrafo: string[] = [];
  let itensLista: MarcaInline[][] = [];
  let listaOrdenada = false;

  function fecharParagrafo(): void {
    if (paragrafo.length === 0) return;
    const juntas = paragrafo.join(" ").trim();
    paragrafo = [];
    if (juntas === "") return;

    for (const [prefixo, tom] of PREFIXOS_TOM) {
      if (juntas.startsWith(prefixo)) {
        blocos.push({
          tipo: "destaque",
          tom,
          partes: parseInline(juntas.slice(prefixo.length).trim()),
        });
        return;
      }
    }
    blocos.push({ tipo: "paragrafo", partes: parseInline(juntas) });
  }

  function fecharLista(): void {
    if (itensLista.length === 0) return;
    blocos.push({ tipo: "lista", ordenada: listaOrdenada, itens: itensLista });
    itensLista = [];
  }

  function fecharTudo(): void {
    fecharParagrafo();
    fecharLista();
  }

  for (let i = 0; i < linhas.length; i++) {
    const linha = linhas[i];

    const cerca = PADRAO_CERCA.exec(linha);
    if (cerca) {
      fecharTudo();
      const linguagem = cerca[1] !== "" ? cerca[1] : null;
      const corpo: string[] = [];
      i++;
      while (i < linhas.length && !PADRAO_CERCA.test(linhas[i])) {
        corpo.push(linhas[i]);
        i++;
      }
      blocos.push({ tipo: "codigo", linguagem, conteudo: corpo.join("\n") });
      continue;
    }

    if (linha.trim() === "") {
      fecharTudo();
      continue;
    }

    if (PADRAO_SEPARADOR.test(linha)) {
      fecharTudo();
      blocos.push({ tipo: "separador" });
      continue;
    }

    const titulo = PADRAO_TITULO.exec(linha);
    if (titulo) {
      fecharTudo();
      blocos.push({
        tipo: "titulo",
        nivel: titulo[1].length === 2 ? 2 : 3,
        texto: titulo[2].trim(),
      });
      continue;
    }

    // Tabela: a linha atual e a próxima precisam formar cabeçalho + separador.
    if (
      PADRAO_LINHA_TABELA.test(linha) &&
      i + 1 < linhas.length &&
      PADRAO_SEPARADOR_TABELA.test(linhas[i + 1])
    ) {
      fecharTudo();
      const cabecalho = celulas(linha);
      i += 2;
      const corpo: string[][] = [];
      while (i < linhas.length && PADRAO_LINHA_TABELA.test(linhas[i])) {
        corpo.push(celulas(linhas[i]));
        i++;
      }
      i--;
      blocos.push({ tipo: "tabela", cabecalho, linhas: corpo });
      continue;
    }

    const ordenado = PADRAO_ITEM_ORDENADO.exec(linha);
    if (ordenado) {
      fecharParagrafo();
      if (itensLista.length > 0 && !listaOrdenada) fecharLista();
      listaOrdenada = true;
      itensLista.push(parseInline(ordenado[1].trim()));
      continue;
    }

    const item = PADRAO_ITEM_LISTA.exec(linha);
    if (item) {
      fecharParagrafo();
      if (itensLista.length > 0 && listaOrdenada) fecharLista();
      listaOrdenada = false;
      itensLista.push(parseInline(item[1].trim()));
      continue;
    }

    fecharLista();
    paragrafo.push(linha.trim());
  }

  fecharTudo();
  return blocos;
}
