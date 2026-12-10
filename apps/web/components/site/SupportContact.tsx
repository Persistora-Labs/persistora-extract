"use client";

import { usePublicInfo } from "@/lib/pilot";
import { LINKS, PUBLIC_SITE } from "@/lib/site";

const SUBJECT = "Support: Persistora Extract";

/**
 * Where to reach support: the hosted server's PERSISTORA_SUPPORT_CONTACT (else its pilot contact),
 * from GET /v1/public-info. The website has no server, so it points to the hosted service's guide.
 */
export function SupportContact() {
  const info = usePublicInfo();
  if (PUBLIC_SITE) {
    return (
      <p className="mt-2 text-slate-700" data-testid="support-contact">
        Your Persistora contact, or the support address on your workspace&apos;s guide page:{" "}
        <a className="text-indigo-700 underline" href={LINKS.hostedGuide}>
          {new URL(LINKS.hostedGuide).host}/guide/
        </a>
        .
      </p>
    );
  }
  if (info === undefined) return null;
  const href = info?.support_contact ?? info?.pilot_contact ?? null;
  if (!href) {
    return (
      <p className="mt-2 text-slate-700" data-testid="support-contact">
        Write to your Persistora contact (this server has no support address configured).
      </p>
    );
  }
  const mail = href.startsWith("mailto:");
  const link = mail ? `${href}?subject=${encodeURIComponent(SUBJECT)}` : href;
  return (
    <p className="mt-2 text-slate-700" data-testid="support-contact">
      Support:{" "}
      <a className="font-medium text-indigo-700 underline" href={link} {...(mail ? {} : { target: "_blank", rel: "noopener noreferrer" })}>
        {mail ? href.slice("mailto:".length) : href}
      </a>
      . Never send passwords, invitation links or invoices by e-mail.
    </p>
  );
}
