import { Avatar } from "@/components/Avatar";

export type Saude = {
  modelo_configurado: boolean;
  modelo: string;
  motor_disponivel: boolean;
  motor_detalhe: string | null;
  sistemas_no_caderno: number;
};

type Props = {
  semContato: boolean;
  saude: Saude | null;
};

export function Cabecalho({ semContato, saude }: Props) {
  return (
    <header className="cabecalho">
      <Avatar tamanho="grande" />
      <div>
        <div className="marca-mia">MIA</div>
        <div className="subtitulo">Migração Inteligente Adaptativa · LC Sistemas</div>
      </div>
      <div className="saude">
        <span className="pilula">
          <span className={`ponto ${semContato ? "off" : "on"}`} />
          {semContato ? "MIA offline" : "MIA no ar"}
        </span>
        {saude && (
          <>
            <span className="pilula">
              <span className={`ponto ${saude.motor_disponivel ? "on" : "off"}`} />
              {saude.motor_disponivel ? "motor conectado" : "motor parado"}
            </span>
            <span className="pilula" title={saude.modelo}>
              caderno: {saude.sistemas_no_caderno} sistema(s)
            </span>
          </>
        )}
      </div>
    </header>
  );
}
