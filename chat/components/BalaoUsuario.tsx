type Props = {
  texto: string;
};

export function BalaoUsuario({ texto }: Props) {
  return <div className="balao usuario">{texto}</div>;
}
