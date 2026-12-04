"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Check,
  CheckSquare,
  Cpu,
  FileText,
  Globe,
  Layers,
  ListChecks,
  Loader2,
  PenLine,
  RotateCw,
  ScrollText,
  Sparkles,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import {
  ApiError,
  DIFFICULTY_LABELS,
  ITEM_TYPE_LABELS,
  api,
  engineLabel,
  errorMessage,
  type Difficulty,
  type EngineName,
  type ItemType,
} from "@/lib/api";
import { invalidate, useApi } from "@/lib/use-api";
import { resolveEngine, usePreferredEngine } from "@/lib/engine-preference";
import { cn, plural } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { Hint } from "@/components/hint";
import { useToast } from "@/components/toaster";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";

/** Les cinq types à la carte (la fiche complète les regroupe tous). */
const TYPES: Array<{ value: ItemType; icon: LucideIcon; text: string; defaultCount: number }> = [
  { value: "mcq", icon: ListChecks, text: "Une question, plusieurs choix, une seule bonne réponse.", defaultCount: 10 },
  { value: "true_false", icon: CheckSquare, text: "Des affirmations à juger : vrai ou faux ?", defaultCount: 10 },
  { value: "flashcard", icon: Layers, text: "Une notion au recto, son explication au verso.", defaultCount: 15 },
  { value: "summary", icon: ScrollText, text: "Les idées clés du cours, partie par partie.", defaultCount: 5 },
  { value: "open", icon: PenLine, text: "Vous rédigez la réponse, puis vous la comparez à la réponse attendue.", defaultCount: 5 },
];

/** Fiche de révision complète : ordre de création et quantités par défaut. */
const PACK_ORDER: ItemType[] = ["summary", "flashcard", "mcq", "true_false", "open"];
const PACK_DEFAULTS: Record<ItemType, number> = { summary: 5, flashcard: 12, mcq: 8, true_false: 6, open: 4 };
const PACK_STEP_NAMES: Record<ItemType, string> = {
  summary: "résumé",
  flashcard: "flashcards",
  mcq: "QCM",
  true_false: "vrai/faux",
  open: "questions ouvertes",
};

export type WizardMode = "pack" | ItemType;

type PackOutcome = { id?: string; error?: string; action?: string; quota?: boolean };

const DIFFICULTIES: Difficulty[] = ["easy", "medium", "hard"];
const QUICK_COUNTS = [5, 10, 20];
const STEP_TITLES = ["Document", "Type", "Réglages"] as const;

/** « 10 questions », « 1 carte », « 3 parties ». */
function unitLabel(type: ItemType, n: number): string {
  if (type === "flashcard") return plural(n, "carte", "cartes");
  if (type === "summary") return plural(n, "partie", "parties");
  return plural(n, "question", "questions");
}

/** Que faire après un échec, selon la cause. */
function nextAction(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return "Choisissez l'autre option dans « Générer avec », ou réessayez plus tard.";
    if (err.status === 429) return "Vous avez atteint la limite de générations : patientez, ou revenez demain si c'est votre quota du jour.";
    if (err.status === 504) return "Essayez avec moins de questions ou un seul document.";
    if (err.status === 502) return "Relancez la génération ; si cela se répète, essayez l'autre option de « Générer avec ».";
  }
  return "Vérifiez votre connexion, puis relancez.";
}

export function GenerateView({ initialCourseId, initialMode }: { initialCourseId: string; initialMode?: WizardMode }) {
  const router = useRouter();
  const { notify } = useToast();
  const courses = useApi("courses", () => api.courses());
  const engines = useApi("engines", api.engines);

  const [step, setStep] = useState(0);
  const [courseChoice, setCourseChoice] = useState(initialCourseId);
  // Un seul cours : il est choisi d'office.
  const courseId = courseChoice || (courses.data?.length === 1 ? courses.data[0]!.id : "");
  const docs = useApi(courseId ? `documents:${courseId}` : null, () => api.documents(courseId));
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  // Type choisi à l'avance (depuis la page d'un cours) : l'assistant saute l'étape « Type ».
  const [preselected] = useState(Boolean(initialMode));
  const [mode, setMode] = useState<WizardMode>(initialMode ?? "pack");
  const isPack = mode === "pack";
  const itemType: ItemType = isPack ? "mcq" : mode;
  const [count, setCount] = useState(() => (initialMode && initialMode !== "pack" ? TYPES.find((t) => t.value === initialMode)!.defaultCount : 10));
  const [packCounts, setPackCounts] = useState<Record<ItemType, number>>(PACK_DEFAULTS);
  const [pack, setPack] = useState<{ index: number; total: number; type: ItemType } | null>(null);
  const [outcomes, setOutcomes] = useState<Partial<Record<ItemType, PackOutcome>> | null>(null);
  const [retrying, setRetrying] = useState<ItemType | null>(null);
  const [difficulty, setDifficulty] = useState<Difficulty>("medium");
  const [section, setSection] = useState("");
  const [engineChoice, setEngineChoice] = useState<EngineName | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [failure, setFailure] = useState<{ message: string; action: string } | null>(null);

  const readyDocs = (docs.data ?? []).filter((d) => d.status === "ready");
  // Par défaut, tous les documents prêts sont choisis.
  const selectedIds = readyDocs.filter((d) => picked[d.id] ?? true).map((d) => d.id);

  // Par défaut : le choix « Générer avec » de la barre du haut ; modifiable ici pour cette fois.
  const preferred = usePreferredEngine();
  const engine = resolveEngine(engines.data, engineChoice ?? preferred) as EngineName | null;
  const preferredInfo = engines.data?.find((e) => e.name === (engineChoice ?? preferred));
  const anyAvailable = (engines.data ?? []).some((e) => e.available);

  useEffect(() => {
    if (!submitting) return;
    const t = window.setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => window.clearInterval(t);
  }, [submitting]);

  const packTypes = PACK_ORDER.filter((t) => packCounts[t] > 0);
  const canContinue = [
    Boolean(courseId && selectedIds.length),
    true,
    Boolean(engine && (isPack ? packTypes.length > 0 : count >= 1 && count <= 50)),
  ];

  /** Une génération d'un type, pour la fiche complète. Ne lève jamais : renvoie le résultat. */
  async function createOne(type: ItemType): Promise<PackOutcome> {
    try {
      const gen = await api.createGeneration({
        course_id: courseId,
        document_ids: selectedIds,
        item_type: type,
        count: packCounts[type],
        difficulty,
        engine: engine!,
        language: "fr",
      });
      if (gen.status === "failed") {
        return { error: gen.error_message || "Aucun contenu n'a été produit.", action: "Réessayez ce type, ou changez l'option « Générer avec »." };
      }
      return { id: gen.id };
    } catch (err) {
      return { error: errorMessage(err), action: nextAction(err), quota: err instanceof ApiError && err.status === 429 };
    }
  }

  async function generatePack() {
    if (!engine || !canContinue[0] || !canContinue[2]) return;
    setSubmitting(true);
    setElapsed(0);
    setFailure(null);
    setOutcomes(null);
    const done: Partial<Record<ItemType, PackOutcome>> = {};
    for (let i = 0; i < packTypes.length; i++) {
      const type = packTypes[i]!;
      setPack({ index: i, total: packTypes.length, type });
      const res = await createOne(type);
      done[type] = res;
      // Quota ou limite atteinte : inutile d'insister sur les types suivants.
      if (res.quota) break;
    }
    invalidate("generations");
    invalidate("dashboard");
    setPack(null);
    const results = Object.values(done);
    if (results.length === packTypes.length && results.every((r) => r.id)) {
      notify(`C'est prêt : fiche de révision en ${plural(packTypes.length, "partie", "parties")}.`);
      router.push(`/pack?ids=${packTypes.map((t) => done[t]!.id).join(",")}`);
      return;
    }
    setOutcomes(done);
    setSubmitting(false);
  }

  async function retryType(type: ItemType) {
    setRetrying(type);
    const res = await createOne(type);
    invalidate("generations");
    invalidate("dashboard");
    setOutcomes((o) => ({ ...o, [type]: res }));
    setRetrying(null);
  }

  function openPack() {
    const ids = packTypes.map((t) => outcomes?.[t]?.id).filter(Boolean);
    if (ids.length) router.push(`/pack?ids=${ids.join(",")}`);
  }

  async function generate() {
    if (isPack) return generatePack();
    if (!engine || !canContinue[0] || !canContinue[2]) return;
    setSubmitting(true);
    setElapsed(0);
    setFailure(null);
    try {
      const gen = await api.createGeneration({
        course_id: courseId,
        document_ids: selectedIds,
        item_type: itemType,
        count,
        difficulty,
        engine,
        section: section.trim() || undefined,
        language: "fr",
      });
      invalidate("generations");
      invalidate("dashboard");
      if (gen.status === "failed") {
        setFailure({
          message: gen.error_message || "Aucun contenu n'a été produit.",
          action: "Relancez la génération, ou essayez l'autre option de « Générer avec ».",
        });
        setSubmitting(false);
        return;
      }
      notify(`C'est prêt : ${plural(gen.item_count, "élément créé", "éléments créés")}.`);
      router.push(`/generations/${gen.id}`);
    } catch (err) {
      setFailure({ message: errorMessage(err), action: nextAction(err) });
      setSubmitting(false);
    }
  }

  if (courses.data && courses.data.length === 0) {
    return (
      <>
        <PageHeader title="Créer une révision" />
        <EmptyState
          icon={BookOpen}
          title="Il vous faut d'abord un cours"
          description="Les révisions (fiche complète, QCM, flashcards, résumé…) sont créées uniquement à partir de vos documents. Créez un cours, puis importez un fichier."
          action={
            <Button asChild>
              <Link href="/courses?new=1">Créer un cours</Link>
            </Button>
          }
        />
      </>
    );
  }

  if (outcomes && !retrying) {
    return (
      <PackOutcomes
        outcomes={outcomes}
        types={packTypes}
        retrying={retrying}
        onRetry={(t) => void retryType(t)}
        onOpen={openPack}
        onBack={() => {
          setOutcomes(null);
          setSubmitting(false);
        }}
      />
    );
  }
  if (outcomes && retrying) {
    return (
      <PackOutcomes outcomes={outcomes} types={packTypes} retrying={retrying} onRetry={() => {}} onOpen={openPack} onBack={() => {}} />
    );
  }
  if (submitting && pack) return <PackProgress pack={pack} elapsed={elapsed} engine={engine} types={packTypes} />;
  if (submitting) return <GeneratingState elapsed={elapsed} type={itemType} count={count} engine={engine} />;

  return (
    <>
      <PageHeader title="Créer une révision" description="Trois étapes, à partir de vos propres documents." />

      {/* Indicateur d'étapes : on peut revenir sur une étape déjà franchie. */}
      <nav aria-label="Étapes" className="mb-6">
        <ol className="flex items-center gap-2 sm:gap-3">
          {STEP_TITLES.map((title, i) => {
            const done = i < step;
            const current = i === step;
            return (
              <li key={title} className="flex flex-1 items-center gap-2 sm:gap-3">
                <button
                  type="button"
                  onClick={() => (done ? setStep(i) : undefined)}
                  disabled={!done}
                  aria-current={current ? "step" : undefined}
                  className="flex items-center gap-2 text-left disabled:cursor-default"
                >
                  <span
                    className={cn(
                      "tabular grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold",
                      done && "bg-success text-white",
                      current && "bg-signal text-white ring-4 ring-signal-soft",
                      !done && !current && "border-2 border-line text-muted-foreground",
                    )}
                    aria-hidden="true"
                  >
                    {done ? <Check className="size-4" strokeWidth={3} /> : i + 1}
                  </span>
                  <span className={cn("text-sm font-semibold", current || done ? "text-ink" : "text-muted-foreground")}>
                    <span className="sr-only">Étape {i + 1} : </span>
                    {title}
                    {done ? <span className="sr-only"> (terminée, modifier)</span> : null}
                  </span>
                </button>
                {i < STEP_TITLES.length - 1 ? (
                  <span aria-hidden="true" className={cn("h-0.5 flex-1 rounded-full", done ? "bg-success" : "bg-line")} />
                ) : null}
              </li>
            );
          })}
        </ol>
      </nav>

      <div className="rounded-2xl border border-line bg-card p-5 sm:p-8">
        <AnimatePresence mode="wait" initial={false}>
          <m.div
            key={step}
            initial={{ opacity: 0, x: 16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -16 }}
            transition={{ duration: 0.18, ease: "easeOut" }}
          >
            {step === 0 ? (
              <fieldset>
                <legend className="text-lg font-bold">Quels documents voulez-vous réviser ?</legend>
                {courses.error && !courses.data ? (
                  <ErrorState error={courses.error} onRetry={courses.refresh} className="mt-4" />
                ) : (
                  <div className="mt-5 space-y-5">
                    {courses.data && courses.data.length > 1 ? (
                      <div className="max-w-md space-y-1.5">
                        <Label htmlFor="course">Cours</Label>
                        <NativeSelect
                          id="course"
                          value={courseId}
                          onChange={(e) => {
                            setCourseChoice(e.target.value);
                            setPicked({});
                          }}
                        >
                          <option value="">Choisir un cours</option>
                          {courses.data.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.title}
                            </option>
                          ))}
                        </NativeSelect>
                      </div>
                    ) : !courses.data ? (
                      <Skeleton className="h-11 w-72" />
                    ) : (
                      <p className="text-muted-foreground">
                        Cours : <span className="font-semibold text-ink">{courses.data[0]?.title}</span>
                      </p>
                    )}

                    {courseId ? (
                      docs.error && !docs.data ? (
                        <ErrorState error={docs.error} onRetry={docs.refresh} />
                      ) : !docs.data ? (
                        <div className="space-y-2">
                          <Skeleton className="h-14 w-full" />
                          <Skeleton className="h-14 w-full" />
                        </div>
                      ) : readyDocs.length === 0 ? (
                        <div className="flex flex-col items-start gap-3 rounded-xl bg-warning-soft px-4 py-4 text-warning">
                          <p className="flex items-start gap-2">
                            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                            {(docs.data.length ?? 0) > 0
                              ? "Vos documents sont encore en cours de lecture, ou leur lecture a échoué."
                              : "Ce cours n'a pas encore de document."}
                          </p>
                          <Button variant="outline" size="sm" asChild>
                            <Link href={`/courses/${courseId}#importer`}>
                              {(docs.data.length ?? 0) > 0 ? "Voir mes documents" : "Importer un document"}
                            </Link>
                          </Button>
                        </div>
                      ) : (
                        <ul className="space-y-2" aria-label="Documents à utiliser">
                          {readyDocs.map((d) => {
                            const checked = picked[d.id] ?? true;
                            return (
                              <li key={d.id}>
                                <label
                                  className={cn(
                                    "flex min-h-14 cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
                                    checked ? "border-signal bg-signal-soft/60" : "border-line hover:bg-secondary/50",
                                  )}
                                >
                                  <input
                                    type="checkbox"
                                    className="size-[1.1rem] accent-[#2f5bea]"
                                    checked={checked}
                                    onChange={(e) => setPicked((p) => ({ ...p, [d.id]: e.target.checked }))}
                                  />
                                  <FileText className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                                  <span className="min-w-0 flex-1 truncate font-semibold text-ink">{d.original_filename}</span>
                                </label>
                              </li>
                            );
                          })}
                        </ul>
                      )
                    ) : null}
                  </div>
                )}
              </fieldset>
            ) : step === 1 ? (
              <fieldset>
                <legend className="text-lg font-bold">Que voulez-vous créer ?</legend>
                <div role="radiogroup" aria-label="Type de contenu" className="mt-5 grid gap-3 sm:grid-cols-2">
                  <TypeCard
                    active={isPack}
                    onSelect={() => setMode("pack")}
                    icon={Sparkles}
                    title="Fiche de révision complète"
                    badge="Recommandé"
                    text="Tout d'un coup : résumé, flashcards, QCM, vrai/faux et questions ouvertes. Une fiche prête à réviser."
                    className="sm:col-span-2"
                  />
                  {TYPES.map((t) => (
                    <TypeCard
                      key={t.value}
                      active={mode === t.value}
                      onSelect={() => {
                        setMode(t.value);
                        setCount(t.defaultCount);
                      }}
                      icon={t.icon}
                      title={ITEM_TYPE_LABELS[t.value]}
                      text={t.text}
                    />
                  ))}
                </div>
              </fieldset>
            ) : (
              <fieldset>
                <legend className="text-lg font-bold">{isPack ? "À quel niveau ?" : "Combien, et à quel niveau ?"}</legend>
                <div className="mt-5 grid gap-7">
                  {isPack ? (
                    <PackCounts counts={packCounts} onChange={setPackCounts} />
                  ) : (
                  <div>
                    <p className="text-sm font-semibold text-ink" id="count-label">
                      {itemType === "summary" ? "Nombre de parties" : itemType === "flashcard" ? "Nombre de cartes" : "Nombre de questions"}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2" role="group" aria-labelledby="count-label">
                      {QUICK_COUNTS.map((n) => (
                        <button
                          key={n}
                          type="button"
                          aria-pressed={count === n}
                          onClick={() => setCount(n)}
                          className={cn(
                            "tabular h-10 min-w-12 rounded-full border px-4 text-sm font-semibold transition-colors",
                            count === n ? "border-ink bg-ink text-white" : "border-input text-ink hover:bg-secondary",
                          )}
                        >
                          {n}
                        </button>
                      ))}
                      <label htmlFor="count" className="sr-only">
                        Autre nombre (1 à 50)
                      </label>
                      <Input
                        id="count"
                        type="number"
                        inputMode="numeric"
                        min={1}
                        max={50}
                        value={count}
                        onChange={(e) => setCount(Math.max(0, Math.min(50, Number(e.target.value) || 0)))}
                        className="tabular h-10 w-20"
                      />
                      <span className="text-sm text-muted-foreground">entre 1 et 50</span>
                    </div>
                  </div>
                  )}

                  <div>
                    <p className="text-sm font-semibold text-ink" id="difficulty-label">
                      Difficulté
                    </p>
                    <div role="radiogroup" aria-labelledby="difficulty-label" className="mt-2 inline-flex rounded-full border border-input p-1">
                      {DIFFICULTIES.map((d) => (
                        <label
                          key={d}
                          className={cn(
                            "cursor-pointer rounded-full px-4 py-1.5 text-sm font-semibold transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
                            difficulty === d ? "bg-ink text-white" : "text-muted-foreground hover:text-ink",
                          )}
                        >
                          <input
                            type="radio"
                            name="difficulty"
                            value={d}
                            checked={difficulty === d}
                            onChange={() => setDifficulty(d)}
                            className="sr-only"
                          />
                          {DIFFICULTY_LABELS[d]}
                        </label>
                      ))}
                    </div>
                  </div>

                  {!isPack ? (
                  <details className="group" open={section ? true : undefined}>
                    <summary className="cursor-pointer text-sm font-semibold text-signal">Cibler un chapitre (facultatif)</summary>
                    <div className="mt-3 max-w-md space-y-1.5">
                      <Label htmlFor="section">Chapitre ou partie</Label>
                      <Input
                        id="section"
                        value={section}
                        onChange={(e) => setSection(e.target.value)}
                        maxLength={200}
                        placeholder="Ex. Chapitre 3, Tests d'hypothèses"
                      />
                      <p className="text-xs text-muted-foreground">Laissez vide pour couvrir tout le document.</p>
                    </div>
                  </details>
                  ) : null}

                  <EngineChoice
                    engines={engines.data}
                    error={engines.error}
                    onRetry={engines.refresh}
                    current={engine}
                    onChoose={setEngineChoice}
                  />

                  <p className="rounded-xl bg-secondary/60 px-4 py-3 text-sm text-ink">
                    {isPack
                      ? `La fiche complète utilise ${plural(packTypes.length, "génération", "générations")} de votre quota du jour (une par partie).`
                      : "Chaque création utilise 1 génération de votre quota du jour."}
                  </p>

                  {preferredInfo && !preferredInfo.available && engine ? (
                    <p className="text-sm text-muted-foreground">
                      {engineLabel(preferredInfo.name)} est indisponible
                      {preferredInfo.reason ? ` (${preferredInfo.reason})` : ""} : {engineLabel(engine)} sera utilisée.
                    </p>
                  ) : null}
                  {engines.data && !anyAvailable ? (
                    <div role="alert" className="rounded-xl border border-warning/30 bg-warning-soft px-4 py-4 text-warning">
                      <p className="flex items-center gap-2 font-semibold">
                        <AlertTriangle className="size-4" aria-hidden="true" />
                        La génération est indisponible pour le moment.
                      </p>
                      <p className="mt-1 text-sm">
                        QRYA n&apos;invente jamais de contenu : il faut qu&apos;une des options de « Générer avec » soit en service.
                        Réessayez dans quelques minutes ; si cela dure, prévenez la personne qui gère QRYA.
                      </p>
                      <Button variant="outline" size="sm" className="mt-3" onClick={() => void engines.refresh()}>
                        <RotateCw aria-hidden="true" />
                        Vérifier à nouveau
                      </Button>
                    </div>
                  ) : null}
                </div>
              </fieldset>
            )}
          </m.div>
        </AnimatePresence>

        {failure ? (
          <div role="alert" className="mt-6 rounded-xl border border-danger/25 bg-danger-soft px-4 py-3.5 text-sm text-danger">
            <p className="font-semibold">La génération n&apos;a pas abouti. {failure.message}</p>
            <p className="mt-1 text-[#5b2620]">{failure.action}</p>
          </div>
        ) : null}

        <div className="mt-8 flex flex-col-reverse gap-3 border-t border-line pt-6 sm:flex-row sm:items-center sm:justify-between">
          {step > 0 ? (
            <Button variant="ghost" onClick={() => setStep(step - 1)}>
              <ArrowLeft aria-hidden="true" />
              Retour
            </Button>
          ) : (
            <span className="hidden sm:block" />
          )}
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
            {step === 2 && canContinue[0] ? (
              <p className="text-sm text-muted-foreground sm:text-right" aria-live="polite">
                {isPack ? `Fiche complète (${plural(packTypes.length, "partie", "parties")})` : `${ITEM_TYPE_LABELS[itemType]} : ${unitLabel(itemType, count)}`}
                , niveau {DIFFICULTY_LABELS[difficulty].toLowerCase()}, {plural(selectedIds.length, "document", "documents")}
              </p>
            ) : null}
            {step < 2 ? (
              <Button size="lg" onClick={() => setStep(step === 0 && preselected ? 2 : step + 1)} disabled={!canContinue[step]}>
                Continuer
              </Button>
            ) : (
              <Button size="lg" onClick={generate} disabled={!canContinue[0] || !canContinue[2]}>
                <Sparkles aria-hidden="true" />
                {failure ? "Relancer" : isPack ? "Créer la fiche" : "Générer"}
              </Button>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

function EngineChoice({
  engines,
  error,
  onRetry,
  current,
  onChoose,
}: {
  engines: Array<{ name: string; available: boolean; reason?: string | null }> | undefined;
  error: unknown;
  onRetry: () => void;
  current: string | null;
  onChoose: (name: EngineName) => void;
}) {
  if (error && !engines) return <ErrorState error={error} onRetry={onRetry} title="Impossible de savoir si la génération est disponible" />;
  if (!engines) return <Skeleton className="h-10 w-72" />;
  return (
    <div>
      <p className="flex items-center gap-2 text-sm font-semibold text-ink" id="engine-label">
        Générer avec
        <Hint label="Générer avec" align="start">
          Deux façons de créer vos questions, toujours à partir de vos documents. Le choix fait dans la barre du haut est repris
          ici ; vous pouvez le changer pour cette fois.
        </Hint>
      </p>
      <div role="radiogroup" aria-labelledby="engine-label" className="mt-2 flex flex-wrap gap-2">
        {engines.map((e) => {
          const active = current === e.name;
          const Icon = e.name === "custom" ? Cpu : Globe;
          return (
            <label
              key={e.name}
              title={e.available ? undefined : `Indisponible : ${e.reason || "pour le moment"}`}
              className={cn(
                "inline-flex h-10 items-center gap-2 rounded-full border px-4 text-sm font-semibold transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
                !e.available
                  ? "cursor-not-allowed border-dashed border-input text-[#6b7891]"
                  : active
                    ? "cursor-pointer border-ink bg-ink text-white"
                    : "cursor-pointer border-input text-ink hover:bg-secondary",
              )}
            >
              <input
                type="radio"
                name="engine"
                value={e.name}
                checked={active}
                disabled={!e.available}
                onChange={() => onChoose(e.name as EngineName)}
                className="sr-only"
              />
              <Icon className="size-4" aria-hidden="true" />
              {engineLabel(e.name)}
              {!e.available ? <span className="font-normal">(indisponible)</span> : null}
            </label>
          );
        })}
      </div>
      {engines.some((e) => !e.available && e.reason) ? (
        <ul className="mt-2 space-y-0.5 text-xs text-muted-foreground">
          {engines
            .filter((e) => !e.available)
            .map((e) => (
              <li key={e.name}>
                {engineLabel(e.name)} : {e.reason || "indisponible pour le moment"}.
              </li>
            ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Écran d'attente : ce qui se passe, depuis combien de temps, sans fausse barre de progression. */
function GeneratingState({ elapsed, type, count, engine }: { elapsed: number; type: ItemType; count: number; engine: string | null }) {
  return (
    <section aria-busy="true" aria-live="polite" className="mx-auto mt-6 max-w-xl rounded-2xl border border-line bg-card p-8 text-center sm:p-12">
      <span className="mx-auto grid size-14 place-items-center rounded-full bg-signal-soft text-signal">
        <Loader2 className="size-7 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      </span>
      <h1 className="mt-6 text-2xl font-extrabold">Création en cours…</h1>
      <p className="mx-auto mt-2 max-w-md leading-relaxed text-muted-foreground">
        {ITEM_TYPE_LABELS[type]}, {unitLabel(type, count)} : QRYA lit les passages de votre document, rédige le contenu puis vérifie chaque source.
        Cela prend en général moins d&apos;une minute.
      </p>
      <p className="tabular mt-6 text-sm font-semibold text-ink">
        {elapsed < 60 ? `${elapsed} s` : `${Math.floor(elapsed / 60)} min ${elapsed % 60} s`}
        {engine ? <span className="font-normal text-muted-foreground"> avec {engineLabel(engine)}</span> : null}
      </p>
      <p className="mt-2 text-sm text-muted-foreground">
        {elapsed < 45 ? "Gardez cette page ouverte." : "C'est un peu plus long que d'habitude. Gardez cette page ouverte : la réponse arrive au plus tard au bout de 3 minutes."}
      </p>
    </section>
  );
}

function TypeCard({
  active,
  onSelect,
  icon: Icon,
  title,
  text,
  badge,
  className,
}: {
  active: boolean;
  onSelect: () => void;
  icon: LucideIcon;
  title: string;
  text: string;
  badge?: string;
  className?: string;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-4 rounded-xl border p-4 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
        active ? "border-signal bg-signal-soft/60" : "border-line hover:bg-secondary/50",
        className,
      )}
    >
      <input type="radio" name="item_type" checked={active} onChange={onSelect} className="sr-only" />
      <span aria-hidden="true" className={cn("grid size-10 shrink-0 place-items-center rounded-lg", active ? "bg-signal text-white" : "bg-secondary text-ink")}>
        <Icon className="size-5" />
      </span>
      <span className="min-w-0">
        <span className="flex flex-wrap items-center gap-2 font-semibold text-ink">
          {title}
          {badge ? <span className="rounded-full bg-success-soft px-2 py-0.5 text-xs font-semibold text-success">{badge}</span> : null}
          {active ? <Check className="size-4 text-signal" aria-label="Choisi" /> : null}
        </span>
        <span className="mt-0.5 block text-sm leading-relaxed text-muted-foreground">{text}</span>
      </span>
    </label>
  );
}

/** Quantités de la fiche complète : valeurs par défaut, modifiables dans un panneau replié. */
function PackCounts({ counts, onChange }: { counts: Record<ItemType, number>; onChange: (c: Record<ItemType, number>) => void }) {
  return (
    <div>
      <p className="text-sm font-semibold text-ink">Contenu de la fiche</p>
      <p className="mt-1 text-sm text-muted-foreground">
        {PACK_ORDER.filter((t) => counts[t] > 0)
          .map((t) => {
            const n = counts[t];
            if (t === "summary") return plural(n, "partie de résumé", "parties de résumé");
            if (t === "flashcard") return plural(n, "flashcard", "flashcards");
            if (t === "mcq") return `${n} QCM`;
            if (t === "true_false") return `${n} vrai/faux`;
            return plural(n, "question ouverte", "questions ouvertes");
          })
          .join(", ")}
        .
      </p>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-semibold text-signal">Personnaliser les quantités</summary>
        <div className="mt-3 grid max-w-md gap-3 sm:grid-cols-2">
          {PACK_ORDER.map((t) => (
            <div key={t} className="space-y-1.5">
              <Label htmlFor={`pack-${t}`}>{ITEM_TYPE_LABELS[t]}</Label>
              <Input
                id={`pack-${t}`}
                type="number"
                inputMode="numeric"
                min={0}
                max={50}
                value={counts[t]}
                onChange={(e) => onChange({ ...counts, [t]: Math.max(0, Math.min(50, Number(e.target.value) || 0)) })}
                className="tabular h-10 w-24"
              />
            </div>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted-foreground">Mettez 0 pour ne pas créer une partie (elle ne consomme alors pas de quota).</p>
      </details>
    </div>
  );
}

/** Progression de la fiche complète : une étape à la fois, annoncée aux lecteurs d'écran. */
function PackProgress({
  pack,
  elapsed,
  engine,
  types,
}: {
  pack: { index: number; total: number; type: ItemType };
  elapsed: number;
  engine: string | null;
  types: ItemType[];
}) {
  return (
    <section aria-busy="true" className="mx-auto mt-6 max-w-xl rounded-2xl border border-line bg-card p-8 sm:p-12">
      <div className="text-center">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-signal-soft text-signal">
          <Loader2 className="size-7 animate-spin motion-reduce:animate-none" aria-hidden="true" />
        </span>
        <h1 className="mt-6 text-2xl font-extrabold">Création de votre fiche…</h1>
        <p aria-live="polite" className="mt-2 font-semibold text-ink">
          Étape {pack.index + 1} sur {pack.total} : {PACK_STEP_NAMES[pack.type]}…
        </p>
      </div>
      <ol className="mx-auto mt-6 max-w-xs space-y-2 text-sm">
        {types.map((t, i) => {
          const state = i < pack.index ? "done" : i === pack.index ? "current" : "todo";
          return (
            <li key={t} className="flex items-center gap-2.5">
              <span
                aria-hidden="true"
                className={cn(
                  "grid size-5 place-items-center rounded-full text-white",
                  state === "done" ? "bg-success" : state === "current" ? "bg-signal" : "border border-line",
                )}
              >
                {state === "done" ? <Check className="size-3" strokeWidth={3} /> : null}
              </span>
              <span className={cn(state === "todo" ? "text-muted-foreground" : "font-semibold text-ink")}>
                {ITEM_TYPE_LABELS[t]}
                <span className="sr-only">{state === "done" ? " : terminé" : state === "current" ? " : en cours" : " : à venir"}</span>
              </span>
            </li>
          );
        })}
      </ol>
      <p className="tabular mt-6 text-center text-sm font-semibold text-ink">
        {elapsed < 60 ? `${elapsed} s` : `${Math.floor(elapsed / 60)} min ${elapsed % 60} s`}
        {engine ? <span className="font-normal text-muted-foreground"> avec {engineLabel(engine)}</span> : null}
      </p>
      <p className="mt-2 text-center text-sm text-muted-foreground">Gardez cette page ouverte : la fiche demande quelques minutes en tout.</p>
    </section>
  );
}

/** Résultat d'une fiche incomplète : ce qui est prêt, ce qui a échoué, et comment réessayer. */
function PackOutcomes({
  outcomes,
  types,
  retrying,
  onRetry,
  onOpen,
  onBack,
}: {
  outcomes: Partial<Record<ItemType, PackOutcome>>;
  types: ItemType[];
  retrying: ItemType | null;
  onRetry: (t: ItemType) => void;
  onOpen: () => void;
  onBack: () => void;
}) {
  const okCount = types.filter((t) => outcomes[t]?.id).length;
  const quota = types.some((t) => outcomes[t]?.quota);
  const allDone = okCount === types.length;
  return (
    <section aria-labelledby="pack-result" className="mx-auto mt-6 max-w-2xl rounded-2xl border border-line bg-card p-6 sm:p-9">
      <h1 id="pack-result" className="text-2xl font-extrabold">
        {allDone ? "Votre fiche est prête" : okCount ? "Votre fiche est incomplète" : "La fiche n'a pas pu être créée"}
      </h1>
      {quota ? (
        <p role="alert" className="mt-3 rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          La limite de générations est atteinte : la création s&apos;est arrêtée. Les parties déjà créées sont conservées ; vous pourrez
          créer le reste plus tard (revenez demain si c&apos;est votre quota du jour).
        </p>
      ) : null}
      <ul className="mt-5 divide-y divide-line rounded-xl border border-line">
        {types.map((t) => {
          const o = outcomes[t];
          const isRetrying = retrying === t;
          return (
            <li key={t} className="flex flex-wrap items-start gap-3 px-4 py-3">
              <span aria-hidden="true" className="mt-0.5">
                {isRetrying ? (
                  <Loader2 className="size-5 animate-spin text-signal motion-reduce:animate-none" />
                ) : o?.id ? (
                  <Check className="size-5 text-success" strokeWidth={3} />
                ) : o ? (
                  <X className="size-5 text-danger" strokeWidth={3} />
                ) : (
                  <span className="block size-5 rounded-full border border-line" />
                )}
              </span>
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-ink">
                  {ITEM_TYPE_LABELS[t]}
                  <span className="font-normal text-muted-foreground">
                    {" : "}
                    {isRetrying ? "nouvelle tentative…" : o?.id ? "créé" : o?.quota ? "non créé (limite atteinte)" : o ? "échec" : "non créé"}
                  </span>
                </p>
                {o && !o.id ? (
                  <p className="mt-0.5 text-sm text-danger">
                    {o.error} {o.action}
                  </p>
                ) : null}
              </div>
              {!o?.id && !isRetrying ? (
                <Button variant="outline" size="sm" onClick={() => onRetry(t)} disabled={Boolean(retrying)}>
                  <RotateCw aria-hidden="true" />
                  Réessayer ce type
                </Button>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="mt-6 flex flex-wrap gap-2">
        {okCount > 0 ? (
          <Button size="lg" onClick={onOpen} disabled={Boolean(retrying)}>
            Ouvrir la fiche{allDone ? "" : " (parties prêtes)"}
          </Button>
        ) : null}
        <Button variant="ghost" size="lg" onClick={onBack} disabled={Boolean(retrying)}>
          <ArrowLeft aria-hidden="true" />
          Modifier les réglages
        </Button>
      </div>
    </section>
  );
}
