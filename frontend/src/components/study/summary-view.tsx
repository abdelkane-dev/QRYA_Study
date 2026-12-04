"use client";

import { useState } from "react";
import { BookOpen, Check, Copy, List, Printer } from "lucide-react";
import type { SummaryItem } from "@/lib/api";
import { plural } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { SourceNote } from "./source-ref";

/** Texte brut du résumé, prêt à coller dans un document. */
function toPlainText(sections: SummaryItem[]): string {
  return sections
    .map((s) => {
      const parts = [s.heading, "", s.content];
      if (s.bullet_points.length) parts.push("", "À retenir :", ...s.bullet_points.map((b) => `- ${b}`));
      if (s.key_terms?.length) parts.push("", "Termes clés :", ...s.key_terms.map((t) => `- ${t.term} : ${t.definition}`));
      return parts.join("\n");
    })
    .join("\n\n");
}

/** ~200 mots par minute en lecture d'étude. */
function readingMinutes(sections: SummaryItem[]): number {
  const words = toPlainText(sections).split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 200));
}

/** Affichage d'un résumé : sections ordonnées, lecture confortable (mesure < 70 caractères). */
export function SummaryView({ items, docName }: { items: SummaryItem[]; docName: (id: string) => string | undefined }) {
  const sorted = [...items].sort((a, b) => a.position - b.position);
  const [copied, setCopied] = useState<"ok" | "error" | null>(null);
  const minutes = readingMinutes(sorted);

  async function copy() {
    try {
      await navigator.clipboard.writeText(toPlainText(sorted));
      setCopied("ok");
    } catch {
      setCopied("error");
    }
    window.setTimeout(() => setCopied(null), 3000);
  }

  const toc =
    sorted.length > 2 ? (
      <ol className="space-y-1.5 border-l border-line text-sm">
        {sorted.map((s) => (
          <li key={s.id}>
            <a href={`#section-${s.id}`} className="-ml-px block border-l-2 border-transparent py-1 pl-3 text-[#3c4a63] hover:border-signal hover:text-ink">
              {s.heading}
            </a>
          </li>
        ))}
      </ol>
    ) : null;

  return (
    <div className="grid gap-x-8 gap-y-5 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <div className="print-hide flex flex-wrap items-center gap-2 lg:col-start-2">
        <p className="mr-auto flex items-center gap-1.5 text-sm text-muted-foreground">
          <BookOpen className="size-4" aria-hidden="true" />
          Lecture : environ {plural(minutes, "minute", "minutes")}
        </p>
        <Button variant="outline" size="sm" onClick={() => void copy()}>
          {copied === "ok" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          Copier le résumé
        </Button>
        <Button variant="outline" size="sm" onClick={() => window.print()}>
          <Printer aria-hidden="true" />
          Imprimer / PDF
        </Button>
        <span role="status" className="sr-only">
          {copied === "ok" ? "Résumé copié dans le presse-papiers." : copied === "error" ? "La copie a échoué." : ""}
        </span>
        {copied === "error" ? <span className="text-sm text-danger">La copie a échoué : sélectionnez le texte à la main.</span> : null}
      </div>

      {toc ? (
        <>
          {/* Mobile : sommaire repliable */}
          <details className="print-hide rounded-lg border border-line bg-card px-4 py-3 lg:hidden">
            <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-semibold text-ink">
              <List className="size-4 text-muted-foreground" aria-hidden="true" />
              Sommaire ({sorted.length} parties)
            </summary>
            <nav aria-label="Sommaire du résumé" className="mt-3">
              {toc}
            </nav>
          </details>
          <nav aria-label="Sommaire du résumé (grand écran)" className="print-hide hidden lg:col-start-1 lg:row-span-2 lg:row-start-1 lg:block">
            <div className="sticky top-20">
              <p className="text-sm font-semibold text-muted-foreground">Sommaire</p>
              <div className="mt-2">{toc}</div>
            </div>
          </nav>
        </>
      ) : null}

      <article className="measure space-y-6 lg:col-start-2">
        {sorted.map((s) => (
          <section key={s.id} id={`section-${s.id}`} className="print-flat scroll-mt-20 rounded-lg border border-line bg-card p-5 sm:p-7">
            <h2 className="text-xl font-bold">{s.heading}</h2>
            <p className="mt-3 whitespace-pre-line leading-relaxed text-[#22304a]">{s.content}</p>

            {s.bullet_points.length ? (
              <div className="mt-5 rounded-lg border border-signal/25 bg-signal-soft/60 px-4 py-4">
                <h3 className="text-base font-bold">À retenir</h3>
                <ul className="mt-2 space-y-2">
                  {s.bullet_points.map((b) => (
                    <li key={b} className="flex gap-3 leading-relaxed text-[#22304a]">
                      <span aria-hidden="true" className="mt-[0.6em] size-1.5 shrink-0 rounded-full bg-signal" />
                      {b}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {s.key_terms?.length ? (
              <div className="mt-5">
                <h3 className="text-base font-bold">Termes clés</h3>
                <dl className="mt-2 divide-y divide-line">
                  {s.key_terms.map((t) => (
                    <div key={t.term} className="py-2 sm:grid sm:grid-cols-[10rem_1fr] sm:gap-4">
                      <dt className="font-semibold text-ink">{t.term}</dt>
                      <dd className="leading-relaxed text-[#22304a]">{t.definition}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            ) : null}

            <SourceNote source={s.source} docName={docName} />
          </section>
        ))}
      </article>
    </div>
  );
}
