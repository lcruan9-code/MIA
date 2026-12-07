type Props = {
  texto: string;
};

export function BalaoFalha({ texto }: Props) {
  return <div className="balao falha">{texto}</div>;
}
