import { NextResponse, type NextRequest } from "next/server";
import { API_PREFIX, SESSION_COOKIE, backendBaseUrl, clearSessionCookie, errorBody, isSameOriginRequest } from "@/lib/server/session";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  if (!isSameOriginRequest(req)) {
    return NextResponse.json(errorBody("forbidden_origin", "Requête refusée."), { status: 403 });
  }
  const token = req.cookies.get(SESSION_COOKIE)?.value;
  if (token) {
    // On prévient le backend (révocation éventuelle) ; la session locale est fermée dans tous les cas.
    await fetch(`${backendBaseUrl()}${API_PREFIX}/auth/logout`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(5_000),
    }).catch(() => null);
  }
  const res = NextResponse.json({ ok: true });
  clearSessionCookie(res);
  return res;
}
