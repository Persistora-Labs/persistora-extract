import type { Metadata } from "next";

import { Nav } from "@/components/Nav";

import "./globals.css";

export const metadata: Metadata = {
  title: "Persistora Extract",
  description:
    "Open-source, privacy-first document intelligence. Turn PDFs, images and business documents into validated structured data.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">
        <Nav />
        <main className="mx-auto max-w-7xl px-4 pb-16 sm:px-6">{children}</main>
        <footer className="border-t border-slate-200 bg-white">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-6 text-xs text-slate-500 sm:px-6">
            <span>Persistora Extract · Apache-2.0 · alpha software</span>
            <span>
              <a className="hover:text-slate-800" href="https://github.com/Persistora-Labs/persistora-extract">
                Source on GitHub
              </a>
              {" · "}
              <a className="hover:text-slate-800" href="/docs">
                API reference
              </a>
            </span>
          </div>
        </footer>
      </body>
    </html>
  );
}
