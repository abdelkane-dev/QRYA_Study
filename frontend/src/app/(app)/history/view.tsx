"use client";

import Link from "next/link";
import { useState } from "react";
import { ClipboardCheck, Layers, Sparkles } from "lucide-react";
import { ITEM_TYPE_LABELS, api, attemptPercent, type ItemType } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { cn, formatDateTime, formatDuration } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { GenerationRow, ListSkeleton } from "@/components/lists";
import { ScoreBadge } from "@/components/score";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";

type Tab = "generations" | "attempts";

export function HistoryView({ initialTab }: { initialTab: Tab }) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const [type, setType] = useState<ItemType | "">("");
  const courses = useApi("courses", () => api.courses());
  const gens = useApi(`generations:all:${type}`, () => api.generations({ limit: 100, item_type: type || undefined }));
  const attempts = useApi("attempts:all", () => api.attempts({ limit: 100 }));
  const allGens = useApi("generations:all:", () => api.generations({ limit: 100 }));

  const courseTitle = (id: string) => courses.data?.find((c) => c.id === id)?.title;
  const genTitle = (id: string) => allGens.data?.find((g) => g.id === id)?.title;

  const tabs: Array<{ id: Tab; label: string }> = [
    { id: "generations", label: "À réviser" },
    { id: "attempts", label: "Mes notes" },
  ];
  const nothingYet = allGens.data?.length === 0;

  return (
    <>
      <PageHeader
        title="Réviser"
        description="Vos fiches de révision, QCM, flashcards et résumés. Ouvrez-en un pour réviser."
        actions={
          nothingYet ? null : (
            <Button asChild>
              <Link href="/generate">
                <Sparkles aria-hidden="true" />
                Créer une révision
              </Link>
            </Button>
          )
        }
      />

      <div role="tablist" aria-label="Affichage" className="mb-5 inline-flex rounded-md border border-line bg-card p-1">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            id={`tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            tabIndex={tab === t.id ? 0 : -1}
            onClick={() => setTab(t.id)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                const next = tab === "generations" ? "attempts" : "generations";
                setTab(next);
                document.getElementById(`tab-${next}`)?.focus();
              }
            }}
            className={cn(
              "rounded-[0.4rem] px-4 py-2 text-sm font-semibold transition-colors",
              tab === t.id ? "bg-ink text-white" : "text-muted-foreground hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "generations" ? (
        <section role="tabpanel" id="panel-generations" aria-labelledby="tab-generations">
          <div className="mb-4 flex max-w-xs items-center gap-2">
            <label htmlFor="type-filter" className="shrink-0 text-sm font-semibold text-ink">
              Type
            </label>
            <NativeSelect id="type-filter" value={type} onChange={(e) => setType(e.target.value as ItemType | "")}>
              <option value="">Tous les types</option>
              {(Object.keys(ITEM_TYPE_LABELS) as ItemType[]).map((t) => (
                <option key={t} value={t}>
                  {ITEM_TYPE_LABELS[t]}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="rounded-lg border border-line bg-card px-5 py-2">
            {gens.error && !gens.data ? (
              <ErrorState error={gens.error} onRetry={gens.refresh} className="my-3" />
            ) : !gens.data ? (
              <ListSkeleton rows={5} />
            ) : gens.data.length === 0 ? (
              <EmptyState
                icon={Layers}
                className="my-3 border-0 bg-transparent p-2 sm:p-2"
                title={type ? "Rien de ce type pour l'instant" : "Rien à réviser pour l'instant"}
                description="Créez une révision à partir d'un de vos documents : il sera rangé ici."
                action={
                  nothingYet ? (
                    <Button asChild>
                      <Link href="/generate">Créer une révision</Link>
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <ul className="divide-y divide-line">
                {gens.data.map((g) => (
                  <GenerationRow key={g.id} g={g} courseTitle={courseTitle(g.course_id)} />
                ))}
              </ul>
            )}
          </div>
        </section>
      ) : (
        <section role="tabpanel" id="panel-attempts" aria-labelledby="tab-attempts">
          <div className="rounded-lg border border-line bg-card px-5 py-2">
            {attempts.error && !attempts.data ? (
              <ErrorState error={attempts.error} onRetry={attempts.refresh} className="my-3" />
            ) : !attempts.data ? (
              <ListSkeleton rows={5} />
            ) : attempts.data.length === 0 ? (
              <EmptyState
                icon={ClipboardCheck}
                className="my-3 border-0 bg-transparent p-2 sm:p-2"
                title="Pas encore de note"
                description="Terminez un quiz depuis l'onglet « À réviser » : votre note apparaîtra ici."
              />
            ) : (
              <ul className="divide-y divide-line">
                {attempts.data.map((a) => (
                  <li key={a.id}>
                    <Link href={`/attempts/${a.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-3 hover:bg-secondary/60">
                      <span className="min-w-0">
                        <span className="block truncate font-semibold text-ink">{genTitle(a.generation_id) ?? "Quiz"}</span>
                        <span className="block truncate text-sm text-muted-foreground">
                          {courseTitle(a.course_id) ? `${courseTitle(a.course_id)}, ` : ""}
                          {formatDateTime(a.submitted_at)}, {formatDuration(a.duration_seconds)}
                        </span>
                      </span>
                      <span className="flex shrink-0 items-center gap-3">
                        <span className="tabular hidden text-sm text-muted-foreground sm:inline">
                          {a.correct_count}/{a.total_count}
                        </span>
                        <ScoreBadge pct={attemptPercent(a)} />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      )}
    </>
  );
}
