import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { AppHeader } from "@/components/AppHeader";
import { DemoBanner } from "@/features/demo/DemoBanner";
import { DEMO } from "@/lib/demo/config";
import { Providers } from "./providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "Lumen",
  description: "A glass-box RAG engine: vector RAG and GraphRAG, every stage visible live.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`h-full antialiased ${GeistSans.variable} ${GeistMono.variable}`}>
      <body className="flex min-h-full flex-col">
        <Providers>
          <AppHeader />
          {DEMO && <DemoBanner />}
          {children}
        </Providers>
      </body>
    </html>
  );
}
