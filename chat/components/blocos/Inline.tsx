import type { MarcaInline } from "@/lib/tipos";

type Props = {
  partes: MarcaInline[];
};

export function Inline({ partes }: Props) {
  return (
    <>
      {partes.map((parte, i) => {
        if (parte.tipo === "negrito") return <strong key={i}>{parte.valor}</strong>;
        if (parte.tipo === "codigo") return <code key={i} className="cod-inline">{parte.valor}</code>;
        return <span key={i}>{parte.valor}</span>;
      })}
    </>
  );
}
