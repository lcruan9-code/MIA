import { Inline } from "@/components/blocos/Inline";
import { parseInline } from "@/lib/parseResposta";

type Props = {
  cabecalho: string[];
  linhas: string[][];
};

/**
 * Célula que é só um decimal entre 0 e 1 vira chip colorido de confiança.
 * A parte decimal é obrigatória de propósito: sem ela, uma coluna de contagem
 * com valores 0 e 1 viraria chip de score, que é outra coisa.
 */
function classeDeScore(celula: string): string | null {
  const limpa = celula.trim().replace(/^[~≈]\s*/, "");
  if (!/^[01][.,]\d+$/.test(limpa)) return null;
  const valor = Number(limpa.replace(",", "."));
  if (!Number.isFinite(valor) || valor < 0 || valor > 1) return null;
  if (valor >= 0.75) return "score alto";
  if (valor >= 0.5) return "score medio";
  return "score baixo";
}

export function Tabela({ cabecalho, linhas }: Props) {
  return (
    <div className="tabela-rolagem">
      <table className="tabela-mia">
        <thead>
          <tr>
            {cabecalho.map((celula, i) => (
              <th key={i}>
                <Inline partes={parseInline(celula)} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {linhas.map((linha, i) => (
            <tr key={i}>
              {linha.map((celula, j) => {
                const classe = classeDeScore(celula);
                return (
                  <td key={j}>
                    {classe ? (
                      <span className={classe}>{celula}</span>
                    ) : (
                      <Inline partes={parseInline(celula)} />
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
