import { NextResponse, type NextRequest } from "next/server";

/**
 * Protection des routes privées (Next 16 : « proxy », ex-middleware).
 * Vérifie seulement la présence du cookie de session ; la validité du JWT est contrôlée
 * par le backend à chaque appel (401 : retour à la connexion).
 */

const SESSION_COOKIE = process.env.NODE_ENV === "production" ? "__Host-qrya_session" : "qrya_session";
const PUBLIC_ONLY = ["/login", "/register"];

export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const hasSession = Boolean(req.cookies.get(SESSION_COOKIE)?.value);
  const isPublicOnly = PUBLIC_ONLY.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  if (isPublicOnly) {
    if (hasSession) return NextResponse.redirect(new URL("/dashboard", req.url));
    return NextResponse.next();
  }

  if (!hasSession) {
    const url = new URL("/login", req.url);
    if (pathname !== "/") url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  // Tout sauf l'API interne, les ressources Next et les fichiers statiques.
  matcher: ["/((?!api/|_next/|favicon.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};
