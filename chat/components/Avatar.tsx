import Image from "next/image";

type Props = {
  /**
   * `figura` acompanha o balão da conversa: recorte de fundo transparente, de
   * corpo, sem moldura — é para quem ela está do lado, não um ícone.
   * `grande` fica no cabeçalho, onde o círculo ainda faz sentido.
   */
  tamanho?: "figura" | "grande";
};

// A figura é 447x558 (proporção 0.80). Manter a razão evita esmagar o rosto.
const LARGURA_FIGURA = 68;
const ALTURA_FIGURA = Math.round(LARGURA_FIGURA / 0.8);

export function Avatar({ tamanho = "figura" }: Props) {
  if (tamanho === "grande") {
    return (
      <Image
        className="avatar grande"
        src="/mia-avatar.png"
        alt=""
        width={44}
        height={44}
        priority
      />
    );
  }

  return (
    <Image
      className="avatar figura"
      src="/mia-figura.png"
      alt=""
      width={LARGURA_FIGURA}
      height={ALTURA_FIGURA}
    />
  );
}
