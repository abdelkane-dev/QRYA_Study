import type { Metadata } from "next";
import { AuthForm } from "@/components/auth-form";

export const metadata: Metadata = { title: "Connexion" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string; expired?: string; reason?: string }> }) {
  const sp = await searchParams;
  return <AuthForm mode="login" next={sp.next} expired={sp.expired === "1"} passwordChanged={sp.reason === "password"} />;
}
