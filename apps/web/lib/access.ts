"use client";

import { useEffect, useState } from "react";

import { api, ApiError, apiKey, setApiKey } from "./api";
import type { Identity, Permission, ServerSettings } from "./types";

/**
 * Whether this browser can use the workspace on the server it is talking to.
 *
 * - `workspace`: GET /v1/settings answered, either because authentication is off (a local install)
 *   or because this browser holds a valid staff sign-in or API key (`identity` says which).
 * - `signed_out`: the server requires an API key and this browser has none, or a key it refused.
 *   Such a visitor sees the public home page with the precomputed sample, and a sign-in form on
 *   every workspace page; the UI does not call the workspace API for them. The server enforces the
 *   boundary either way: this is only about what the UI shows.
 * - `offline`: the API could not be reached or answered with another error.
 */
export type Access = "checking" | "workspace" | "signed_out" | "offline";

export interface AccessState {
  access: Access;
  settings: ServerSettings | null;
  message: string | null;
  /** Who approvals and exports are recorded under; null on a local install or an older server. */
  identity: Identity | null;
}

let current: AccessState = { access: "checking", settings: null, message: null, identity: null };
let pending: Promise<AccessState> | null = null;
const listeners = new Set<(s: AccessState) => void>();

async function probe(): Promise<AccessState> {
  try {
    const settings = await api.settings();
    const identity = settings.auth_enabled
      ? await api.me().catch(() => null)
      : null;
    return { access: "workspace", settings, message: null, identity };
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.code === "unauthorized" || e.code === "session_expired")) {
      return { access: "signed_out", settings: null, message: e.message, identity: null };
    }
    return { access: "offline", settings: null, message: e instanceof Error ? e.message : String(e), identity: null };
  }
}

/** Ask the server again (after signing in or out, or on navigation) and tell every subscriber. */
export function refreshAccess(): Promise<AccessState> {
  const p = probe().then((s) => {
    if (pending === p) {
      current = s;
      listeners.forEach((l) => l(s));
    }
    return s;
  });
  pending = p;
  return p;
}

export function useAccess(): AccessState {
  const [state, setState] = useState<AccessState>(current);
  useEffect(() => {
    listeners.add(setState);
    if (pending === null) void refreshAccess();
    else setState(current);
    return () => {
      listeners.delete(setState);
    };
  }, []);
  return state;
}

/** Sign out: end a staff sign-in on the server (an API key has nothing to end), forget the
 * token in this browser and ask the server again. */
export async function signOut(): Promise<void> {
  if (apiKey()?.startsWith("pss_")) await api.signOut().catch(() => undefined);
  setApiKey("");
  await refreshAccess();
}

/** Routes a signed-out visitor may open. Every other page is part of the workspace. */
const PUBLIC_ROUTES = ["/", "/quickstart", "/guide", "/sign-in", "/invite"];

export function isPublicRoute(pathname: string | null): boolean {
  const path = (pathname ?? "/").replace(/\/+$/, "") || "/";
  return PUBLIC_ROUTES.includes(path);
}

/**
 * Whether the signed-in caller may do something beyond reading, uploading and correcting. The
 * server enforces every permission; this only decides what the UI offers. Without an identity (a
 * local install) or on a server that reports no permissions, everything but the team is allowed.
 */
export function can(identity: Identity | null, permission: Permission): boolean {
  if (!identity?.permissions) return permission !== "staff.manage";
  return identity.permissions.includes(permission);
}

export const ROLE_LABEL: Record<string, string> = {
  owner: "Owner",
  approver: "Approver",
  preparer: "Preparer",
  api_key: "API key",
  local: "Local",
};
