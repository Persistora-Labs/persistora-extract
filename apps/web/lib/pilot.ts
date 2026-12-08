"use client";

import { useEffect, useState } from "react";

import { api } from "./api";
import { LINKS, PUBLIC_SITE } from "./site";
import type { PublicInfo } from "./types";

const SUBJECT = "Pilot request: Persistora Extract";

// What we need to plan a pilot, asked up front so the first reply can be a plan. The last line
// keeps invoices out of e-mail: real files go to the firm's own workspace once it exists.
const BODY = `Firm name:
Your name and role:
Accounting product and plan (for example Xero Standard or QuickBooks Online Plus):
Country or region of the accounting company:
Supplier invoices per month, roughly:
Number of clients you process bills for:
Can you share a blank bill import template from your accounting product (yes / no)?

Please do not attach invoices to this e-mail. We set up a private workspace for the pilot first.`;

/** The link behind "Request a pilot": a mailto: gets a subject and the questions above. */
export function pilotLink(contact: string): string {
  if (!contact.startsWith("mailto:")) return contact;
  return `${contact}?subject=${encodeURIComponent(SUBJECT)}&body=${encodeURIComponent(BODY)}`;
}

export type PilotContact =
  | { state: "loading" }
  /** A link the button may open. `external` is true when it leaves this site. */
  | { state: "ready"; href: string; external: boolean }
  /** The operator configured no contact (PERSISTORA_PILOT_CONTACT is empty) or the API is unreachable. */
  | { state: "none" };

let cache: Promise<PublicInfo | null> | null = null;

/** GET /v1/public-info once per page load; null when the server does not answer it. */
export function loadPublicInfo(): Promise<PublicInfo | null> {
  cache ??= api.publicInfo().catch(() => null);
  return cache;
}

/** The public facts of this server (contact, retention, local-only), or null on the website build. */
export function usePublicInfo(): PublicInfo | null | undefined {
  const [info, setInfo] = useState<PublicInfo | null | undefined>(PUBLIC_SITE ? null : undefined);
  useEffect(() => {
    if (PUBLIC_SITE) return;
    let live = true;
    void loadPublicInfo().then((i) => live && setInfo(i));
    return () => {
      live = false;
    };
  }, []);
  return info;
}

/**
 * Where "Request a pilot" goes. The website has no server, so it sends visitors to the hosted
 * service's pilot section, which shows the contact its operator configured: one value to set,
 * PERSISTORA_PILOT_CONTACT on the hosted server.
 */
export function usePilotContact(): PilotContact {
  const info = usePublicInfo();
  if (PUBLIC_SITE) return { state: "ready", href: LINKS.hostedPilot, external: true };
  if (info === undefined) return { state: "loading" };
  if (!info?.pilot_contact) return { state: "none" };
  return { state: "ready", href: pilotLink(info.pilot_contact), external: info.pilot_contact.startsWith("https:") };
}
