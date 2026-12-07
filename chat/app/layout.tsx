import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MIA - Migração Inteligente Adaptativa",
  description: "Assistente de migração de dados da LC Sistemas",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // Extensões do navegador (QuillBot injeta `data-qb-installed`) alteram a tag
    // <html> antes do React hidratar, o que dispara aviso de mismatch em dev.
    // O aviso é do ambiente do usuário, não do nosso HTML.
    <html lang="pt-BR" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}
