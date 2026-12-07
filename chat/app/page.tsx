"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { BalaoFalha } from "@/components/BalaoFalha";
import { BalaoUsuario } from "@/components/BalaoUsuario";
import { Cabecalho, type Saude } from "@/components/Cabecalho";
import { Composicao } from "@/components/Composicao";
import { MensagemMia } from "@/components/MensagemMia";
import { Trilha, type PassoTrilha } from "@/components/Trilha";

const MIA_URL = process.env.NEXT_PUBLIC_MIA_URL || "http://127.0.0.1:8090";

type Papel = "usuario" | "mia" | "falha";

type Mensagem = {
  papel: Papel;
  texto: string;
};

const SUGESTOES = [
  "Como está a fila de migrações agora?",
  "Quais sistemas você já conhece?",
  "O que você consegue fazer?",
];

export default function Pagina() {
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [entrada, setEntrada] = useState("");
  const [ocupada, setOcupada] = useState(false);
  const [trilha, setTrilha] = useState<PassoTrilha[]>([]);
  const [saude, setSaude] = useState<Saude | null>(null);
  const [semContato, setSemContato] = useState(false);
  const [arquivoSelecionado, setArquivoSelecionado] = useState<File | null>(null);
  /** índice da mensagem da MIA → ids das opções que o usuário escolheu nela */
  const [escolhas, setEscolhas] = useState<Record<number, string[]>>({});

  const fimRef = useRef<HTMLDivElement>(null);
  const entradaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    fimRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [mensagens, trilha]);

  const conferirSaude = useCallback(async () => {
    try {
      const r = await fetch(`${MIA_URL}/health`, { cache: "no-store" });
      if (!r.ok) throw new Error(String(r.status));
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setSaude(await r.json());
      setSemContato(false);
    } catch {
      setSaude(null);
      setSemContato(true);
    }
  }, []);

  useEffect(() => {
    conferirSaude();
    const id = setInterval(conferirSaude, 15000);
    return () => clearInterval(id);
  }, [conferirSaude]);

  const limparArquivo = useCallback(() => {
    setArquivoSelecionado(null);
  }, []);

  async function enviar(texto: string) {
    const pergunta = texto.trim();
    if (!pergunta && !arquivoSelecionado) return;
    if (ocupada) return;

    const historico = mensagens
      .filter((m) => m.papel !== "falha")
      .map((m) => ({
        role: m.papel === "usuario" ? "user" : "assistant",
        content: m.texto,
      }));

    // Se tem arquivo, faz upload primeiro
    let jobIdDoUpload: string | null = null;
    if (arquivoSelecionado) {
      setTrilha([{ rotulo: "enviando arquivo para o motor...", concluido: false }]);
      try {
        const formData = new FormData();
        formData.append("arquivo", arquivoSelecionado);
        formData.append("sistema", "syspdv"); // padrao, depois pode vir de input
        formData.append("regime", "SIMPLES");

        const r = await fetch(`${MIA_URL}/upload`, {
          method: "POST",
          body: formData,
        });
        const resultado = await r.json();
        if (!r.ok || resultado.erro) {
          throw new Error(resultado.detalhe || resultado.erro || `Falha no upload: ${r.status}`);
        }
        jobIdDoUpload = resultado.jobId;
        setTrilha((atual) => atual.map((p) => ({ ...p, concluido: true })));
      } catch (e) {
        const detalhe = e instanceof Error ? e.message : String(e);
        setMensagens((atual) => [
          ...atual,
          { papel: "falha", texto: `Falha no upload: ${detalhe}` },
        ]);
        setTrilha([]);
        limparArquivo();
        setOcupada(false);
        return;
      }
    }

    // Monta a mensagem do usuario (inclui job_id se houve upload)
    const textoUsuario = jobIdDoUpload
      ? `${pergunta}\n\n[arquivo enviado — job_id: ${jobIdDoUpload}]`
      : pergunta;

    setMensagens((atual) => [...atual, { papel: "usuario", texto: textoUsuario }]);
    setEntrada("");
    limparArquivo();
    setOcupada(true);
    setTrilha([]);

    try {
      const resposta = await fetch(`${MIA_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mensagem: textoUsuario, historico }),
      });

      if (!resposta.ok || !resposta.body) {
        throw new Error(`A MIA respondeu ${resposta.status}`);
      }

      const leitor = resposta.body.getReader();
      const decodificador = new TextDecoder();
      let sobra = "";

      for (;;) {
        const { done, value } = await leitor.read();
        if (done) break;
        sobra += decodificador.decode(value, { stream: true });

        const partes = sobra.split("\n\n");
        sobra = partes.pop() ?? "";

        for (const parte of partes) {
          const linha = parte.trim();
          if (!linha.startsWith("data:")) continue;

          let evento: Record<string, unknown>;
          try {
            evento = JSON.parse(linha.slice(5).trim());
          } catch {
            continue;
          }

          if (evento.tipo === "ferramenta") {
            const rotulo = String(evento.rotulo ?? evento.nome ?? "consultando");
            setTrilha((atual) => [...atual, { rotulo, concluido: false }]);
          } else if (evento.tipo === "ferramenta_ok") {
            setTrilha((atual) => {
              const copia = [...atual];
              for (let i = copia.length - 1; i >= 0; i--) {
                if (!copia[i].concluido) {
                  copia[i] = { ...copia[i], concluido: true };
                  break;
                }
              }
              return copia;
            });
          } else if (evento.tipo === "resposta") {
            setMensagens((atual) => [
              ...atual,
              { papel: "mia", texto: String(evento.texto ?? "") },
            ]);
            setTrilha([]);
          } else if (evento.tipo === "erro") {
            setMensagens((atual) => [
              ...atual,
              { papel: "falha", texto: String(evento.texto ?? "Erro desconhecido.") },
            ]);
            setTrilha([]);
          }
        }
      }
    } catch (e) {
      const detalhe = e instanceof Error ? e.message : String(e);
      setMensagens((atual) => [
        ...atual,
        {
          papel: "falha",
          texto:
            `Não consegui falar com a MIA (${detalhe}). ` +
            `Confira se o serviço está rodando em ${MIA_URL} — o INICIAR_MIA.bat sobe tudo.`,
        },
      ]);
      setTrilha([]);
    } finally {
      setOcupada(false);
      conferirSaude();
    }
  }

  const bloqueada = semContato || (saude !== null && !saude.modelo_configurado);

  const ultimaMia = mensagens.reduce(
    (achado, m, i) => (m.papel === "mia" ? i : achado),
    -1,
  );

  /** Clique num cartão. `texto` nulo = a opção "eu digito", que só devolve o foco. */
  function responderCartao(indice: number, texto: string | null, ids: string[]) {
    setEscolhas((atual) => ({ ...atual, [indice]: ids }));
    if (texto === null) {
      entradaRef.current?.focus();
      return;
    }
    enviar(texto);
  }

  return (
    <div className="tela">
      <Cabecalho semContato={semContato} saude={saude} />

      {semContato && (
        <div className="aviso">
          O serviço da MIA não respondeu em <strong>{MIA_URL}</strong>. Rode o{" "}
          <strong>INICIAR_MIA.bat</strong> e aguarde alguns segundos.
        </div>
      )}
      {saude && !saude.modelo_configurado && (
        <div className="aviso">
          Falta configurar a chave do modelo. Copie <strong>agent/.env.example</strong> para{" "}
          <strong>agent/.env</strong>, cole sua chave em <strong>MIA_LLM_API_KEY</strong> e
          reinicie a MIA.
        </div>
      )}
      {saude && saude.motor_disponivel === false && (
        <div className="aviso">
          O motor de migração (worker-java) está parado. Eu ainda converso, mas não consigo
          consultar fila nem status até ele subir.
        </div>
      )}

      <main className="conversa">
        {mensagens.length === 0 && trilha.length === 0 && (
          <div className="vazio">
            <h2>Oi, eu sou a MIA.</h2>
            <p>
              Eu acompanho as migrações de dados e consulto o que já sabemos sobre cada ERP
              de origem. Trabalho só com schema, contagens e anotações — nunca com dados de
              clientes.
            </p>
            <div className="sugestoes">
              {SUGESTOES.map((s) => (
                <button
                  key={s}
                  className="sugestao"
                  onClick={() => enviar(s)}
                  disabled={bloqueada}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {mensagens.map((m, i) => {
          if (m.papel === "usuario") return <BalaoUsuario key={i} texto={m.texto} />;
          if (m.papel === "falha") return <BalaoFalha key={i} texto={m.texto} />;
          return (
            <MensagemMia
              key={i}
              texto={m.texto}
              ativa={i === ultimaMia && !ocupada}
              idsEscolhidos={escolhas[i] ?? []}
              onResponder={(texto, ids) => responderCartao(i, texto, ids)}
              agenteUrl={MIA_URL}
            />
          );
        })}

        {(ocupada || trilha.length > 0) && <Trilha passos={trilha} />}

        <div ref={fimRef} />
      </main>

      <Composicao
        ref={entradaRef}
        entrada={entrada}
        onEntrada={setEntrada}
        onEnviar={() => enviar(entrada)}
        arquivo={arquivoSelecionado}
        onArquivo={setArquivoSelecionado}
        ocupada={ocupada}
        bloqueada={bloqueada}
      />
    </div>
  );
}
