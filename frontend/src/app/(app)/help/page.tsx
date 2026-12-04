import type { Metadata } from "next";
import Link from "next/link";
import { FileUp, FolderPlus, Sparkles } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Aide" };

const STEPS = [
  {
    icon: FolderPlus,
    title: "Créez un cours",
    text: "Un cours est un dossier pour une matière. Donnez-lui simplement un nom.",
  },
  {
    icon: FileUp,
    title: "Importez votre document",
    text: "PDF, Word, PowerPoint ou texte. QRYA le lit et le découpe en passages, en général en moins d'une minute.",
  },
  {
    icon: Sparkles,
    title: "Générez et révisez",
    text: "Choisissez une fiche de révision complète, ou un seul type : QCM, vrai/faux, flashcards, résumé ou questions ouvertes. Chaque réponse indique d'où elle vient dans votre document.",
  },
];

const QUESTIONS = [
  {
    q: "« IA en ligne » ou « Modèle QRYA » : que choisir ?",
    a: "Les deux créent vos révisions à partir de vos documents. Choisissez celui qui est disponible dans la barre du haut ; si l'un est grisé, passez la souris dessus (ou touchez-le) pour savoir pourquoi.",
  },
  {
    q: "La génération est indisponible : que faire ?",
    a: "Essayez l'autre option de « Générer avec ». Si aucune n'est disponible, réessayez plus tard : QRYA n'invente jamais de contenu, il préfère vous le dire.",
  },
  {
    q: "Comment est calculée ma note ?",
    a: "C'est le pourcentage de bonnes réponses sur toutes les questions du quiz. Une question sans réponse compte comme fausse.",
  },
  {
    q: "Qui voit mes documents ?",
    a: "Vos cours, documents et notes ne sont visibles que depuis votre compte. Avec « IA en ligne », les passages utilisés sont envoyés au service d'IA externe pour créer les questions ; avec « Modèle QRYA », ils restent sur le serveur de l'application.",
  },
];

export default function HelpPage() {
  return (
    <>
      <PageHeader title="Comment ça marche ?" description="Trois étapes, et vous révisez." />

      <ol className="grid gap-4 md:grid-cols-3">
        {STEPS.map((s, i) => (
          <li key={s.title} className="rounded-2xl border border-line bg-card p-6">
            <div className="flex items-center gap-3">
              <span className="grid size-11 place-items-center rounded-xl bg-signal-soft text-signal">
                <s.icon className="size-5" aria-hidden="true" />
              </span>
              <span className="tabular font-display text-sm font-bold text-muted-foreground">Étape {i + 1}</span>
            </div>
            <h2 className="mt-4 text-lg font-bold">{s.title}</h2>
            <p className="mt-1.5 leading-relaxed text-muted-foreground">{s.text}</p>
          </li>
        ))}
      </ol>

      <div className="mt-8">
        <Button size="lg" asChild>
          <Link href="/dashboard">Commencer</Link>
        </Button>
      </div>

      <section aria-labelledby="faq-title" className="mt-14 max-w-3xl">
        <h2 id="faq-title" className="text-xl font-extrabold">
          Questions fréquentes
        </h2>
        <div className="mt-4 divide-y divide-line rounded-xl border border-line bg-card">
          {QUESTIONS.map((item) => (
            <details key={item.q} className="group px-5 py-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-semibold text-ink">
                {item.q}
                <span aria-hidden="true" className="text-xl leading-none text-muted-foreground transition-transform group-open:rotate-45">
                  +
                </span>
              </summary>
              <p className="measure mt-2 leading-relaxed text-muted-foreground">{item.a}</p>
            </details>
          ))}
        </div>
      </section>
    </>
  );
}
