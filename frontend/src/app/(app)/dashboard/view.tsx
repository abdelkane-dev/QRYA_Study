"use client";

import Link from "next/link";
import { BookOpen, ClipboardCheck, FileText, Play, Plus } from "lucide-react";
import { ITEM_TYPE_LABELS, api, attemptPercent, isQuizType, scorePercent, type Course } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatDate, formatDateTime, formatDuration } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { GettingStarted, onboardingSteps } from "@/components/getting-started";
import { Hint } from "@/components/hint";
import { ScoreBadge } from "@/components/score";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ListSkeleton } from "@/components/lists";

export function DashboardView() {
  const me = useApi("me", api.me);
  const dash = useApi("dashboard", api.dashboard);
  const courses = useApi("courses", () => api.courses());
  const gens = useApi("generations:recent", () => api.generations({ limit: 6 }));

  const firstName = me.data?.full_name?.trim().split(/\s+/)[0];
  const title = firstName ? `Bonjour ${firstName}` : "Accueil";

  if (dash.error && !dash.data) {
    return (
      <>
        <PageHeader title={title} />
        <ErrorState error={dash.error} onRetry={dash.refresh} title="L'accueil n'a pas pu être chargé" />
      </>
    );
  }

  const d = dash.data;
  if (!d) {
    return (
      <div aria-busy="true" aria-label="Chargement">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="mt-3 h-4 w-72" />
        <Skeleton className="mt-8 h-72 w-full rounded-2xl" />
      </div>
    );
  }

  const steps = onboardingSteps(d, courses.data);
  const onboarding = steps.some((s) => !s.done);

  if (onboarding) {
    return (
      <>
        <PageHeader title={title} description="Créez votre première fiche de révision en suivant ces 3 étapes." />
        {/* Les étapes 2 et 3 ont besoin de la liste des cours pour pointer vers le bon cours. */}
        {courses.data || d.courses_count === 0 ? <GettingStarted steps={steps} /> : <Skeleton className="h-72 w-full rounded-2xl" />}
      </>
    );
  }

  const courseTitle = (id: string) => courses.data?.find((c) => c.id === id)?.title;
  const genById = new Map((gens.data ?? []).map((g) => [g.id, g]));
  const lastQuiz = (gens.data ?? []).find((g) => g.status === "completed" && isQuizType(g.item_type));
  const lastGen = lastQuiz ?? (gens.data ?? []).find((g) => g.status === "completed");
  const avg = scorePercent(d.average_score);
  const recentCourses: Course[] = [...(courses.data ?? [])]
    .sort((a, b) => (b.updated_at ?? b.created_at).localeCompare(a.updated_at ?? a.created_at))
    .slice(0, 4);

  return (
    <>
      <PageHeader title={title} description="Reprenez là où vous en étiez." />

      {/* Action principale : reprendre le dernier quiz (un seul bouton plein sur l'écran). */}
      <section aria-labelledby="resume-title" className="rounded-2xl bg-ink p-6 text-white sm:p-8">
        {gens.error && !gens.data ? (
          <p className="text-[#c9d4ea]">Vos derniers quiz n&apos;ont pas pu être chargés.</p>
        ) : !gens.data ? (
          <div className="space-y-3">
            <span className="skeleton block h-4 w-32 rounded opacity-30" />
            <span className="skeleton block h-7 w-72 max-w-full rounded opacity-30" />
          </div>
        ) : lastGen ? (
          <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
            <div className="min-w-0">
              <p className="text-sm text-[#b9c6df]">
                {ITEM_TYPE_LABELS[lastGen.item_type]}
                {courseTitle(lastGen.course_id) ? `, ${courseTitle(lastGen.course_id)}` : ""}
              </p>
              <h2 id="resume-title" className="mt-1 truncate font-display text-2xl font-extrabold text-white sm:text-[1.75rem]">
                {lastGen.title}
              </h2>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-3">
              <Button size="lg" asChild className="bg-white text-ink hover:bg-[#e6ecf7]">
                <Link href={`/generations/${lastGen.id}`}>
                  <Play aria-hidden="true" />
                  {isQuizType(lastGen.item_type) ? "Refaire ce quiz" : "Reprendre"}
                </Link>
              </Button>
              <Link href="/generate" className="text-sm font-semibold text-white underline-offset-4 hover:underline">
                Créer une révision
              </Link>
            </div>
          </div>
        ) : (
          <h2 id="resume-title" className="font-display text-xl font-bold">
            Rien à reprendre pour l&apos;instant.
          </h2>
        )}
      </section>

      {/* Trois repères simples ; le détail est dans Progression. */}
      <section aria-label="En bref" className="mt-6 grid grid-cols-3 gap-3">
        <Figure label="Score moyen" value={avg == null ? "–" : `${avg} %`} hint="Moyenne de vos notes aux quiz terminés." />
        <Figure label="Quiz passés" value={String(d.attempts_count)} />
        <Figure label="Temps de révision" value={d.study_seconds > 0 ? formatDuration(d.study_seconds) : "–"} />
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Derniers quiz</CardTitle>
            <Link href="/progress" className="text-sm font-semibold text-signal hover:underline">
              Ma progression
            </Link>
          </CardHeader>
          <CardContent>
            {d.recent_attempts.length === 0 ? (
              <EmptyState
                compact
                icon={ClipboardCheck}
                title="Pas encore de note"
                description="Terminez un quiz : votre note apparaîtra ici."
              />
            ) : (
              <ul className="divide-y divide-line">
                {d.recent_attempts.slice(0, 5).map((a) => (
                  <li key={a.id}>
                    <Link href={`/attempts/${a.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-3 hover:bg-secondary/60">
                      <span className="min-w-0">
                        <span className="block truncate font-semibold text-ink">{genById.get(a.generation_id)?.title ?? "Quiz"}</span>
                        <span className="block truncate text-sm text-muted-foreground">{formatDateTime(a.submitted_at)}</span>
                      </span>
                      <ScoreBadge pct={attemptPercent(a)} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Mes cours</CardTitle>
            <Link href="/courses?new=1" className="inline-flex items-center gap-1 text-sm font-semibold text-signal hover:underline">
              <Plus className="size-4" aria-hidden="true" />
              Nouveau cours
            </Link>
          </CardHeader>
          <CardContent>
            {courses.error && !courses.data ? (
              <ErrorState error={courses.error} onRetry={courses.refresh} />
            ) : !courses.data ? (
              <ListSkeleton />
            ) : recentCourses.length === 0 ? (
              <EmptyState compact icon={BookOpen} title="Aucun cours" description="Créez un cours pour y ranger vos documents." />
            ) : (
              <ul className="divide-y divide-line">
                {recentCourses.map((c) => (
                  <li key={c.id}>
                    <Link href={`/courses/${c.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-3 hover:bg-secondary/60">
                      <span className="min-w-0">
                        <span className="block truncate font-semibold text-ink">{c.title}</span>
                        <span className="block text-sm text-muted-foreground">Modifié le {formatDate(c.updated_at)}</span>
                      </span>
                      <span className="flex shrink-0 items-center gap-1.5 text-sm text-muted-foreground">
                        <FileText className="size-4" aria-hidden="true" />
                        <span className="tabular">{c.document_count}</span>
                        <span className="sr-only">{c.document_count > 1 ? "documents" : "document"}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function Figure({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-card px-4 py-4 sm:px-5">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground sm:text-sm">
        {label}
        {hint ? (
          <Hint label={label} align="start">
            {hint}
          </Hint>
        ) : null}
      </p>
      <p className="tabular mt-1 font-display text-2xl font-extrabold text-ink sm:text-3xl">{value}</p>
    </div>
  );
}
