"use client";

import { useState } from "react";
import { MensagemMia } from "@/components/MensagemMia";

const MAPEAMENTO = `## Mapeamento da planilha

✅ Aceito automático (confiança alta)

| Campo do LC | Coluna da planilha |
|-------------|--------------------|
| \`nome\` | Produto |
| \`codigo\` | Código |

⚠️ Precisa da sua confirmação

| Campo do LC | Coluna sugerida | Score |
|-------------|-----------------|-------|
| \`categoria\` | Categoria Principal | 0.91 |
| \`preco_custo\` | Preço de Custo | 0.66 |
| \`unidade\` | Linha de Produto | 0.56 |
| \`balanca\` | Preço Consumidor Final | 0.42 |

❌ Descartado por score baixo

- \`estoque\` — sem coluna de estoque na planilha
- \`preco_venda\` — nenhuma coluna bateu

---

A coluna **Preço Consumidor Final** parece ser o preço de venda, não o campo \`balanca\`.

\`\`\`mia-opcoes
{
  "pergunta": "Mapeio Preço Consumidor Final para preco_venda?",
  "opcoes": [
    {"id": "sim", "titulo": "Sim, mapear", "descricao": "Preço Consumidor Final → preco_venda", "tom": "ok", "envia": "Sim, mapeie Preço Consumidor Final para preco_venda"},
    {"id": "nao", "titulo": "Não, descartar", "descricao": "A coluna não vira preço", "tom": "erro", "envia": "Não, descarte essa coluna"},
    {"id": "outro", "titulo": "Outro campo", "descricao": "Eu digito qual", "tom": "neutro", "envia": null}
  ]
}
\`\`\``;

const ENTIDADES = `Antes de começar, preciso saber o que migrar.

\`\`\`mia-opcoes
{
  "pergunta": "Quais entidades você quer migrar?",
  "multipla": true,
  "opcoes": [
    {"id": "produto", "titulo": "Produtos", "descricao": "cadastro, preços, estoque", "tom": "neutro", "envia": "produtos"},
    {"id": "cliente", "titulo": "Clientes", "descricao": "cadastro e endereços", "tom": "neutro", "envia": "clientes"},
    {"id": "receber", "titulo": "Contas a receber", "descricao": "liga Clientes junto", "tom": "alerta", "envia": "contas a receber"},
    {"id": "pagar", "titulo": "Contas a pagar", "descricao": "liga Fornecedores junto", "tom": "alerta", "envia": "contas a pagar"}
  ]
}
\`\`\``;

const SEM_CARTOES = `### Sem bloco de opções

Quando o bloco não vem, ou vem malformado, a mensagem renderiza normal e o usuário digita.

1. Primeiro item **em negrito**
2. Segundo item com \`codigo_inline\`

\`\`\`sql
select count(*) from produtos;
\`\`\``;

const ACOMPANHA = `Migração disparada.

- **Novo jobId (do motor):** \`345d9d53-5c6a-41f4-82d4-04cb18e5e0cb\`
- **Total de registros:** 198 produtos
- **Entidade:** produto

\`\`\`mia-acompanha
{"jobId": "345d9d53-5c6a-41f4-82d4-04cb18e5e0cb", "titulo": "198 produtos"}
\`\`\``;

const AMOSTRAS = [
  { nome: "Acompanhamento de migração (consulta o agente a cada 10s)", texto: ACOMPANHA },
  { nome: "Mapeamento com escolha única", texto: MAPEAMENTO },
  { nome: "Escolha múltipla", texto: ENTIDADES },
  { nome: "Sem cartões", texto: SEM_CARTOES },
];

const AGENTE_URL = process.env.NEXT_PUBLIC_MIA_URL || "http://127.0.0.1:8090";

export default function Demo() {
  const [escolhas, setEscolhas] = useState<Record<number, string[]>>({});
  const [ultimoEnvio, setUltimoEnvio] = useState<string | null>(null);

  return (
    <div className="tela">
      <header className="cabecalho">
        <div>
          <div className="marca-mia">MIA · demo</div>
          <div className="subtitulo">galeria de blocos — dados fixos, sem backend</div>
        </div>
      </header>

      <main className="conversa">
        {AMOSTRAS.map((amostra, i) => (
          <div key={i} style={{ width: "100%" }}>
            <div className="subtitulo" style={{ marginBottom: 8 }}>
              {amostra.nome}
            </div>
            <MensagemMia
              texto={amostra.texto}
              ativa
              idsEscolhidos={escolhas[i] ?? []}
              agenteUrl={AGENTE_URL}
              onResponder={(texto, ids) => {
                setEscolhas((atual) => ({ ...atual, [i]: ids }));
                setUltimoEnvio(texto === null ? "(devolveu o foco ao campo)" : texto);
              }}
            />
          </div>
        ))}

        {ultimoEnvio !== null && (
          <div className="aviso">
            Última mensagem que seria enviada: <strong>{ultimoEnvio}</strong>
          </div>
        )}
      </main>
    </div>
  );
}
