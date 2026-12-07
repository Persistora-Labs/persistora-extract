import type { Metadata } from "next";

import { Nav } from "@/components/Nav";
import { PublicRouteGuard, SiteFooter, SiteHeader } from "@/components/site/SiteChrome";
import { PUBLIC_SITE, SITE_URL, SOCIAL_IMAGE, withBase } from "@/lib/site";

import "./globals.css";

const SITE_TITLE = "Persistora Extract: invoice data you can trace back to the page";
const SITE_DESCRIPTION =
  "Open-source, self-hosted extraction for invoices and receipts: validated JSON with the page, text and box behind every value. Try an interactive demo on sample data.";

export const metadata: Metadata = PUBLIC_SITE
  ? {
      metadataBase: new URL(SITE_URL),
      title: SITE_TITLE,
      description: SITE_DESCRIPTION,
      icons: { icon: withBase("/favicon.svg") },
      openGraph: {
        type: "website",
        url: SITE_URL,
        siteName: "Persistora Extract",
        title: SITE_TITLE,
        description: SITE_DESCRIPTION,
        images: [SOCIAL_IMAGE],
      },
      twitter: { card: "summary_large_image", title: SITE_TITLE, description: SITE_DESCRIPTION, images: [SOCIAL_IMAGE.url] },
    }
  : {
      title: "Persistora Extract",
      description:
        "Open-source, privacy-first document intelligence. Turn PDFs, images and business documents into validated structured data.",
    };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  if (PUBLIC_SITE) {
    return (
      <html lang="en" className="site">
        <body className="flex min-h-screen flex-col">
          <SiteHeader />
          <main id="content" className="flex-1">
            <PublicRouteGuard>{children}</PublicRouteGuard>
          </main>
          <SiteFooter />
        </body>
      </html>
    );
  }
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
