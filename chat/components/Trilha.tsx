export type PassoTrilha = {
  rotulo: string;
  concluido: boolean;
};

type Props = {
  passos: PassoTrilha[];
};

export function Trilha({ passos }: Props) {
  return (
    <div className="trilha">
      {passos.map((passo, i) => (
        <div className="trilha-item" key={i}>
          {passo.concluido ? <span className="check">✓</span> : <span className="girando" />}
          <span>{passo.rotulo}</span>
        </div>
      ))}
      {passos.every((p) => p.concluido) && (
        <div className="trilha-item">
          <span className="girando" />
          <span>pensando…</span>
        </div>
      )}
    </div>
  );
}
