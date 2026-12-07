/**
 * Extensoes que o chat aceita no seletor de arquivo.
 *
 * Espelha `EXTENSOES_BANCO + EXTENSOES_PLANILHA` do agent (agent/app/uploads.py),
 * que por sua vez espelha `accitaExtensoes()` do portal. As tres listas precisam
 * andar juntas: em 2026-08-27 o chat filtrava so' `.fdb,.fbk,.xlsx,.xls`, entao
 * um `.backup` de PostgreSQL — sistema JA mapeado no worker — nem aparecia no
 * dialogo do Windows, e forcar "Todos os arquivos" so' trocava o silencio por
 * "`.backup` nao e' suportado" vindo do agent.
 */
export const EXTENSOES_ACEITAS = [
  // Firebird
  ".fdb", ".fbk", ".gdb",
  // SQL Server
  ".bak", ".mdf", ".ldf",
  // PostgreSQL
  ".backup", ".dump",
  // dump SQL puro (MySQL/STI3/Supermarket) e o .zip do Digisat
  ".sql", ".zip",
  // planilha
  ".xlsx", ".xls",
  // ficha/print de um registro real — a MIA usa os VALORES daqui para provar
  // qual coluna da origem e' qual, quando o nome da coluna nao diz nada.
  ".pdf", ".png", ".jpg", ".jpeg", ".webp",
].join(",");
