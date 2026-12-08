"use client";

import { useEffect, useState } from "react";

import { api, ApiError } from "./api";
import type { ServerSettings } from "./types";

/**
 * Whether this browser can use the workspace on the server it is talking to.
 *
 * - `workspace`: GET /v1/settings answered, either because authentication is off (a local install)
 *   or because this browser holds a valid API key.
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
}

let current: AccessState = { access: "checking", settings: null, message: null };
let pending: Promise<AccessState> | null = null;
const listeners = new Set<(s: AccessState) => void>();

async function probe(): Promise<AccessState> {
  try {
    const settings = await api.settings();
    return { access: "workspace", settings, message: null };
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.code === "unauthorized")) {
      return { access: "signed_out", settings: null, message: e.message };
    }
    return { access: "offline", settings: null, message: e instanceof Error ? e.message : String(e) };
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

/** Routes a signed-out visitor may open. Every other page is part of the workspace. */
const PUBLIC_ROUTES = ["/", "/quickstart", "/sign-in"];

export function isPublicRoute(pathname: string | null): boolean {
  const path = (pathname ?? "/").replace(/\/+$/, "") || "/";
  return PUBLIC_ROUTES.includes(path);
}
