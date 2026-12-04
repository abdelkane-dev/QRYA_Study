"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import * as m from "motion/react-m";
import { useReducedMotion } from "motion/react";
import { Check, Lightbulb, RotateCcw, Repeat2, Shuffle, Undo2 } from "lucide-react";
import type { FlashcardItem, FlashcardKind } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { SourceNote } from "./source-ref";

type Mark = "known" | "review";

const KIND_LABELS: Record<FlashcardKind, string> = {
  definition: "Définition",
  difference: "Différence",
  example: "Exemple",
  process: "Méthode",
  why: "Pourquoi",
};

interface SavedSession {
  deck: string[];
  pos: number;
  marks: Record<string, Mark>;
}

const storageKey = (generationId: string) => `qrya:flashcards:${generationId}`;

function shuffled<T>(list: T[]): T[] {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j]!, a[i]!];
  }
  return a;
}

/** Une séance sauvegardée n'est reprise que si elle ne contient que des cartes du paquet actuel. */
function readSession(generationId: string, ids: Set<string>): SavedSession | null {
  try {
    const raw = window.localStorage.getItem(storageKey(generationId));
    if (!raw) return null;
    const s = JSON.parse(raw) as SavedSession;
    if (!Array.isArray(s.deck) || !s.deck.length || !s.deck.every((id) => ids.has(id))) return null;
    if (typeof s.pos !== "number" || s.pos < 0 || !s.marks || typeof s.marks !== "object") return null;
    return s;
  } catch {
    return null;
  }
}

/**
 * Mode flashcards. Les marques « Je savais / À revoir » sont gardées dans ce navigateur
 * (localStorage, par contenu) : aucun endpoint de suivi des flashcards n'existe dans l'API.
 */
export function FlashcardDeck({
  items,
  docName,
  generationId,
}: {
  items: FlashcardItem[];
  docName: (id: string) => string | undefined;
  /** Sert de clé pour mémoriser la séance. Sans lui, rien n'est mémorisé. */
  generationId?: string;
}) {
  const reduce = useReducedMotion();
  // Séance précédente : lue une seule fois. Ce composant ne s'affiche qu'après le chargement des
  // données (côté navigateur), donc lire localStorage ici ne crée pas d'écart serveur/client.
  const [saved] = useState<SavedSession | null>(() =>
    generationId && typeof window !== "undefined" ? readSession(generationId, new Set(items.map((c) => c.id))) : null,
  );
  const resumable = Boolean(saved && (saved.pos > 0 || Object.keys(saved.marks).length));
  const [deck, setDeck] = useState<string[]>(() => (resumable ? saved!.deck : items.map((c) => c.id)));
  const [pos, setPos] = useState(() => (resumable ? Math.min(saved!.pos, saved!.deck.length) : 0));
  const [flipped, setFlipped] = useState(false);
  const [hintOpen, setHintOpen] = useState(false);
  const [marks, setMarks] = useState<Record<string, Mark>>(() => (resumable ? saved!.marks : {}));
  const [resumed, setResumed] = useState(resumable);
  const rootRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!generationId) return;
    try {
      window.localStorage.setItem(storageKey(generationId), JSON.stringify({ deck, pos, marks } satisfies SavedSession));
    } catch {
      /* stockage plein ou bloqué : on continue sans mémoriser */
    }
  }, [generationId, deck, pos, marks]);

  const byId = new Map(items.map((c) => [c.id, c]));
  const card = pos < deck.length ? byId.get(deck[pos] ?? "") : undefined;
  const known = deck.filter((id) => marks[id] === "known").length;
  const review = deck.filter((id) => marks[id] === "review").length;

  const mark = useCallback(
    (value: Mark) => {
      if (!card) return;
      setMarks((mk) => ({ ...mk, [card.id]: value }));
      setFlipped(false);
      setHintOpen(false);
      setPos((p) => p + 1);
    },
    [card],
  );

  function restart(ids: string[], keepMarks = false) {
    setDeck(ids);
    setPos(0);
    setFlipped(false);
    setHintOpen(false);
    if (!keepMarks) setMarks({});
    setResumed(false);
  }

  function shuffleRemaining() {
    setDeck((d) => [...d.slice(0, pos), ...shuffled(d.slice(pos))]);
    setFlipped(false);
    setHintOpen(false);
  }

  // Raccourcis clavier : Espace/Entrée retourne, flèches ou 1/2 notent.
  useEffect(() => {
    if (!card) return;
    function onKey(e: KeyboardEvent) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest("input, textarea, select, [contenteditable='true'], [role='tab']")) return;
      // Paquet caché (autre onglet de la fiche) : on ne réagit pas.
      if (!rootRef.current || rootRef.current.offsetParent === null) return;
      const onControl = Boolean(t?.closest("button, a, summary"));
      if ((e.key === " " || e.key === "Enter") && !onControl) {
        e.preventDefault();
        setFlipped((f) => !f);
      } else if (e.key === "ArrowLeft" || e.key === "1") {
        e.preventDefault();
        mark("review");
      } else if (e.key === "ArrowRight" || e.key === "2") {
        e.preventDefault();
        mark("known");
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, mark]);

  if (!card) {
    const reviewIds = deck.filter((id) => marks[id] === "review");
    return (
      <section aria-labelledby="deck-done" className="mx-auto max-w-xl rounded-xl border border-line bg-card p-6 sm:p-8">
        <h2 id="deck-done" className="text-lg font-bold">
          Paquet terminé
        </h2>
        <dl className="mt-4 grid grid-cols-2 gap-4">
          <div className="rounded-lg bg-success-soft p-4">
            <dt className="text-sm font-semibold text-success">Je savais</dt>
            <dd className="tabular mt-1 font-display text-3xl font-extrabold text-success">{known}</dd>
          </div>
          <div className="rounded-lg bg-warning-soft p-4">
            <dt className="text-sm font-semibold text-warning">À revoir</dt>
            <dd className="tabular mt-1 font-display text-3xl font-extrabold text-warning">{review}</dd>
          </div>
        </dl>
        <div className="mt-6 flex flex-wrap gap-2">
          {reviewIds.length ? (
            <Button onClick={() => restart(reviewIds)}>
              <Repeat2 aria-hidden="true" />
              {reviewIds.length > 1 ? `Revoir seulement les ${reviewIds.length} cartes à revoir` : "Revoir seulement la carte à revoir"}
            </Button>
          ) : null}
          <Button variant="outline" onClick={() => restart(items.map((c) => c.id))}>
            <RotateCcw aria-hidden="true" />
            Recommencer tout le paquet
          </Button>
        </div>
        {generationId ? (
          <p className="mt-4 text-sm text-muted-foreground">Votre séance est mémorisée sur cet appareil.</p>
        ) : null}
      </section>
    );
  }

  return (
    <section ref={rootRef} aria-label="Flashcards" className="mx-auto max-w-2xl">
      {resumed ? (
        <p className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-signal-soft px-3.5 py-2.5 text-sm text-ink" role="status">
          Vous reprenez votre séance précédente.
          <button type="button" onClick={() => restart(items.map((c) => c.id))} className="font-semibold text-signal underline underline-offset-2">
            Recommencer
          </button>
        </p>
      ) : null}

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="font-semibold text-ink">
          Carte <span className="tabular">{pos + 1}</span> sur <span className="tabular">{deck.length}</span>
        </span>
        <span className="tabular text-muted-foreground">
          {known} sue{known > 1 ? "s" : ""}, {review} à revoir
        </span>
      </div>
      <div
        role="progressbar"
        aria-label="Avancement du paquet"
        aria-valuemin={0}
        aria-valuemax={deck.length}
        aria-valuenow={pos}
        className="mb-5 h-1.5 overflow-hidden rounded-full bg-[#d6deea]"
      >
        <div className="h-full origin-left rounded-full bg-ink transition-transform motion-reduce:transition-none" style={{ transform: `scaleX(${pos / deck.length})` }} />
      </div>

      <button
        type="button"
        onClick={() => setFlipped((f) => !f)}
        aria-label={flipped ? "Carte retournée : verso affiché. Retourner au recto" : "Retourner la carte pour voir la réponse"}
        aria-pressed={flipped}
        className="block w-full rounded-xl text-left [perspective:1400px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal"
      >
        <m.div
          key={card.id}
          initial={false}
          animate={{ rotateY: flipped ? 180 : 0 }}
          transition={reduce ? { duration: 0 } : { duration: 0.45, ease: [0.3, 0.7, 0.2, 1] }}
          className="relative grid min-h-64 [transform-style:preserve-3d] sm:min-h-72"
        >
          <div className="col-start-1 row-start-1 flex flex-col rounded-xl border border-line bg-card p-6 [backface-visibility:hidden] sm:p-8">
            <span className="flex items-center justify-between gap-2 text-sm font-semibold text-muted-foreground">
              Recto
              {card.kind ? (
                <span className="rounded-full bg-secondary px-2.5 py-0.5 text-xs font-semibold text-ink">{KIND_LABELS[card.kind] ?? card.kind}</span>
              ) : null}
            </span>
            <p className="my-auto py-6 text-center font-display text-xl font-bold text-ink sm:text-2xl">{card.front}</p>
            <span className="text-center text-sm text-muted-foreground">Touchez ou appuyez sur Espace pour retourner</span>
          </div>
          <div
            className={cn(
              "col-start-1 row-start-1 flex flex-col rounded-xl border border-ink bg-ink p-6 text-white [backface-visibility:hidden] [transform:rotateY(180deg)] sm:p-8",
            )}
            aria-hidden={!flipped}
          >
            <span className="flex items-center justify-between gap-2 text-sm font-semibold text-[#a9b8d6]">
              Verso
              {card.kind ? <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-semibold text-white">{KIND_LABELS[card.kind] ?? card.kind}</span> : null}
            </span>
            <p className="my-auto py-6 text-center text-lg leading-relaxed sm:text-xl">{card.back}</p>
          </div>
        </m.div>
      </button>

      {!flipped && card.hint ? (
        <div className="mt-3">
          {hintOpen ? (
            <p className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning-soft px-3.5 py-2.5 text-sm text-ink" role="status">
              <Lightbulb className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
              <span>
                <span className="font-semibold">Indice : </span>
                {card.hint}
              </span>
            </p>
          ) : (
            <Button variant="outline" size="sm" onClick={() => setHintOpen(true)}>
              <Lightbulb aria-hidden="true" />
              Indice
            </Button>
          )}
        </div>
      ) : null}

      {flipped ? (
        <div className="mt-4">
          {card.explanation ? <p className="text-[#2b3850]">{card.explanation}</p> : null}
          <SourceNote source={card.source} docName={docName} />
        </div>
      ) : null}

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1">
          <Button
            variant="ghost"
            onClick={() => {
              setFlipped(false);
              setHintOpen(false);
              setPos((p) => Math.max(0, p - 1));
            }}
            disabled={pos === 0}
          >
            <Undo2 aria-hidden="true" />
            Carte précédente
          </Button>
          <Button variant="ghost" onClick={shuffleRemaining} disabled={deck.length - pos < 2}>
            <Shuffle aria-hidden="true" />
            Mélanger
          </Button>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => mark("review")} className="border-warning/40 text-warning hover:bg-warning-soft">
            <Repeat2 aria-hidden="true" />À revoir
          </Button>
          <Button onClick={() => mark("known")} className="bg-success hover:bg-[#0d6040]">
            <Check aria-hidden="true" />
            Je savais
          </Button>
        </div>
      </div>

      <p className="mt-4 text-xs text-muted-foreground">
        Raccourcis : <kbd className="rounded border border-line bg-secondary px-1.5 py-0.5 font-sans">Espace</kbd> retourner,{" "}
        <kbd className="rounded border border-line bg-secondary px-1.5 py-0.5 font-sans">←</kbd> ou{" "}
        <kbd className="rounded border border-line bg-secondary px-1.5 py-0.5 font-sans">1</kbd> à revoir,{" "}
        <kbd className="rounded border border-line bg-secondary px-1.5 py-0.5 font-sans">→</kbd> ou{" "}
        <kbd className="rounded border border-line bg-secondary px-1.5 py-0.5 font-sans">2</kbd> je savais.
      </p>
    </section>
  );
}
