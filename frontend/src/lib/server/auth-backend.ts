import "server-only";
import { NextResponse, type NextRequest } from "next/server";
import { API_PREFIX, backendBaseUrl, clientIp, errorBody, isSameOriginRequest, setSessionCookie } from "./session";

interface TokenPayload {
  access_token?: string;
  token?: string;
  expires_in?: number;
  user?: unknown;
}

type BackendResult = { ok: true; status: number; data: TokenPayload } | { ok: false; res: NextResponse };

/** Appelle un endpoint d'auth du backend et renvoie le JSON, ou une réponse d'erreur normalisée. */
export async function callAuthBackend(path: string, body: unknown, req?: NextRequest): Promise<BackendResult> {
  const headers: Record<string, string> = { "content-type": "application/json", accept: "application/json" };
  const ip = req ? clientIp(req) : null;
  if (ip) headers["x-forwarded-for"] = ip;
  let upstream: Response;
  try {
    upstream = await fetch(`${backendBaseUrl()}${API_PREFIX}${path}`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(20_000),
    });
  } catch {
    return {
      ok: false,
      res: NextResponse.json(
        errorBody("backend_unreachable", "Le service est momentanément indisponible. Réessayez dans un instant."),
        { status: 502 },
      ),
    };
  }
  const data = (await upstream.json().catch(() => null)) as unknown;
  if (!upstream.ok) {
    // On ne relaie que code + message du backend (jamais de trace, de détails ou de champs internes).
    const e = (data as { error?: { code?: unknown; message?: unknown } } | null)?.error;
    const code = typeof e?.code === "string" ? e.code.slice(0, 64) : "auth_error";
    const message = typeof e?.message === "string" ? e.message.slice(0, 300) : "Échec de l'authentification.";
    const res = NextResponse.json(errorBody(code, message), { status: upstream.status });
    // Délai d'attente (connexion bloquée, serveur occupé) : relayé pour un message précis.
    const retryAfter = upstream.headers.get("retry-after");
    if (retryAfter && /^\d{1,6}$/.test(retryAfter)) res.headers.set("retry-after", retryAfter);
    return { ok: false, res };
  }
  return { ok: true, status: upstream.status, data: (data ?? {}) as TokenPayload };
}

export function tokenFrom(data: TokenPayload): string | null {
  const t = data.access_token ?? data.token;
  return typeof t === "string" && t.length > 0 ? t : null;
}

export function sessionResponse(data: TokenPayload, token: string, status = 200): NextResponse {
  const res = NextResponse.json({ user: data.user ?? null }, { status });
  setSessionCookie(res, token, typeof data.expires_in === "number" ? data.expires_in : undefined);
  return res;
}

export async function readCredentials(
  req: NextRequest,
): Promise<{ ok: true; email: string; password: string; full_name?: string } | { ok: false; res: NextResponse }> {
  if (!isSameOriginRequest(req)) {
    return { ok: false, res: NextResponse.json(errorBody("forbidden_origin", "Requête refusée."), { status: 403 }) };
  }
  const body = (await req.json().catch(() => null)) as Record<string, unknown> | null;
  const email = typeof body?.email === "string" ? body.email.trim() : "";
  const password = typeof body?.password === "string" ? body.password : "";
  const fullName = typeof body?.full_name === "string" ? body.full_name.trim() : undefined;
  if (!email || !password || email.length > 254 || password.length > 256) {
    return {
      ok: false,
      res: NextResponse.json(errorBody("invalid_input", "Adresse e-mail et mot de passe requis."), { status: 422 }),
    };
  }
  return { ok: true, email, password, full_name: fullName || undefined };
}
