"use client";

import { useState } from "react";
import type { BlocoOpcoes, Opcao } from "@/lib/tipos";

const ICONE_TOM: Record<string, string> = {
  ok: "✓",
  alerta: "!",
  erro: "×",
  neutro: "•",
};

type Props = {
  bloco: BlocoOpcoes;
  /** Só a última mensagem da MIA aceita clique; o histórico fica inerte. */
  ativa: boolean;
  /** Vazio enquanto não respondeu. Preenchido, marca a escolha feita. */
  idsEscolhidos: string[];
  /** `texto` nulo significa "não envia nada, devolve o foco ao campo de digitação". */
  onResponder: (texto: string | null, ids: string[]) => void;
};

/** "Quais entidades migrar?" + ["Produtos", "Clientes"] → "Quais entidades migrar: Produtos, Clientes" */
function frasePara(pergunta: string, escolhidas: Opcao[]): string {
  const base = pergunta.replace(/\s*\?\s*$/, "");
  return `${base}: ${escolhidas.map((o) => o.titulo).join(", ")}`;
}

export function CartoesOpcao({ bloco, ativa, idsEscolhidos, onResponder }: Props) {
  const [marcados, setMarcados] = useState<string[]>([]);

  const respondida = idsEscolhidos.length > 0;
  const clicavel = ativa && !respondida;

  function alternar(id: string): void {
    setMarcados((atual) =>
      atual.includes(id) ? atual.filter((x) => x !== id) : [...atual, id],
    );
  }

  function confirmarVarias(): void {
    const escolhidas = bloco.opcoes.filter((o) => marcados.includes(o.id));
    if (escolhidas.length === 0) return;
    onResponder(frasePara(bloco.pergunta, escolhidas), escolhidas.map((o) => o.id));
  }

  function escolherUma(opcao: Opcao): void {
    onResponder(opcao.envia, [opcao.id]);
  }

  return (
    <div className="cartoes" role="group" aria-label={bloco.pergunta}>
      <div className="cartoes-pergunta">{bloco.pergunta}</div>

      <div className="cartoes-grade">
        {bloco.opcoes.map((opcao) => {
          const escolhida = respondida
            ? idsEscolhidos.includes(opcao.id)
            : marcados.includes(opcao.id);

          return (
            <button
              type="button"
              key={opcao.id}
              className={`cartao ${opcao.tom} ${escolhida ? "escolhida" : ""}`}
              disabled={!clicavel}
              aria-pressed={bloco.multipla ? escolhida : undefined}
              onClick={() => (bloco.multipla ? alternar(opcao.id) : escolherUma(opcao))}
            >
              <span className="cartao-icone" aria-hidden="true">
                {ICONE_TOM[opcao.tom]}
              </span>
              <span className="cartao-corpo">
                <span className="cartao-titulo">{opcao.titulo}</span>
                {opcao.descricao !== null && (
                  <span className="cartao-descricao">{opcao.descricao}</span>
                )}
              </span>
            </button>
          );
        })}
      </div>

      {bloco.multipla && clicavel && (
        <button
          type="button"
          className="cartoes-confirmar"
          disabled={marcados.length === 0}
          onClick={confirmarVarias}
        >
          Confirmar {marcados.length > 0 ? `(${marcados.length})` : ""}
        </button>
      )}
    </div>
  );
}
