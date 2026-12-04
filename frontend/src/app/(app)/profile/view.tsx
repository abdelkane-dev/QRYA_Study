"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CircleHelp, Loader2, LogOut } from "lucide-react";
import { api, auth, errorMessage, type User, type UserUpdateInput } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatDate } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { ErrorState } from "@/components/states";
import { useToast } from "@/components/toaster";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";

type UpdatedUser = User & { session_renewed?: boolean };

function useSubmit(onDone: (u: UpdatedUser) => void | Promise<void>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(input: UserUpdateInput) {
    setPending(true);
    setError(null);
    try {
      const u = await api.updateMe(input);
      await onDone(u);
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      setPending(false);
    }
  }
  return { pending, error, setError, run };
}

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <Card className="grid gap-5 p-5 sm:p-6 md:grid-cols-[15rem_1fr] md:gap-8">
      <div>
        <h2 className="text-base font-bold">{title}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="max-w-md">{children}</div>
    </Card>
  );
}

function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
      {message}
    </p>
  );
}

export function ProfileView() {
  const me = useApi("me", api.me);
  const router = useRouter();
  const { notify } = useToast();
  const info = useSubmit(({ session_renewed: _renewed, ...u }) => {
    void _renewed;
    me.mutate(u);
    notify("Profil mis à jour.");
  });
  const [loggingOut, setLoggingOut] = useState(false);
  async function logout() {
    setLoggingOut(true);
    try {
      await auth.logout();
    } catch {
      // Le cookie est de toute façon effacé par /api/auth/logout.
    } finally {
      router.replace("/login");
      router.refresh();
    }
  }
  const pwd = useSubmit(async ({ session_renewed: renewed, ...u }) => {
    if (renewed) {
      // Le proxy a placé le nouveau jeton dans le cookie : la session continue.
      me.mutate(u);
      notify("Mot de passe modifié. Vous restez connecté sur cet appareil.");
      return;
    }
    // Ancien jeton révoqué par le backend : on ferme proprement la session.
    try {
      await auth.logout();
    } catch {
      // Le cookie est de toute façon effacé par /api/auth/logout.
    }
    router.replace("/login?reason=password");
    router.refresh();
  });

  if (me.error && !me.data) {
    return (
      <>
        <PageHeader title="Profil" />
        <ErrorState error={me.error} onRetry={me.refresh} title="Votre profil n'a pas pu être chargé" />
      </>
    );
  }

  const u = me.data;

  return (
    <>
      <PageHeader title="Profil" description={u ? `Compte créé le ${formatDate(u.created_at)}.` : undefined} />
      {!u ? (
        <div className="space-y-4" aria-busy="true" aria-label="Chargement">
          <Skeleton className="h-48 rounded-lg" />
          <Skeleton className="h-56 rounded-lg" />
        </div>
      ) : (
        <div className="space-y-5">
          <Section title="Informations" description="Votre nom apparaît dans l'application. Changer d'e-mail demande votre mot de passe actuel.">
            <form
              key={u.email + (u.full_name ?? "")}
              className="space-y-4"
              onSubmit={async (e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                const fullName = String(f.get("full_name") ?? "").trim();
                const email = String(f.get("email") ?? "").trim().toLowerCase();
                const current = String(f.get("current_password") ?? "");
                const input: UserUpdateInput = { full_name: fullName || null };
                if (email && email !== u.email) {
                  if (!current) {
                    info.setError("Saisissez votre mot de passe actuel pour changer d'adresse e-mail.");
                    return;
                  }
                  input.email = email;
                  input.current_password = current;
                }
                await info.run(input);
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="full_name">Nom complet</Label>
                <Input id="full_name" name="full_name" defaultValue={u.full_name ?? ""} maxLength={120} autoComplete="name" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="email">Adresse e-mail</Label>
                <Input id="email" name="email" type="email" defaultValue={u.email} maxLength={254} autoComplete="email" required />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="current_password_info">
                  Mot de passe actuel <span className="font-normal text-muted-foreground">(si vous changez d&apos;e-mail)</span>
                </Label>
                <Input id="current_password_info" name="current_password" type="password" autoComplete="current-password" maxLength={128} />
              </div>
              <FormError message={info.error} />
              <Button type="submit" disabled={info.pending}>
                {info.pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                Enregistrer
              </Button>
            </form>
          </Section>

          <Section title="Mot de passe" description="10 caractères minimum. Vos autres appareils seront déconnectés.">
            <form
              className="space-y-4"
              onSubmit={async (e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const f = new FormData(form);
                const current = String(f.get("current_password") ?? "");
                const next = String(f.get("new_password") ?? "");
                const confirm = String(f.get("confirm_password") ?? "");
                if (next.length < 10) return pwd.setError("Le nouveau mot de passe doit contenir au moins 10 caractères.");
                if (next !== confirm) return pwd.setError("Les deux mots de passe ne correspondent pas.");
                if (await pwd.run({ current_password: current, new_password: next })) form.reset();
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="current_password">Mot de passe actuel</Label>
                <Input id="current_password" name="current_password" type="password" autoComplete="current-password" required maxLength={128} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="new_password">Nouveau mot de passe</Label>
                <Input id="new_password" name="new_password" type="password" autoComplete="new-password" required minLength={10} maxLength={128} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="confirm_password">Confirmer le nouveau mot de passe</Label>
                <Input id="confirm_password" name="confirm_password" type="password" autoComplete="new-password" required minLength={10} maxLength={128} />
              </div>
              <FormError message={pwd.error} />
              <Button type="submit" variant="outline" disabled={pwd.pending}>
                {pwd.pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                Changer le mot de passe
              </Button>
            </form>
          </Section>

          <Section title="Aide" description="Les 3 étapes pour bien démarrer, en une minute.">
            <Button variant="outline" asChild>
              <Link href="/help">
                <CircleHelp aria-hidden="true" />
                Comment ça marche ?
              </Link>
            </Button>
          </Section>

          <Section title="Session" description="Fermez votre session sur cet appareil.">
            <Button variant="outline" onClick={logout} disabled={loggingOut}>
              {loggingOut ? <Loader2 className="animate-spin" aria-hidden="true" /> : <LogOut aria-hidden="true" />}
              Se déconnecter
            </Button>
          </Section>
        </div>
      )}
    </>
  );
}
