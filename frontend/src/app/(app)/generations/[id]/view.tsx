"use client";

import Link from "next/link";
import { AlertTriangle, ArrowLeft, Download } from "lucide-react";
import {
  DIFFICULTY_LABELS,
  ITEM_TYPE_LABELS,
  api,
  attemptPercent,
  engineLabel,
  exportUrl,
  isQuizType,
  type ExportFormat,
} from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatDateTime, formatDuration } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { ErrorState } from "@/components/states";
import { ScoreBadge } from "@/components/score";
import { GenerationBody } from "@/components/study/generation-body";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const EXPORTS: Array<{ format: ExportFormat; label: string; hint: string }> = [
  { format: "csv", label: "CSV", hint: "tableur" },
  { format: "anki", label: "Anki", hint: "cartes de révision" },
  { format: "json", label: "JSON", hint: "données brutes" },
];

export function GenerationView({ generationId }: { generationId: string }) {
  // Réponses masquées : la correction arrive avec le résultat de la tentative (serveur).
  const gen = useApi(`generation:${generationId}`, () => api.generation(generationId, { hideAnswers: true }));
  const g = gen.data;
  // Questions ouvertes : l'auto-évaluation a besoin de la réponse attendue, chargée à part.
  const full = useApi(g?.item_type === "open" ? `generation:${generationId}:full` : null, () => api.generation(generationId));
  const course = useApi(g ? `course:${g.course_id}` : null, () => api.course(g!.course_id));
  const docs = useApi(g ? `documents:${g.course_id}` : null, () => api.documents(g!.course_id));
  const attempts = useApi(
    g && isQuizType(g.item_type) ? `attempts:gen:${generationId}` : null,
    () => api.attempts({ generation_id: generationId }),
  );

  const docName = (id: string) => docs.data?.find((d) => d.id === id)?.original_filename;

  const back = (
    <Link href="/history" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted-foreground hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden="true" />
      Réviser
    </Link>
  );

  if (gen.error && !g) {
    return (
      <>
        {back}
        <ErrorState error={gen.error} onRetry={gen.refresh} title="Ce contenu n'a pas pu être chargé" className="mt-4" />
      </>
    );
  }

  if (!g) {
    return (
      <div aria-busy="true" aria-label="Chargement">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="mt-4 h-8 w-80 max-w-full" />
        <Skeleton className="mt-3 h-4 w-64" />
        <Skeleton className="mx-auto mt-10 h-80 max-w-3xl rounded-xl" />
      </div>
    );
  }

  const items = (g.item_type === "open" ? full.data?.items : g.items) ?? [];

  return (
    <>
      <PageHeader
        back={back}
        title={g.title}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <Badge tone="info">{ITEM_TYPE_LABELS[g.item_type]}</Badge>
            <span>{DIFFICULTY_LABELS[g.difficulty] ?? g.difficulty}</span>
            <span>{engineLabel(g.engine)}{g.model ? ` (${g.model})` : ""}</span>
            {course.data ? (
              <Link href={`/courses/${course.data.id}`} className="font-semibold text-signal hover:underline">
                {course.data.title}
              </Link>
            ) : null}
            <span>{formatDateTime(g.created_at)}</span>
          </span>
        }
      />

      {g.warnings?.length ? (
        <div className="mb-6 rounded-md border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          <p className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="size-4" aria-hidden="true" />
            Remarques du contrôle qualité
          </p>
          <ul className="mt-1 list-disc pl-6">
            {g.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <GenerationBody generationId={g.id} docName={docName} />

      {g.status === "completed" && items.length ? (
        <details className="group mx-auto mt-10 max-w-3xl rounded-lg border border-line bg-card px-4 py-3">
          <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-semibold text-ink">
            <Download className="size-4 text-muted-foreground" aria-hidden="true" />
            Télécharger ce contenu
            <span className="font-normal text-muted-foreground">(tableur, Anki, données)</span>
          </summary>
          <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Formats de téléchargement">
            {EXPORTS.map((e) => (
              <a
                key={e.format}
                href={exportUrl(g.id, e.format)}
                download
                className="inline-flex h-10 items-center gap-2 rounded-md border border-input bg-card px-3 text-sm font-semibold text-ink hover:bg-secondary"
              >
                {e.label}
                <span className="font-normal text-muted-foreground">{e.hint}</span>
              </a>
            ))}
          </div>
        </details>
      ) : null}

      {attempts.data && attempts.data.length > 0 ? (
        <section className="mx-auto mt-12 max-w-3xl" aria-labelledby="past-attempts">
          <h2 id="past-attempts" className="font-display text-base font-bold">
            Vos tentatives précédentes
          </h2>
          <ul className="mt-3 divide-y divide-line rounded-lg border border-line bg-card">
            {attempts.data.map((a) => (
              <li key={a.id}>
                <Link href={`/attempts/${a.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-secondary/50">
                  <span className="text-sm">
                    <span className="font-semibold text-ink">{formatDateTime(a.submitted_at)}</span>
                    <span className="text-muted-foreground">, {formatDuration(a.duration_seconds)}</span>
                  </span>
                  <ScoreBadge pct={attemptPercent(a)} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
