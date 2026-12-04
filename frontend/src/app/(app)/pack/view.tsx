"use client";

import Link from "next/link";
import { useId, useRef, useState } from "react";
import { ArrowLeft, ExternalLink, Sparkles } from "lucide-react";
import { ITEM_TYPE_LABELS, api, engineLabel, type Generation, type ItemType } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { GenerationBody } from "@/components/study/generation-body";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Ordre des onglets : de la lecture à l'évaluation. */
const ORDER: ItemType[] = ["summary", "flashcard", "mcq", "true_false", "open"];
const TAB_LABELS: Record<ItemType, string> = {
  summary: "Résumé",
  flashcard: "Flashcards",
  mcq: "QCM",
  true_false: "Vrai/faux",
  open: "Questions ouvertes",
};

type Loaded = { id: string; gen: Generation };

export function PackView({ ids }: { ids: string[] }) {
  const key = ids.join(",");
  const tabsId = useId();
  const [active, setActive] = useState<ItemType | null>(null);
  const [visited, setVisited] = useState<Set<ItemType>>(new Set());
  const tabRefs = useRef<Partial<Record<ItemType, HTMLButtonElement | null>>>({});

  // Un seul chargement pour connaître le type de chaque contenu ; chaque onglet charge ensuite son propre contenu.
  const pack = useApi(ids.length ? `pack:${key}` : null, async () => {
    const results = await Promise.allSettled(ids.map((id) => api.generation(id, { hideAnswers: true })));
    const ok: Loaded[] = [];
    let failed = 0;
    results.forEach((r, i) => {
      if (r.status === "fulfilled") ok.push({ id: ids[i]!, gen: r.value });
      else failed += 1;
    });
    return { ok, failed };
  });
  const first = pack.data?.ok[0]?.gen;
  const docs = useApi(first ? `documents:${first.course_id}` : null, () => api.documents(first!.course_id));
  const course = useApi(first ? `course:${first.course_id}` : null, () => api.course(first!.course_id));
  const docName = (id: string) => docs.data?.find((d) => d.id === id)?.original_filename;

  const back = (
    <Link
      href={first ? `/courses/${first.course_id}` : "/history"}
      className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted-foreground hover:text-ink"
    >
      <ArrowLeft className="size-4" aria-hidden="true" />
      {first ? "Retour au cours" : "Réviser"}
    </Link>
  );

  if (ids.length === 0) {
    return (
      <>
        <PageHeader title="Votre fiche de révision" back={back} />
        <EmptyState
          icon={Sparkles}
          title="Aucune fiche à afficher"
          description="Ce lien ne contient pas de révision valide. Créez une fiche complète à partir d'un de vos cours."
          action={
            <Button asChild>
              <Link href="/generate?mode=pack">Créer une fiche de révision</Link>
            </Button>
          }
        />
      </>
    );
  }

  if (pack.error && !pack.data) {
    return (
      <>
        <PageHeader title="Votre fiche de révision" back={back} />
        <ErrorState error={pack.error} onRetry={pack.refresh} title="La fiche n'a pas pu être chargée" />
      </>
    );
  }

  if (!pack.data) {
    return (
      <div aria-busy="true" aria-label="Chargement">
        <Skeleton className="h-8 w-72 max-w-full" />
        <Skeleton className="mt-6 h-10 w-full max-w-xl" />
        <Skeleton className="mx-auto mt-8 h-80 max-w-3xl rounded-xl" />
      </div>
    );
  }

  const byType = new Map<ItemType, Loaded>();
  for (const l of pack.data.ok) if (!byType.has(l.gen.item_type)) byType.set(l.gen.item_type, l);
  const tabs = ORDER.filter((t) => byType.has(t));

  if (tabs.length === 0) {
    return (
      <>
        <PageHeader title="Votre fiche de révision" back={back} />
        <ErrorState error="Aucun contenu de cette fiche n'a pu être chargé : il a peut-être été supprimé." title="Fiche introuvable" />
      </>
    );
  }

  const current = active && byType.has(active) ? active : tabs[0]!;
  const mounted = new Set([...visited, current]);

  function select(t: ItemType, focus = false) {
    setActive(t);
    setVisited((v) => new Set(v).add(t));
    if (focus) tabRefs.current[t]?.focus();
  }

  function onKey(e: React.KeyboardEvent, i: number) {
    const move = (n: number) => {
      e.preventDefault();
      select(tabs[(n + tabs.length) % tabs.length]!, true);
    };
    if (e.key === "ArrowRight") move(i + 1);
    else if (e.key === "ArrowLeft") move(i - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(tabs.length - 1);
  }

  const missing = pack.data.failed;

  return (
    <>
      <PageHeader
        back={back}
        title="Votre fiche de révision"
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {course.data ? <span className="font-semibold text-ink">{course.data.title}</span> : null}
            {first ? <span>{engineLabel(first.engine)}</span> : null}
            <span>{tabs.length} {tabs.length > 1 ? "parties" : "partie"}</span>
          </span>
        }
      />

      {missing > 0 ? (
        <p role="status" className="mb-5 rounded-lg border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          {missing > 1 ? `${missing} parties de cette fiche n'ont pas pu être chargées.` : "Une partie de cette fiche n'a pas pu être chargée."}{" "}
          Rechargez la page, ou recréez-la depuis votre cours.
        </p>
      ) : null}

      <div className="print-hide -mx-1 overflow-x-auto px-1">
        <div role="tablist" aria-label="Parties de la fiche" className="flex min-w-max gap-1 border-b border-line">
          {tabs.map((t, i) => {
            const selected = t === current;
            return (
              <button
                key={t}
                ref={(el) => {
                  tabRefs.current[t] = el;
                }}
                type="button"
                role="tab"
                id={`${tabsId}-tab-${t}`}
                aria-selected={selected}
                aria-controls={`${tabsId}-panel-${t}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => select(t)}
                onKeyDown={(e) => onKey(e, i)}
                className={cn(
                  "-mb-px h-11 whitespace-nowrap border-b-[3px] px-4 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-signal",
                  selected ? "border-signal text-ink" : "border-transparent text-muted-foreground hover:text-ink",
                )}
              >
                {TAB_LABELS[t]}
              </button>
            );
          })}
        </div>
      </div>

      {tabs.map((t) => {
        const l = byType.get(t)!;
        return (
          <div
            key={t}
            role="tabpanel"
            id={`${tabsId}-panel-${t}`}
            aria-labelledby={`${tabsId}-tab-${t}`}
            hidden={t !== current}
            tabIndex={0}
            className="mt-6 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-signal"
          >
            {mounted.has(t) ? (
              <>
                <p className="print-hide mb-5 text-sm">
                  <Link href={`/generations/${l.id}`} className="inline-flex items-center gap-1.5 font-semibold text-signal hover:underline">
                    <ExternalLink className="size-4" aria-hidden="true" />
                    Ouvrir seul : {ITEM_TYPE_LABELS[t]}
                  </Link>
                </p>
                <GenerationBody generationId={l.id} docName={docName} />
              </>
            ) : null}
          </div>
        );
      })}
    </>
  );
}
