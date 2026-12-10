import type { Metadata } from "next";
import Link from "next/link";

import { SupportContact } from "@/components/site/SupportContact";
import { HOSTED_APP_URL, LINKS, PUBLIC_SITE, SOCIAL_IMAGE, TESTED_LIMITS, siteUrl, withBase } from "@/lib/site";

const DESCRIPTION =
  "For bookkeeping firms invited to Persistora Extract: set up your sign-in, invite a reviewer, process a client's supplier invoices, approve the bills and import them into your accounting system.";

export const metadata: Metadata = PUBLIC_SITE
  ? {
      title: "Bookkeeper guide · Persistora Extract",
      description: DESCRIPTION,
      alternates: { canonical: siteUrl("/guide/") },
      openGraph: {
        type: "website",
        siteName: "Persistora Extract",
        title: "Persistora Extract bookkeeper guide",
        description: DESCRIPTION,
        url: siteUrl("/guide/"),
        images: [SOCIAL_IMAGE],
      },
    }
  : { title: "Bookkeeper guide · Persistora Extract", description: DESCRIPTION };

const SAMPLE_ZIP = "/samples/batch/sample-supplier-invoices.zip";

const ROLES = [
  ["Owner", "Everything below, plus the Team page: invite people, set their role and clients, send a new link, disable an account.", "yes", "yes", "yes"],
  ["Approver", "Uploads, checks and corrects, approves bills, exports and downloads the accounting file, manages clients.", "yes", "yes", "no"],
  ["Preparer", "Uploads, checks the evidence and corrects values, enters account and tax codes, decides possible duplicates.", "no", "no", "no"],
];

const PROBLEMS: [string, React.ReactNode][] = [
  [
    "“This invitation link has expired” or “is not valid”",
    <>
      A link works once, for 7 days. If you already chose a password, <Link href="/sign-in/">sign in</Link>. Otherwise ask your firm&apos;s
      owner: on <strong>Team</strong>, the person shows <em>Invitation expired</em>, and <strong>New invitation link</strong> makes a fresh
      link in a second. The owner&apos;s own link comes from your Persistora contact.
    </>,
  ],
  [
    "“Your role (Preparer) cannot approve invoices” (or export)",
    <>
      Preparers correct; approvers and owners approve and export. Save your corrections and tell an approver the batch is ready, or ask your
      owner to change your role on <strong>Team</strong> (it applies at your next click, no new sign-in).
    </>,
  ],
  [
    "A client or batch is missing, or “not found”",
    <>
      Your account may be limited to some clients; you then see only their batches and no batch without a client. Ask your owner to add the
      client to your access on <strong>Team</strong>.
    </>,
  ],
  [
    "“Account code is required by this export and is empty”",
    <>
      The generic accounting CSV needs an account code on every bill. Open the invoice, enter the code, <strong>Save corrections</strong>,
      then approve it again (changing a value after approval withdraws the approval).
    </>,
  ],
  [
    "“Your sign-in has ended”",
    <>Sign-ins last 12 hours. Sign in again; nothing you saved is lost. A forgotten password: ask your owner for a new link.</>,
  ],
  [
    "A file shows Failed",
    <>
      The reason is next to it. Press <strong>Retry</strong> for a temporary error; for an unreadable or password-protected file, upload a
      readable copy.
    </>,
  ],
  [
    "“Some of these invoices were already exported”",
    <>
      An earlier export of the batch held them. If that file was imported, do not import them again: download it once more from{" "}
      <strong>Export history</strong>. Export again only if the earlier file was never imported.
    </>,
  ],
];

function Step({ n, title, children, id }: { n: number; title: string; children: React.ReactNode; id: string }) {
  return (
    <li id={id} className="scroll-mt-24">
      <h3 className="flex items-baseline gap-2 text-lg font-semibold text-slate-950">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-indigo-700 text-sm text-white">{n}</span>
        {title}
      </h3>
      <div className="mt-2 space-y-2 pl-9 text-slate-700">{children}</div>
    </li>
  );
}

/**
 * The bookkeeper guide: what an invited firm reads to go from its invitation to its first
 * imported batch. Public, on the hosted service and on the website. Keep it in step with
 * docs/pilot/FIRM_ONBOARDING.md and the screens it names.
 */
export default function GuidePage() {
  const workspace = PUBLIC_SITE ? HOSTED_APP_URL : "";
  const sample = PUBLIC_SITE ? withBase(SAMPLE_ZIP) : SAMPLE_ZIP;
  return (
    <article className="mx-auto max-w-3xl space-y-10 py-10 leading-relaxed" data-testid="guide">
      <header>
        <p className="text-sm font-semibold text-indigo-700">Bookkeeper guide</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight text-slate-950">From your invitation to your first imported batch</h1>
        <p className="mt-3 text-slate-600">
          For firms invited to the hosted service. About 30 minutes the first time: set up your sign-in, invite a reviewer, add a client, upload a
          batch of supplier invoices, check and correct them, approve the bills, export them and import the file into a test company.
        </p>
        {PUBLIC_SITE && (
          <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-900" data-testid="guide-sample-only">
            This website is a sample only: it has no workspace and uploads nothing. Your firm&apos;s workspace is at{" "}
            <a className="underline" href={`${HOSTED_APP_URL}/sign-in/`}>
              {new URL(HOSTED_APP_URL).host}
            </a>
            .
          </p>
        )}
        <nav className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm" aria-label="On this page">
          <a className="text-indigo-700 underline" href="#steps">Steps</a>
          <a className="text-indigo-700 underline" href="#roles">Roles</a>
          <a className="text-indigo-700 underline" href="#import">Import formats</a>
          <a className="text-indigo-700 underline" href="#limits">Limits</a>
          <a className="text-indigo-700 underline" href="#problems">If something goes wrong</a>
          <a className="text-indigo-700 underline" href="#support">Support and your data</a>
          <a className="text-indigo-700 underline" href="#pricing">Pricing</a>
        </nav>
      </header>

      <section aria-labelledby="steps-title">
        <h2 id="steps-title" className="sr-only">
          Steps
        </h2>
        <ol id="steps" className="space-y-8">
          <Step n={1} id="sign-in" title="Set up your sign-in">
            <p>
              Your Persistora contact sends the firm&apos;s owner a personal invitation link. Open it, check your name and e-mail, and choose a
              password of at least 12 characters. You are signed in and land on <strong>Batches</strong>, with a checklist of the next steps.
            </p>
            <p className="text-sm text-slate-600">Next time, sign in at {workspace ? `${workspace}/sign-in/` : <Link href="/sign-in/">Sign in</Link>} with your e-mail and password.</p>
          </Step>
          <Step n={2} id="invite" title="Invite a reviewer">
            <p>
              Open <strong>Team</strong> (owners only). Enter your colleague&apos;s name and e-mail, pick a role (below) and either every client
              or only some, then <strong>Create invitation link</strong>. Copy the link and send it to that person yourself, in a direct
              message or a password-manager share: Persistora sends no e-mail, and the link is shown once.
            </p>
            <p>
              Their status on <strong>Team</strong> changes from <em>Invited</em> to <em>Signed up</em> when they have chosen a password.
            </p>
          </Step>
          <Step n={3} id="client" title="Add a client">
            <p>
              On <strong>Clients</strong>, add the client whose bills you process, with its accounting system (a note for your team) and its
              usual currency (offered when an invoice shows none).
            </p>
          </Step>
          <Step n={4} id="upload" title="Upload a batch of supplier invoices">
            <p>
              On <strong>Batches</strong>, pick the client, name the batch (for example <em>November bills</em>) and drop the month&apos;s
              invoices in: PDFs, scans or photos, up to {TESTED_LIMITS.maxFileMb} MB each. Each file is read in the background; progress is
              shown and you can leave the page.
            </p>
            <p>
              To try it first, use our{" "}
              <a className="text-indigo-700 underline" href={sample} download data-testid="sample-batch-download">
                sample batch
              </a>{" "}
              (six fictional invoices, 11 KB zip; unzip it and drop the PDFs in).
            </p>
          </Step>
          <Step n={5} id="review" title="Check the evidence and correct what is wrong">
            <p>
              Open the batch and start at the top of the queue: invoices with <em>must fix</em> and <em>check</em> items come first. Click a
              value to see the box on the page it was read from. Correct a misread value or type one the invoice does not print; the
              original is kept and each change is recorded under your name. Enter the account code (and tax code) your accounting system
              needs <strong>before approving</strong>: the generic accounting CSV leaves out a bill without an account code, and adding one
              later withdraws the approval.
            </p>
            <p>
              A possible duplicate (same supplier and number in this client&apos;s batches) is flagged: decide <em>duplicate</em> or{" "}
              <em>not a duplicate</em> with a reason. Unresolved ones stay out of the export.
            </p>
          </Step>
          <Step n={6} id="approve" title="Approve the bills (approvers and owners)">
            <p>
              When the values match the document, <strong>Approve invoice</strong>. Open issues must be fixed, or checked and acknowledged.
              The approval records your name and the exact values; changing a value afterwards withdraws it.
            </p>
          </Step>
          <Step n={7} id="export" title="Export for your accounting system (approvers and owners)">
            <p>
              Under the batch, choose the export format and <strong>Download</strong>. Only approved bills are in the file; every invoice
              left out is listed with the reason (not approved, a required value empty, an unresolved duplicate). Each export is recorded in{" "}
              <strong>Export history</strong> with who made it, and <strong>Download again</strong> gives the same file byte for byte. You are
              warned before bills already exported are exported again.
            </p>
          </Step>
          <Step n={8} id="import-step" title="Import into a test company and reconcile">
            <p>
              Import the file into a <strong>test company</strong> first, never straight into your live books. Check that the number of
              bills, each total and each currency match the export screen. When they do on your first batch, we record your accounting
              product as verified (see <a className="text-indigo-700 underline" href="#import">import formats</a>).
            </p>
          </Step>
        </ol>
      </section>

      <section id="roles" className="scroll-mt-24" aria-labelledby="roles-title">
        <h2 id="roles-title" className="text-2xl font-semibold text-slate-950">
          Roles
        </h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="guide-roles">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Role</th>
                <th className="py-2 pr-3 font-medium">Can</th>
                <th className="py-2 pr-3 font-medium">Approve</th>
                <th className="py-2 pr-3 font-medium">Export</th>
                <th className="py-2 font-medium">Team</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {ROLES.map(([role, what, approve, exp, team]) => (
                <tr key={role}>
                  <td className="py-2 pr-3 font-medium text-slate-900">{role}</td>
                  <td className="py-2 pr-3 text-slate-700">{what}</td>
                  <td className="py-2 pr-3">{approve}</td>
                  <td className="py-2 pr-3">{exp}</td>
                  <td className="py-2">{team}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm text-slate-700">
          Anyone can be limited to some clients: they then see nothing of the other clients, and no batch without a client. People who were
          using the workspace before roles existed are approvers with every client; your Persistora contact makes one of them the owner.
          Integrations that use an API key keep working with access to every client, and cannot manage the team.
        </p>
      </section>

      <section id="import" className="scroll-mt-24" aria-labelledby="import-title">
        <h2 id="import-title" className="text-2xl font-semibold text-slate-950">
          Accounting import formats
        </h2>
        <table className="mt-3 w-full text-left text-sm" data-testid="guide-formats">
          <thead className="border-b border-slate-200 text-slate-500">
            <tr>
              <th className="py-2 pr-3 font-medium">Format</th>
              <th className="py-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            <tr>
              <td className="py-2 pr-3">Generic accounting CSV (one row per approved bill)</td>
              <td className="py-2">Available. Its columns are documented; map them in your product&apos;s bill import.</td>
            </tr>
            <tr>
              <td className="py-2 pr-3">Approved invoices CSV (our own columns)</td>
              <td className="py-2">Available, for spreadsheets and scripts.</td>
            </tr>
            <tr>
              <td className="py-2 pr-3">A named accounting product (QuickBooks Online, Xero or another)</td>
              <td className="py-2 font-medium text-amber-900" data-testid="guide-verified-none">
                None verified yet. We verify yours with your import template and a test company during your pilot.
              </td>
            </tr>
          </tbody>
        </table>
        <p className="mt-3 text-sm text-slate-700">
          The export screen says <em>Download generic CSV</em> until a format is verified for your workspace.{" "}
          <a className="text-indigo-700 underline" href={LINKS.accountingImport}>
            How an import is mapped and verified
          </a>
          .
        </p>
      </section>

      <section id="limits" className="scroll-mt-24" aria-labelledby="limits-title">
        <h2 id="limits-title" className="text-2xl font-semibold text-slate-950">
          Tested limits
        </h2>
        <p className="mt-2 text-slate-700" data-testid="guide-limits">
          Batches of up to <strong>{TESTED_LIMITS.batchFiles} invoices</strong> are tested ({TESTED_LIMITS.note}). Larger
          months work as several batches of the same client: duplicates are still found across them. Files up to {TESTED_LIMITS.maxFileMb} MB and{" "}
          {TESTED_LIMITS.maxPages} pages each.
        </p>
      </section>

      <section id="problems" className="scroll-mt-24" aria-labelledby="problems-title">
        <h2 id="problems-title" className="text-2xl font-semibold text-slate-950">
          If something goes wrong
        </h2>
        <dl className="mt-3 space-y-4" data-testid="guide-problems">
          {PROBLEMS.map(([q, a]) => (
            <div key={q}>
              <dt className="font-medium text-slate-900">{q}</dt>
              <dd className="mt-1 text-slate-700">{a}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section id="support" className="scroll-mt-24" aria-labelledby="support-title">
        <h2 id="support-title" className="text-2xl font-semibold text-slate-950">
          Support and your data
        </h2>
        <SupportContact />
        <ul className="mt-3 list-disc space-y-2 pl-5 text-slate-700">
          <li>
            <strong>A value was read wrong.</strong> Correct it on the review screen first, so your export is right. Then tell us the batch
            name, the file name and the field (for example <em>tax</em>), and what it should have been. Do not attach the invoice: we look at it
            in your workspace with your permission.
          </li>
          <li>
            <strong>A copy of your data.</strong> Approvers and owners can download every export again from <strong>Export history</strong>,
            and each invoice&apos;s approved values (CSV or JSON) from its review screen. For a complete copy (files, values, corrections,
            approvals and history), ask us: we send it as a download link on a date we agree with you.
          </li>
          <li>
            <strong>Closing your account.</strong> The owner asks us in writing. We confirm, send a final copy of your data if you want one,
            then delete your workspace (files, results, history and sign-ins) and confirm the date in writing. Copies in our backups expire
            within 30 days of that date. You can delete batches yourself at any time.
          </li>
        </ul>
      </section>

      <section id="pricing" className="scroll-mt-24" aria-labelledby="pricing-title">
        <h2 id="pricing-title" className="text-2xl font-semibold text-slate-950">
          Pricing
        </h2>
        <p className="mt-2 text-slate-700" data-testid="guide-pricing">
          Contact us. Pilots are agreed with each firm before they start; there is no self-service plan yet.
        </p>
      </section>
    </article>
  );
}
