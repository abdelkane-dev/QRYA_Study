"use client";

import Link from "next/link";
import * as m from "motion/react-m";
import { Check, FileUp, FolderPlus, Sparkles } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { Course, DashboardData } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

interface StepDef {
  title: string;
  text: string;
  icon: LucideIcon;
  done: boolean;
  /** Bouton principal quand c'est l'étape en cours. */
  cta: { label: string; href: string };
}

/** Les 3 étapes du démarrage, cochées d'après les données réelles du tableau de bord. */
export function onboardingSteps(d: DashboardData, courses: Course[] | undefined): StepDef[] {
  const ready = d.documents_by_status.ready ?? 0;
  const pending = (d.documents_by_status.uploaded ?? 0) + (d.documents_by_status.processing ?? 0);
  // Cours à utiliser : celui qui a des documents, sinon le plus récent.
  const sorted = [...(courses ?? [])].sort((a, b) => (b.updated_at ?? b.created_at).localeCompare(a.updated_at ?? a.created_at));
  const target = sorted.find((c) => c.document_count > 0) ?? sorted[0];
  const courseHref = target ? `/courses/${encodeURIComponent(target.id)}` : "/courses";

  return [
    {
      title: "Créer un cours",
      text: "Un cours, c'est un dossier pour une matière : « Statistiques », « Droit civil »…",
      icon: FolderPlus,
      done: d.courses_count > 0,
      cta: { label: "Créer mon premier cours", href: "/courses?new=1" },
    },
    {
      title: "Importer un document",
      text:
        pending > 0 && ready === 0
          ? "Votre document est en cours de lecture. Encore quelques instants."
          : "Ajoutez votre support de cours : PDF, Word, PowerPoint ou texte.",
      icon: FileUp,
      done: ready > 0,
      cta: { label: pending > 0 && ready === 0 ? "Voir mon document" : "Importer un document", href: `${courseHref}#importer` },
    },
    {
      title: "Créer une fiche de révision",
      text: "QRYA crée résumé, flashcards et questions à partir de votre document, avec la source de chaque réponse.",
      icon: Sparkles,
      done: d.generations_count > 0,
      cta: {
        label: "Créer ma première fiche",
        href: target ? `/generate?course=${encodeURIComponent(target.id)}&mode=pack` : "/generate?mode=pack",
      },
    },
  ];
}

export function GettingStarted({ steps }: { steps: StepDef[] }) {
  const currentIndex = steps.findIndex((s) => !s.done);
  if (currentIndex === -1) return null;
  const current = steps[currentIndex]!;
  const doneCount = steps.filter((s) => s.done).length;

  return (
    <section aria-labelledby="start-title" className="rounded-2xl border border-line bg-card p-6 sm:p-9">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id="start-title" className="text-xl font-extrabold sm:text-2xl">
          Commencer en 3 étapes
        </h2>
        <p className="tabular text-sm text-muted-foreground">
          {doneCount === 0 ? "Aucune étape terminée" : `${doneCount} sur 3 terminée${doneCount > 1 ? "s" : ""}`}
        </p>
      </div>

      <ol className="mt-7 grid gap-0 md:grid-cols-3 md:gap-6">
        {steps.map((s, i) => {
          const isCurrent = i === currentIndex;
          const state = s.done ? "terminée" : isCurrent ? "en cours" : "à venir";
          return (
            <li
              key={s.title}
              aria-current={isCurrent ? "step" : undefined}
              className="relative flex gap-4 pb-7 last:pb-0 md:flex-col md:gap-3 md:pb-0"
            >
              {/* Trait de liaison entre les étapes : vertical sur mobile, horizontal sur desktop. */}
              {i < steps.length - 1 ? (
                <span
                  aria-hidden="true"
                  className={cn(
                    "absolute left-[1.1875rem] top-11 bottom-1 w-0.5 md:left-12 md:right-[-1.5rem] md:top-[1.1875rem] md:bottom-auto md:h-0.5 md:w-auto",
                    s.done ? "bg-success" : "bg-line",
                  )}
                />
              ) : null}
              <span
                aria-hidden="true"
                className={cn(
                  "relative z-10 grid size-10 shrink-0 place-items-center rounded-full font-display text-base font-extrabold",
                  s.done && "bg-success text-white",
                  isCurrent && "bg-signal text-white ring-4 ring-signal-soft",
                  !s.done && !isCurrent && "border-2 border-line bg-card text-muted-foreground",
                )}
              >
                {s.done ? (
                  <m.span initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.25 }}>
                    <Check className="size-5" strokeWidth={3} />
                  </m.span>
                ) : (
                  i + 1
                )}
              </span>
              <div className="min-w-0 pt-1.5 md:pt-0">
                <h3 className={cn("font-display text-base font-bold", !s.done && !isCurrent ? "text-muted-foreground" : "text-ink")}>
                  {s.title}
                  <span className="sr-only"> (étape {i + 1}, {state})</span>
                </h3>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{s.text}</p>
              </div>
            </li>
          );
        })}
      </ol>

      <div className="mt-8 flex flex-col gap-3 border-t border-line pt-6 sm:flex-row sm:items-center sm:justify-between">
        <Button size="lg" asChild className="h-12 px-6 text-base">
          <Link href={current.cta.href}>
            <current.icon aria-hidden="true" />
            {current.cta.label}
          </Link>
        </Button>
        <Link href="/help" className="text-sm font-semibold text-signal hover:underline">
          Comment ça marche ?
        </Link>
      </div>
    </section>
  );
}
