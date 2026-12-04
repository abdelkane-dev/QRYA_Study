import { NextResponse, type NextRequest } from "next/server";
import { callAuthBackend, readCredentials, sessionResponse, tokenFrom } from "@/lib/server/auth-backend";
import { errorBody } from "@/lib/server/session";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  const creds = await readCredentials(req);
  if (!creds.ok) return creds.res;

  const created = await callAuthBackend("/auth/register", {
    email: creds.email,
    password: creds.password,
    ...(creds.full_name ? { full_name: creds.full_name } : {}),
  }, req);
  if (!created.ok) return created.res;

  // Si l'inscription renvoie déjà un token, on l'utilise ; sinon on se connecte.
  const direct = tokenFrom(created.data);
  if (direct) return sessionResponse(created.data, direct, 201);

  const login = await callAuthBackend("/auth/login", { email: creds.email, password: creds.password }, req);
  if (!login.ok) return login.res;
  const token = tokenFrom(login.data);
  if (!token) {
    return NextResponse.json(errorBody("bad_auth_response", "Compte créé, mais la connexion a échoué. Connectez-vous."), { status: 502 });
  }
  return sessionResponse({ ...login.data, user: login.data.user ?? created.data.user ?? created.data }, token, 201);
}
