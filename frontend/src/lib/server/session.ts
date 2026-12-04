import "server-only";
import type { NextRequest, NextResponse } from "next/server";

/**
 * Gestion de session côté serveur Next uniquement.
 * Le JWT renvoyé par FastAPI est rangé dans un cookie httpOnly : aucun script client ne peut le lire.
 */

const isProd = process.env.NODE_ENV === "production";

// Le préfixe __Host- impose Secure + Path=/ + pas de Domain : uniquement en HTTPS (production).
export const SESSION_COOKIE = isProd ? "__Host-qrya_session" : "qrya_session";

const DEFAULT_MAX_AGE = 60 * 60 * 8; // 8 h si le backend n'indique pas de durée

/** URL du backend FastAPI, sans le préfixe /api/v1. */
export function backendBaseUrl(): string {
  const raw = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export const API_PREFIX = "/api/v1";

export function setSessionCookie(res: NextResponse, token: string, maxAgeSeconds?: number) {
  res.cookies.set({
    name: SESSION_COOKIE,
    value: token,
    httpOnly: true,
    secure: isProd,
    sameSite: "lax",
    path: "/",
    maxAge: maxAgeSeconds && maxAgeSeconds > 0 ? Math.min(maxAgeSeconds, 60 * 60 * 24 * 7) : DEFAULT_MAX_AGE,
  });
}

export function clearSessionCookie(res: NextResponse) {
  res.cookies.set({ name: SESSION_COOKIE, value: "", httpOnly: true, secure: isProd, sameSite: "lax", path: "/", maxAge: 0 });
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/**
 * Protection CSRF stricte pour les méthodes qui modifient (POST/PUT/PATCH/DELETE) :
 * - Sec-Fetch-Site doit valoir "same-origin" ; sinon (absent) l'en-tête Origin est obligatoire
 *   et doit correspondre à l'hôte de la requête ;
 * - x-forwarded-host n'est lu que si TRUST_PROXY=true (derrière un reverse proxy de confiance).
 * Les méthodes sûres (GET/HEAD/OPTIONS) ne sont pas filtrées ici.
 */
export function isSameOriginRequest(req: NextRequest): boolean {
  if (!MUTATING_METHODS.has(req.method.toUpperCase())) return true;

  const fetchSite = req.headers.get("sec-fetch-site");
  if (fetchSite) return fetchSite === "same-origin";

  // Pas de Sec-Fetch-Site (vieux navigateur, client non-navigateur) : Origin obligatoire.
  const origin = req.headers.get("origin");
  if (!origin) return false;
  const trustProxy = process.env.TRUST_PROXY === "true";
  const host = (trustProxy ? req.headers.get("x-forwarded-host") : null) ?? req.headers.get("host");
  if (!host) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

/**
 * IP du client, transmise au backend dans X-Forwarded-For (limitation des tentatives de connexion).
 * Next renseigne x-forwarded-for avec l'adresse de la connexion. Seule la dernière valeur est gardée :
 * c'est celle ajoutée par le maillon le plus proche (Next ou le reverse proxy). En production, placer
 * l'application derrière un reverse proxy qui réécrit cet en-tête.
 */
export function clientIp(req: NextRequest): string | null {
  const raw = req.headers.get("x-forwarded-for") ?? req.headers.get("x-real-ip") ?? "";
  const last = raw.split(",").map((v) => v.trim()).filter(Boolean).pop();
  return last && last.length <= 64 && /^[0-9a-fA-F:.]+$/.test(last) ? last : null;
}

export function errorBody(code: string, message: string) {
  return { error: { code, message } };
}
