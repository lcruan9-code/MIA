import { AcompanhaMigracao } from "@/components/AcompanhaMigracao";
import { Avatar } from "@/components/Avatar";
import { CartoesOpcao } from "@/components/CartoesOpcao";
import { ComboLocalidade } from "@/components/ComboLocalidade";
import { RenderBloco } from "@/components/blocos/RenderBloco";
import { parseAcompanha } from "@/lib/parseAcompanha";
import { parseLocalidade } from "@/lib/parseLocalidade";
import { parseOpcoes } from "@/lib/parseOpcoes";
import { parseResposta } from "@/lib/parseResposta";

type Props = {
  texto: string;
  /** Última mensagem da MIA: só ela aceita clique nos cartões. */
  ativa: boolean;
  idsEscolhidos: string[];
  onResponder: (texto: string | null, ids: string[]) => void;
  agenteUrl: string;
};

export function MensagemMia({
  texto,
  ativa,
  idsEscolhidos,
  onResponder,
  agenteUrl,
}: Props) {
  const semOpcoes = parseOpcoes(texto);
  const semAcompanha = parseAcompanha(semOpcoes.texto);
  const semLocal = parseLocalidade(semAcompanha.texto);
  const blocos = parseResposta(semLocal.texto);

  return (
    <div className="linha-mia">
      <Avatar />
      <div className="balao mia">
        {blocos.map((bloco, i) => (
          <RenderBloco key={i} bloco={bloco} />
        ))}

        {semAcompanha.acompanha && (
          <AcompanhaMigracao
            jobId={semAcompanha.acompanha.jobId}
            titulo={semAcompanha.acompanha.titulo}
            agenteUrl={agenteUrl}
          />
        )}

        {semLocal.localidade && (
          <ComboLocalidade
            bloco={semLocal.localidade}
            ativa={ativa}
            /* O proprio texto confirmado e' guardado como id da escolha:
               nao ha catalogo de ids aqui, a resposta E' a identificacao. */
            escolhido={idsEscolhidos[0] ?? null}
            onResponder={(resposta) => onResponder(resposta, [resposta])}
          />
        )}

        {semOpcoes.opcoes && (
          <CartoesOpcao
            bloco={semOpcoes.opcoes}
            ativa={ativa}
            idsEscolhidos={idsEscolhidos}
            onResponder={onResponder}
          />
        )}
      </div>
    </div>
  );
}
