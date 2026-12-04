"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { auth, errorMessage } from "@/lib/api";
import { safeNext } from "@/lib/safe-next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function AuthForm({
  mode,
  next,
  expired,
  passwordChanged,
}: {
  mode: "login" | "register";
  next?: string;
  expired?: boolean;
  passwordChanged?: boolean;
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const isRegister = mode === "register";

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const password = String(form.get("password") ?? "");
    const fullName = String(form.get("full_name") ?? "").trim();

    if (isRegister && password.length < 10) {
      setError("Le mot de passe doit contenir au moins 10 caractères.");
      return;
    }
    setError(null);
    setPending(true);
    try {
      if (isRegister) await auth.register({ email, password, full_name: fullName || undefined });
      else await auth.login({ email, password });
      router.replace(safeNext(next));
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <div>
      <h1 className="text-[1.65rem] font-extrabold">{isRegister ? "Créer votre compte" : "Se connecter"}</h1>
      <p className="mt-1.5 text-muted-foreground">
        {isRegister ? "Quelques secondes suffisent pour commencer à réviser." : "Reprenez vos révisions là où vous les avez laissées."}
      </p>

      {passwordChanged && !error ? (
        <p role="status" className="mt-6 rounded-md border border-success/30 bg-success-soft px-3 py-2.5 text-sm text-success">
          Mot de passe modifié. Reconnectez-vous avec votre nouveau mot de passe.
        </p>
      ) : null}

      {expired && !passwordChanged && !error ? (
        <p role="status" className="mt-6 rounded-md border border-warning/30 bg-warning-soft px-3 py-2.5 text-sm text-warning">
          Votre session a expiré. Reconnectez-vous pour continuer.
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="mt-6 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm text-danger">
          {error}
        </p>
      ) : null}

      <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate={false}>
        {isRegister ? (
          <div className="space-y-1.5">
            <Label htmlFor="full_name">Nom complet <span className="font-normal text-muted-foreground">(facultatif)</span></Label>
            <Input id="full_name" name="full_name" autoComplete="name" maxLength={120} />
          </div>
        ) : null}
        <div className="space-y-1.5">
          <Label htmlFor="email">Adresse e-mail</Label>
          <Input id="email" name="email" type="email" autoComplete="email" required maxLength={254} inputMode="email" />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="password">Mot de passe</Label>
          <div className="relative">
            <Input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete={isRegister ? "new-password" : "current-password"}
              required
              minLength={isRegister ? 10 : 1}
              maxLength={128}
              aria-describedby={isRegister ? "password-hint" : undefined}
              className="pr-11"
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-md text-muted-foreground hover:text-ink"
              aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
              aria-pressed={showPassword}
            >
              {showPassword ? <EyeOff className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
            </button>
          </div>
          {isRegister ? (
            <p id="password-hint" className="text-xs text-muted-foreground">
              10 caractères minimum.
            </p>
          ) : null}
        </div>
        <Button type="submit" size="lg" className="w-full" disabled={pending}>
          {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          {pending ? (isRegister ? "Création du compte…" : "Connexion…") : isRegister ? "Créer mon compte" : "Se connecter"}
        </Button>
      </form>

      <p className="mt-6 text-sm text-muted-foreground">
        {isRegister ? "Déjà inscrit ? " : "Pas encore de compte ? "}
        <Link href={isRegister ? "/login" : "/register"} className="font-semibold text-signal underline-offset-4 hover:underline">
          {isRegister ? "Se connecter" : "Créer un compte"}
        </Link>
      </p>
    </div>
  );
}
