"use client";

import { useEffect, useState } from "react";
import type { BlocoLocalidade, Cidade, Estado } from "@/lib/tipos";

const MIA_URL = process.env.NEXT_PUBLIC_MIA_URL || "http://127.0.0.1:8090";

type Props = {
  bloco: BlocoLocalidade;
  /** Só a última mensagem da MIA aceita interação; o histórico fica inerte. */
  ativa: boolean;
  /** Preenchido depois que o usuário confirmou — congela o combo na escolha. */
  escolhido: string | null;
  onResponder: (texto: string) => void;
};

/**
 * Par de <select> UF → Cidade, igual ao do portal do worker.
 *
 * Por que não cartão: o Pará tem 144 municípios e São Paulo tem 645. Com
 * cartões a MIA mostrava três e um "Outra cidade — eu digito", e o usuário caía
 * no digitar. Isso derruba a razão de existir da lista fechada: "São Paulo",
 * "S. Paulo" e "SAO PAULO" não resolvem para o mesmo id_cidade.
 *
 * A lista vem de /localidades/* do agente, não da resposta do modelo. São
 * dados que já estão em disco (banco_novo.sql); passá-los pelo modelo seria
 * pagar 645 nomes de cidade em token toda vez que alguém escolhe uma.
 */
export function ComboLocalidade({ bloco, ativa, escolhido, onResponder }: Props) {
  const [estados, setEstados] = useState<Estado[]>([]);
  const [cidades, setCidades] = useState<Cidade[]>([]);
  const [uf, setUf] = useState(bloco.ufSugerida ?? "");
  const [cidade, setCidade] = useState("");
  const [falha, setFalha] = useState<string | null>(null);

  const travado = !ativa || escolhido !== null;

  useEffect(() => {
    let cancelado = false;
    fetch(`${MIA_URL}/localidades/estados`)
      .then((r) => r.json())
      .then((d) => {
        if (!cancelado) setEstados(Array.isArray(d.estados) ? d.estados : []);
      })
      .catch(() => {
        if (!cancelado) setFalha("Não consegui carregar os estados.");
      });
    return () => {
      cancelado = true;
    };
  }, []);

  useEffect(() => {
    if (uf === "") {
      setCidades([]);
      return;
    }
    let cancelado = false;
    // Troca de UF invalida a cidade escolhida: manter "Belém" com UF=SP
    // enviaria um par que não existe.
    setCidade("");
    fetch(`${MIA_URL}/localidades/cidades?uf=${encodeURIComponent(uf)}`)
      .then((r) => r.json())
      .then((d) => {
        if (cancelado) return;
        const lista: Cidade[] = Array.isArray(d.cidades) ? d.cidades : [];
        setCidades(lista);
        const sugerida = lista.find((c) => c.nome === bloco.cidadeSugerida);
        if (sugerida !== undefined) setCidade(sugerida.id_cidade);
      })
      .catch(() => {
        if (!cancelado) setFalha(`Não consegui carregar as cidades de ${uf}.`);
      });
    return () => {
      cancelado = true;
    };
  }, [uf, bloco.cidadeSugerida]);

  function confirmar(): void {
    const escolhida = cidades.find((c) => c.id_cidade === cidade);
    const estado = estados.find((e) => e.uf === uf);
    if (escolhida === undefined || estado === undefined) return;
    // Manda o id junto: a MIA não precisa reconsultar para saber o id_cidade.
    onResponder(
      `Cidade: ${escolhida.nome} (id_cidade ${escolhida.id_cidade}), ` +
        `UF: ${estado.uf} (iduf ${estado.iduf})`,
    );
  }

  if (falha !== null) {
    return (
      <div className="combo-local">
        <div className="cartoes-pergunta">{bloco.pergunta}</div>
        <p className="combo-falha">{falha} Me diga a cidade e a UF por escrito.</p>
      </div>
    );
  }

  return (
    <div className="combo-local" role="group" aria-label={bloco.pergunta}>
      <div className="cartoes-pergunta">{bloco.pergunta}</div>

      {escolhido !== null ? (
        <p className="combo-escolhido">{escolhido}</p>
      ) : (
        <>
          <div className="combo-linha">
            <label className="combo-campo">
              <span>Estado (UF)</span>
              <select
                value={uf}
                disabled={travado}
                onChange={(e) => setUf(e.target.value)}
              >
                <option value="">Selecione...</option>
                {estados.map((e) => (
                  <option key={e.uf} value={e.uf}>
                    {e.uf} — {e.nome}
                  </option>
                ))}
              </select>
            </label>

            <label className="combo-campo">
              <span>Cidade</span>
              <select
                value={cidade}
                disabled={travado || uf === ""}
                onChange={(e) => setCidade(e.target.value)}
              >
                <option value="">
                  {uf === "" ? "Escolha o estado" : "Selecione..."}
                </option>
                {cidades.map((c) => (
                  <option key={c.id_cidade} value={c.id_cidade}>
                    {c.nome}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <button
            type="button"
            className="cartoes-confirmar"
            disabled={travado || cidade === ""}
            onClick={confirmar}
          >
            Confirmar
          </button>
        </>
      )}
    </div>
  );
}
