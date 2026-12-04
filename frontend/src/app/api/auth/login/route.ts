import { NextResponse, type NextRequest } from "next/server";
import { callAuthBackend, readCredentials, sessionResponse, tokenFrom } from "@/lib/server/auth-backend";
import { errorBody } from "@/lib/server/session";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  const creds = await readCredentials(req);
  if (!creds.ok) return creds.res;

  const result = await callAuthBackend("/auth/login", { email: creds.email, password: creds.password }, req);
  if (!result.ok) return result.res;

  const token = tokenFrom(result.data);
  if (!token) {
    return NextResponse.json(errorBody("bad_auth_response", "Réponse de connexion inattendue du serveur."), { status: 502 });
  }
  return sessionResponse(result.data, token);
}
