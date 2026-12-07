"use client";

import { useEffect, useState } from "react";
import type { StatusMigracao } from "@/lib/tipos";

const INTERVALO_MS = 10_000;
/** Depois disso, para de consultar. Job inexistente devolveria INDISPONIVEL
 *  para sempre, e um cartao consultando eternamente e' vazamento silencioso. */
const MAX_FALHAS_SEGUIDAS = 6;

type Props = {
  jobId: string;
  titulo: string | null;
  /** Base do agente (mesma que o chat ja usa para /chat e /upload). */
  agenteUrl: string;
};

function porcentagem(s: StatusMigracao): number | null {
  if (s.progresso === null || s.total === null || s.total <= 0) return null;
  return Math.min(100, Math.round((s.progresso / s.total) * 100));
}

function legenda(s: StatusMigracao): string {
  if (s.status === "INDISPONIVEL") {
    return s.detalhe ?? "nao consegui falar com o motor";
  }
  if (s.posicaoFila !== null && s.posicaoFila > 0) {
    return `na fila, posicao ${s.posicaoFila}`;
  }
  if (s.ultimoPasso) return s.ultimoPasso;
  return s.status.toLowerCase();
}

/**
 * Cartao que acompanha uma migracao ate o fim e entrega o download.
 *
 * Consulta o agente a cada 10s em vez de perguntar ao modelo: o usuario esta
 * em free tier e gastar uma rodada de LLM por checagem seria desperdicio. Para
 * de consultar sozinho quando o job atinge estado terminal.
 */
export function AcompanhaMigracao({ jobId, titulo, agenteUrl }: Props) {
  const [status, setStatus] = useState<StatusMigracao | null>(null);
  const [falha, setFalha] = useState<string | null>(null);
  const [desistiu, setDesistiu] = useState(false);

  useEffect(() => {
    let vivo = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let falhasSeguidas = 0;
    const controlador = new AbortController();

    async function consultar(): Promise<void> {
      try {
        const r = await fetch(`${agenteUrl}/status/${jobId}`, {
          cache: "no-store",
          signal: controlador.signal,
        });
        if (!r.ok) throw new Error(`o agente respondeu ${r.status}`);
        const dados: StatusMigracao = await r.json();
        if (!vivo) return;
        setStatus(dados);
        setFalha(null);
        // Estado terminal: nao ha mais o que vigiar.
        if (dados.terminou) return;
        // O motor respondeu, mas nao sabe desse job (id errado, job expirado).
        // Sem este contador, o cartao consultaria para sempre.
        falhasSeguidas = dados.status === "INDISPONIVEL" ? falhasSeguidas + 1 : 0;
        if (falhasSeguidas >= MAX_FALHAS_SEGUIDAS) {
          setDesistiu(true);
          return;
        }
      } catch (e) {
        if (!vivo) return;
        if (e instanceof DOMException && e.name === "AbortError") return;
        setFalha(e instanceof Error ? e.message : String(e));
        falhasSeguidas += 1;
        if (falhasSeguidas >= MAX_FALHAS_SEGUIDAS) {
          setDesistiu(true);
          return;
        }
      }
      // Reagenda apos a resposta, nao em intervalo fixo: evita empilhar
      // consultas quando o motor demora a responder.
      if (vivo) timer = setTimeout(consultar, INTERVALO_MS);
    }

    consultar();

    return () => {
      vivo = false;
      controlador.abort();
      if (timer) clearTimeout(timer);
    };
  }, [jobId, agenteUrl]);

  // Tres estados, nao dois. "CONCLUIDO" com uma entidade inteira descartada
  // nao pode pintar de verde: foi assim que 10 contas a receber sumiram sem
  // ninguem notar em 2026-08-27.
  const comPerdas = status?.concluidoComPerdas === true;
  const concluida = status?.terminou === true && status.sucesso;
  const falhou = status?.terminou === true && !status.sucesso && !comPerdas;
  const baixavel = concluida || comPerdas;
  const pct = status ? porcentagem(status) : null;

  return (
    <div
      className={`acompanha ${
        concluida ? "ok" : comPerdas ? "perdas" : falhou ? "erro" : "andando"
      }`}
    >
      <div className="acompanha-topo">
        <span className="acompanha-icone" aria-hidden="true">
          {concluida ? "✓" : comPerdas ? "!" : falhou ? "×" : <span className="girando" />}
        </span>
        <span className="acompanha-titulo">
          {concluida
            ? "Migração concluída"
            : comPerdas
              ? "Migração concluída, mas com perdas"
              : falhou
              ? `Migração ${status.status.toLowerCase()}`
              : "Migração em andamento"}
          {titulo && <span className="acompanha-sub"> · {titulo}</span>}
        </span>
      </div>

      {!status && !falha && <div className="acompanha-legenda">consultando o motor…</div>}

      {status && !status.terminou && (
        <>
          {pct !== null && (
            <div
              className="acompanha-barra"
              role="progressbar"
              aria-valuenow={pct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="acompanha-barra-cheia" style={{ width: `${pct}%` }} />
            </div>
          )}
          <div className="acompanha-legenda">
            {legenda(status)}
            {pct !== null && ` · ${pct}%`}
          </div>
        </>
      )}

      {falha && !desistiu && (
        <div className="acompanha-legenda alerta">
          Não consegui consultar agora ({falha}). Tento de novo em 10s.
        </div>
      )}

      {desistiu && (
        <div className="acompanha-legenda alerta">
          Parei de acompanhar — o motor não reconheceu esse job depois de
          várias tentativas. Me pergunte pelo status que eu consulto direto.
        </div>
      )}

      {comPerdas && (
        <ul className="acompanha-perdas">
          {(status.alertas ?? []).map((motivo) => (
            <li key={motivo}>{motivo}</li>
          ))}
        </ul>
      )}

      {baixavel && (
        <>
          <div className="acompanha-legenda">
            O arquivo .sql está pronto
            {typeof status?.totalInserido === "number"
              ? ` — ${status.totalInserido} registro(s) inseridos.`
              : "."}
          </div>
          <a className="acompanha-baixar" href={`${agenteUrl}/download/${jobId}`} download>
            ⬇ Baixar arquivo .sql
          </a>
        </>
      )}

      {falhou && (
        <div className="acompanha-legenda">
          {legenda(status)}
          <br />
          Me pergunte o que aconteceu que eu consulto o log do motor.
        </div>
      )}
    </div>
  );
}
