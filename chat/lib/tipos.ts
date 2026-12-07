export type Tom = "ok" | "alerta" | "erro" | "neutro";

export type MarcaInline =
  | { tipo: "texto"; valor: string }
  | { tipo: "negrito"; valor: string }
  | { tipo: "codigo"; valor: string };

export type Bloco =
  | { tipo: "titulo"; nivel: 2 | 3; texto: string }
  | { tipo: "paragrafo"; partes: MarcaInline[] }
  | { tipo: "lista"; ordenada: boolean; itens: MarcaInline[][] }
  | { tipo: "tabela"; cabecalho: string[]; linhas: string[][] }
  | { tipo: "codigo"; linguagem: string | null; conteudo: string }
  | { tipo: "separador" }
  | { tipo: "destaque"; tom: Tom; partes: MarcaInline[] };

export type Opcao = {
  id: string;
  titulo: string;
  descricao: string | null;
  tom: Tom;
  /** Texto enviado ao clicar. `null` devolve o foco ao campo de digitação. */
  envia: string | null;
};

export type BlocoOpcoes = {
  pergunta: string;
  multipla: boolean;
  opcoes: Opcao[];
};

/**
 * Bloco de escolha de LOCALIDADE (UF + cidade), renderizado como combobox.
 *
 * Cartao nao serve aqui: Sao Paulo tem 645 municipios e o Para tem 144. A MIA
 * mandava tres cartoes ("Belem", "Ananindeua", "Outra cidade") e o usuario
 * caia no "outra" e digitava — que e' exatamente o que a regra de lista fechada
 * quer evitar, porque "Sao Paulo" e "S. Paulo" nao resolvem para o mesmo id.
 * O par de <select> e' o mesmo do portal do worker.
 *
 * A lista NAO vem no bloco: o front busca em /localidades/*. Mandar 645 cidades
 * dentro da resposta do modelo seria pagar a mesma lista em token toda vez.
 */
export type BlocoLocalidade = {
  pergunta: string;
  ufSugerida: string | null;
  cidadeSugerida: string | null;
};

export type Estado = { uf: string; nome: string; iduf: string };

export type Cidade = { id_cidade: string; nome: string; codigo_ibge: string };

/** Bloco que manda o chat vigiar uma migracao ate ela terminar. */
export type BlocoAcompanha = {
  jobId: string;
  titulo: string | null;
};

/** O que `GET /status/{jobId}` do agente devolve. */
export type StatusMigracao = {
  jobId: string;
  status: string;
  terminou: boolean;
  /** Terminou E nao perdeu nenhuma entidade. Nao e' so' status === CONCLUIDO. */
  sucesso: boolean;
  /**
   * Terminou, mas alguma entidade leu registros e inseriu zero.
   *
   * O worker chama isso de CONCLUIDO porque nenhum step deu erro. Para quem
   * pediu a migracao nao e' sucesso: em 2026-08-27 uma migracao do LC Web foi
   * dada por boa com 10 contas a receber descartadas em silencio.
   */
  concluidoComPerdas?: boolean;
  alertas?: string[];
  totalInserido?: number | null;
  progresso: number | null;
  total: number | null;
  posicaoFila: number | null;
  etaSegundos: number | null;
  ultimoPasso: string | null;
  detalhe?: string;
};
