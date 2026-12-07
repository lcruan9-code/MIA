"use client";

import type { Ref } from "react";

import { EXTENSOES_ACEITAS } from "@/lib/extensoes";

type Props = {
  ref?: Ref<HTMLTextAreaElement>;
  entrada: string;
  onEntrada: (valor: string) => void;
  onEnviar: () => void;
  arquivo: File | null;
  onArquivo: (arquivo: File | null) => void;
  ocupada: boolean;
  bloqueada: boolean;
};

export function Composicao({
  ref,
  entrada,
  onEntrada,
  onEnviar,
  arquivo,
  onArquivo,
  ocupada,
  bloqueada,
}: Props) {
  return (
    <footer className="composicao">
      <div className="anexo-wrapper">
        {arquivo && (
          <span className="arquivo-anexado">
            📎 {arquivo.name} ({(arquivo.size / 1024 / 1024).toFixed(1)} MB)
            <button type="button" onClick={() => onArquivo(null)} aria-label="Remover arquivo">
              ×
            </button>
          </span>
        )}
        <label className="btn-anexar" htmlFor="input-arquivo">
          <span>📎</span>
          {/*
            A `key` muda quando o arquivo é limpo, o que remonta o input e zera
            o `value` dele. Sem isso, escolher o MESMO arquivo depois de enviar
            não dispara `onChange` e o anexo some sem o usuário entender.
          */}
          <input
            key={arquivo === null ? "vazio" : arquivo.name}
            id="input-arquivo"
            type="file"
            accept={EXTENSOES_ACEITAS}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onArquivo(f);
            }}
            style={{ display: "none" }}
            disabled={ocupada || bloqueada}
          />
        </label>
      </div>
      <textarea
        ref={ref}
        rows={1}
        value={entrada}
        placeholder={bloqueada ? "MIA indisponível" : "Pergunte alguma coisa…"}
        disabled={bloqueada}
        onChange={(e) => onEntrada(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            onEnviar();
          }
        }}
      />
      <button
        className="enviar"
        onClick={onEnviar}
        disabled={ocupada || bloqueada || (!entrada.trim() && !arquivo)}
      >
        {ocupada ? "…" : "Enviar"}
      </button>
    </footer>
  );
}
