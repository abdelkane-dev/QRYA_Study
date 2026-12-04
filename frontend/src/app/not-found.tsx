import Link from "next/link";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-5 px-6">
      <Logo />
      <h1 className="text-2xl font-extrabold">Page introuvable</h1>
      <p className="text-muted-foreground">Cette adresse ne correspond à aucune page. Elle a peut-être été déplacée ou supprimée.</p>
      <Button asChild className="self-start">
        <Link href="/dashboard">Retour à l&apos;accueil</Link>
      </Button>
    </main>
  );
}
