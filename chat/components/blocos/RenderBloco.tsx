import { Inline } from "@/components/blocos/Inline";
import { Tabela } from "@/components/blocos/Tabela";
import type { Bloco } from "@/lib/tipos";

const ICONE_TOM: Record<string, string> = {
  ok: "✓",
  alerta: "!",
  erro: "×",
  neutro: "•",
};

type Props = {
  bloco: Bloco;
};

export function RenderBloco({ bloco }: Props) {
  switch (bloco.tipo) {
    case "titulo":
      return bloco.nivel === 2 ? (
        <h2 className="bl-titulo n2">{bloco.texto}</h2>
      ) : (
        <h3 className="bl-titulo n3">{bloco.texto}</h3>
      );

    case "paragrafo":
      return (
        <p className="bl-paragrafo">
          <Inline partes={bloco.partes} />
        </p>
      );

    case "lista":
      return bloco.ordenada ? (
        <ol className="bl-lista">
          {bloco.itens.map((item, i) => (
            <li key={i}>
              <Inline partes={item} />
            </li>
          ))}
        </ol>
      ) : (
        <ul className="bl-lista">
          {bloco.itens.map((item, i) => (
            <li key={i}>
              <Inline partes={item} />
            </li>
          ))}
        </ul>
      );

    case "tabela":
      return <Tabela cabecalho={bloco.cabecalho} linhas={bloco.linhas} />;

    case "codigo":
      return (
        <pre className="bl-codigo">
          <code>{bloco.conteudo}</code>
        </pre>
      );

    case "separador":
      return <hr className="bl-separador" />;

    case "destaque":
      return (
        <div className={`bl-destaque ${bloco.tom}`}>
          <span className="bl-destaque-icone" aria-hidden="true">
            {ICONE_TOM[bloco.tom]}
          </span>
          <span>
            <Inline partes={bloco.partes} />
          </span>
        </div>
      );
  }
}
