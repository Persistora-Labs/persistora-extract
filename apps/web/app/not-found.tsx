import Link from "next/link";

import { PUBLIC_SITE } from "@/lib/site";

export const metadata = { title: "Page not found · Persistora Extract", robots: { index: false } };

/** Unknown paths: on the public website GitHub Pages serves this as 404.html. */
export default function NotFound() {
  return (
    <div className={PUBLIC_SITE ? "site-container py-24 text-center" : "py-24 text-center"}>
      <p className={PUBLIC_SITE ? "site-eyebrow" : "text-sm font-semibold text-brand-700"}>404</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950">Page not found</h1>
      <p className="mt-3 text-slate-600">The address may be mistyped, or the page has moved.</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Link href="/" className={PUBLIC_SITE ? "site-btn-primary" : "btn-primary"}>
          Go to the home page
        </Link>
        {PUBLIC_SITE && (
          <Link href="/quickstart/" className="site-btn-secondary">
            Quickstart
          </Link>
        )}
      </div>
    </div>
  );
}
