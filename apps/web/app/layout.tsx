import type { Metadata } from "next";

import { AppShell } from "@/components/AppShell";
import { PublicRouteGuard, SiteFooter, SiteHeader } from "@/components/site/SiteChrome";
import { PUBLIC_SITE, SITE_URL, SOCIAL_IMAGE, withBase } from "@/lib/site";

import "./globals.css";

const SITE_TITLE = "Persistora Extract: supplier invoices to approved bills, checked against the source";
const SITE_DESCRIPTION =
  "For bookkeeping firms: upload a client's supplier invoices, check every value against the page it came from, fix exceptions, approve the bills and export them. Try the interactive demo on sample data.";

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
      // The self-hosted app shows signed-out visitors the same home page as the website.
      title: SITE_TITLE,
      description:
        "For bookkeeping firms: upload a client's supplier invoices, check every value against the page, fix exceptions, approve the bills and export them.",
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
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
