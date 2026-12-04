import { NextResponse, type NextRequest } from "next/server";
import {
  API_PREFIX,
  SESSION_COOKIE,
  backendBaseUrl,
  clearSessionCookie,
  clientIp,
  errorBody,
  isSameOriginRequest,
  setSessionCookie,
} from "@/lib/server/session";

// Marge pour les en-têtes multipart (frontières, nom du fichier) autour du fichier lui-même.
const MULTIPART_OVERHEAD = 64 * 1024;

/**
 * Proxy authentifié vers FastAPI : /api/proxy/<chemin> -> <backend>/api/v1/<chemin>.
 * Ajoute `Authorization: Bearer <jwt>` à partir du cookie httpOnly.
 */

export const dynamic = "force-dynamic";

const TIMEOUT_MS = 180_000; // une génération peut être longue
const FORWARDED_RESPONSE_HEADERS = ["content-type", "content-disposition", "cache-control", "retry-after"];

type Ctx = { params: Promise<{ path: string[] }> };

async function handle(req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  const method = req.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD" && !isSameOriginRequest(req)) {
    return NextResponse.json(errorBody("forbidden_origin", "Requête refusée : origine non autorisée."), { status: 403 });
  }

  const { path } = await ctx.params;
  if (!path.length || path.some((seg) => seg === ".." || seg === "." || seg === "")) {
    return NextResponse.json(errorBody("bad_path", "Chemin invalide."), { status: 400 });
  }

  const target = new URL(`${backendBaseUrl()}${API_PREFIX}/${path.map(encodeURIComponent).join("/")}`);
  target.search = req.nextUrl.search;

  const headers = new Headers();
  const contentType = req.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  headers.set("accept", req.headers.get("accept") ?? "application/json");
  const lang = req.headers.get("accept-language");
  if (lang) headers.set("accept-language", lang);
  const ip = clientIp(req);
  if (ip) headers.set("x-forwarded-for", ip);
  const token = req.cookies.get(SESSION_COOKIE)?.value;
  if (token) headers.set("authorization", `Bearer ${token}`);

  const hasBody = method !== "GET" && method !== "HEAD";

  // Fichier trop lourd : on répond tout de suite en français (413) au lieu de streamer un corps
  // que le backend coupera en cours de route (il renverrait alors une erreur d'analyse en anglais).
  const declaredLength = Number(req.headers.get("content-length") ?? "");
  const isMultipart = (contentType ?? "").toLowerCase().startsWith("multipart/form-data");
  const tooLarge = hasBody && isMultipart && Number.isFinite(declaredLength) && declaredLength > maxUploadBytes() + MULTIPART_OVERHEAD;
  if (tooLarge) return payloadTooLarge();

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: hasBody ? req.body : undefined,
      // Nécessaire pour streamer un corps (upload multipart) avec fetch côté Node.
      ...(hasBody ? { duplex: "half" } : {}),
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    } as RequestInit);
  } catch (e) {
    // Aucun détail interne (URL du backend, message d'erreur système) n'est renvoyé au navigateur.
    const timeout = e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError");
    return NextResponse.json(
      timeout
        ? errorBody("backend_timeout", "Le service a mis trop de temps à répondre. Réessayez.")
        : errorBody("backend_unreachable", "Le service est momentanément indisponible. Réessayez dans un instant."),
      { status: timeout ? 504 : 502 },
    );
  }

  // Le backend a coupé un upload trop lourd (corps tronqué) : même message clair.
  if (upstream.status === 400 && isMultipart && Number.isFinite(declaredLength) && declaredLength > maxUploadBytes()) {
    await upstream.body?.cancel().catch(() => undefined);
    return payloadTooLarge();
  }

  // PATCH /me : si le mot de passe a changé, le backend renvoie un jeton frais.
  // Il est rangé dans le cookie httpOnly et retiré de la réponse : il n'atteint jamais le navigateur.
  if (method === "PATCH" && path.length === 1 && path[0] === "me" && upstream.ok) {
    return renewSessionFromProfile(upstream);
  }

  const resHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const v = upstream.headers.get(name);
    if (v) resHeaders.set(name, v);
  }
  if (!resHeaders.has("cache-control")) resHeaders.set("cache-control", "no-store");

  const res = new NextResponse(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    headers: resHeaders,
  });
  if (upstream.status === 401) clearSessionCookie(res);
  return res;
}

function mbFrom(...values: Array<string | undefined>): number {
  const mb = Number(values.find((v) => v) ?? 20);
  return Number.isFinite(mb) && mb > 0 ? mb : 20;
}

/** Plus grande taille acceptée (documents ou médias) : le backend affine selon le type de fichier. */
function maxUploadBytes(): number {
  const docs = mbFrom(process.env.MAX_UPLOAD_MB, process.env.NEXT_PUBLIC_MAX_UPLOAD_MB);
  const media = mbFrom(process.env.MAX_MEDIA_MB, process.env.NEXT_PUBLIC_MAX_MEDIA_MB);
  return Math.max(docs, media) * 1024 * 1024;
}

function payloadTooLarge(): NextResponse {
  const mb = Math.round(maxUploadBytes() / (1024 * 1024));
  return NextResponse.json(
    errorBody("payload_too_large", `Fichier trop volumineux : ${mb} Mo maximum. Réduisez sa taille ou découpez-le.`),
    { status: 413, headers: { "cache-control": "no-store" } },
  );
}

async function renewSessionFromProfile(upstream: Response): Promise<NextResponse> {
  const data = (await upstream.json().catch(() => null)) as Record<string, unknown> | null;
  if (!data || typeof data !== "object") {
    return NextResponse.json(errorBody("bad_gateway", "Réponse inattendue du service."), { status: 502 });
  }
  const { access_token: token, token_type: _type, expires_in: expiresIn, ...user } = data;
  void _type;
  const renewed = typeof token === "string" && token.length > 0;
  const res = NextResponse.json({ ...user, session_renewed: renewed }, { status: upstream.status, headers: { "cache-control": "no-store" } });
  if (renewed) setSessionCookie(res, token, typeof expiresIn === "number" ? expiresIn : undefined);
  return res;
}

export { handle as GET, handle as POST, handle as PATCH, handle as PUT, handle as DELETE };
