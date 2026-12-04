"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { ArrowLeft, ArrowRight, CheckCircle2, Clock, Loader2, MinusCircle, RotateCcw, XCircle } from "lucide-react";
import {
  api,
  attemptPercent,
  errorMessage,
  type Attempt,
  type AttemptAnswer,
  mcqCorrectAnswers,
  toAnswerList,
  type McqItem,
  type QuizItem,
} from "@/lib/api";
import { invalidate } from "@/lib/use-api";
import { cn, formatDuration, nowIso, nowMs, plural } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { scoreTone } from "@/components/score";
import { SourceNote } from "./source-ref";

type Answer = string | boolean | string[];
type Verdict = "correct" | "incorrect" | "pending";

function promptOf(item: QuizItem): string {
  return item.type === "true_false" ? item.statement : item.question;
}

/** Correction locale immédiate (l'API refait la correction officielle à la fin). */
function localVerdict(item: QuizItem, answer: Answer | undefined, self?: "correct" | "incorrect"): Verdict {
  if (item.type === "open") return self ?? "pending";
  if (answer === undefined || item.correct_answer === undefined) return "pending";
  if (item.type === "mcq") {
    const right = mcqCorrectAnswers(item);
    if (!right) return "pending";
    // Tout-ou-rien : l'ensemble coché doit être exactement l'ensemble des bonnes réponses.
    const given = new Set(toAnswerList(answer).map((t) => t.trim()));
    const expected = new Set(right.map((t) => t.trim()));
    return given.size === expected.size && [...given].every((t) => expected.has(t)) ? "correct" : "incorrect";
  }
  return answer === item.correct_answer ? "correct" : "incorrect";
}

/** Un QCM est multiple si l'API le dit, ou si plusieurs bonnes réponses sont connues. */
function isMultiple(item: QuizItem): item is McqItem & { multiple: true } {
  return item.type === "mcq" && (item.multiple === true || (item.correct_answers?.length ?? 0) > 1);
}

/** Correction option par option d'un QCM : toujours un texte, jamais la couleur seule. */
export function McqReview({ options, correct, chosen }: { options: string[]; correct: string[]; chosen: string[] }) {
  const right = new Set(correct.map((t) => t.trim()));
  const picked = new Set(chosen.map((t) => t.trim()));
  return (
    <ul className="mt-2 space-y-1.5">
      {options.map((opt) => {
        const isRight = right.has(opt.trim());
        const isPicked = picked.has(opt.trim());
        const state = isRight && isPicked ? "ok" : isRight ? "missed" : isPicked ? "wrong" : "none";
        return (
          <li
            key={opt}
            className={cn(
              "flex items-start gap-2 rounded-md border px-3 py-2 text-sm",
              state === "ok" && "border-success bg-success-soft",
              state === "missed" && "border-success border-dashed bg-success-soft/50",
              state === "wrong" && "border-danger bg-danger-soft",
              state === "none" && "border-line",
            )}
          >
            {state === "ok" ? (
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
            ) : state === "wrong" ? (
              <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden="true" />
            ) : state === "missed" ? (
              <MinusCircle className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
            ) : (
              <span className="mt-1.5 size-2 shrink-0 rounded-full bg-[#c3cddd]" aria-hidden="true" />
            )}
            <span className="flex-1 text-ink">{opt}</span>
            {state !== "none" ? (
              <span className={cn("shrink-0 text-xs font-semibold", state === "wrong" ? "text-danger" : "text-success")}>
                {state === "ok" ? "✓ Bonne réponse, cochée" : state === "missed" ? "Oubliée" : "Cochée à tort"}
              </span>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function QuizPlayer({
  generationId,
  items,
  docName,
}: {
  generationId: string;
  items: QuizItem[];
  docName: (id: string) => string | undefined;
}) {
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [validated, setValidated] = useState<Record<string, boolean>>({});
  const [selfAssess, setSelfAssess] = useState<Record<string, "correct" | "incorrect">>({});
  // Questions ouvertes : points clés cochés (par index) et choix fait à la main (prime sur la suggestion).
  const [pointsHit, setPointsHit] = useState<Record<string, boolean[]>>({});
  const [selfManual, setSelfManual] = useState<Record<string, boolean>>({});
  const [result, setResult] = useState<Attempt | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [direction, setDirection] = useState(1);
  const startedAt = useRef<number | null>(null);
  const startedIso = useRef<string | null>(null);

  const item = items[index];
  const total = items.length;
  const answeredCount = items.filter((it) => validated[it.id]).length;

  function markStarted() {
    if (startedAt.current === null) {
      startedAt.current = nowMs();
      startedIso.current = nowIso();
    }
  }

  function setAnswer(value: Answer) {
    if (!item || validated[item.id]) return;
    markStarted();
    setAnswers((a) => ({ ...a, [item.id]: value }));
  }

  function toggleOption(opt: string) {
    if (!item || validated[item.id]) return;
    markStarted();
    setAnswers((a) => {
      const current = Array.isArray(a[item.id]) ? (a[item.id] as string[]) : [];
      const next = current.includes(opt) ? current.filter((t) => t !== opt) : [...current, opt];
      return { ...a, [item.id]: next };
    });
  }

  /** Coche un point clé ; tant que l'étudiant n'a pas choisi lui-même, on pré-suggère le verdict. */
  function togglePoint(it: QuizItem, i: number, checked: boolean) {
    const n = it.type === "open" ? (it.key_points?.length ?? 0) : 0;
    const next = Array.from({ length: n }, (_, k) => (k === i ? checked : Boolean(pointsHit[it.id]?.[k])));
    setPointsHit((p) => ({ ...p, [it.id]: next }));
    if (!selfManual[it.id]) {
      setSelfAssess((s) => ({ ...s, [it.id]: next.every(Boolean) ? "correct" : "incorrect" }));
    }
  }

  function go(next: number) {
    setDirection(next > index ? 1 : -1);
    setIndex(Math.max(0, Math.min(total - 1, next)));
  }

  async function finish() {
    markStarted();
    setSubmitting(true);
    setSubmitError(null);
    const payload: AttemptAnswer[] = items.map((it) => ({
      question_id: it.id,
      // Seules les réponses validées comptent ; les autres sont envoyées comme « sans réponse ».
      answer: validated[it.id] ? (answers[it.id] ?? null) : null,
      ...(it.type === "open" && validated[it.id] && selfAssess[it.id] ? { self_assessment: selfAssess[it.id] } : {}),
    }));
    try {
      const attempt = await api.createAttempt(generationId, {
        answers: payload,
        duration_seconds: Math.round((nowMs() - (startedAt.current ?? nowMs())) / 1000),
        started_at: startedIso.current ?? undefined,
      });
      setResult(attempt);
      invalidate("attempts");
      invalidate("dashboard");
      invalidate("progress");
    } catch (err) {
      setSubmitError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  function restart() {
    setIndex(0);
    setAnswers({});
    setValidated({});
    setSelfAssess({});
    setPointsHit({});
    setSelfManual({});
    setResult(null);
    setSubmitError(null);
    startedAt.current = null;
    startedIso.current = null;
  }

  if (result) return <QuizResult attempt={result} items={items} onRestart={restart} />;
  if (!item) return null;

  const answer = answers[item.id];
  const isValidated = Boolean(validated[item.id]);
  const verdict = isValidated ? localVerdict(item, answer, selfAssess[item.id]) : "pending";
  const multiple = isMultiple(item);
  const canValidate =
    item.type === "open" ? true : multiple ? Array.isArray(answer) && answer.length > 0 : answer !== undefined;
  const isLast = index === total - 1;

  return (
    <section aria-label="Quiz" className="mx-auto max-w-3xl">
      {/* Rail de progression : un segment par question, coloré après validation. */}
      <div className="mb-5">
        <div className="mb-2 flex items-center justify-between text-sm">
          <span className="font-semibold text-ink">
            Question <span className="tabular">{index + 1}</span> sur <span className="tabular">{total}</span>
          </span>
          <span className="tabular text-muted-foreground">
            {answeredCount}/{total} {answeredCount > 1 ? "répondues" : "répondue"}
          </span>
        </div>
        <ol className="flex gap-1" aria-label="Navigation entre les questions">
          {items.map((it, i) => {
            const v = validated[it.id] ? localVerdict(it, answers[it.id], selfAssess[it.id]) : null;
            return (
              <li key={it.id} className="flex-1">
                <button
                  type="button"
                  onClick={() => go(i)}
                  aria-current={i === index ? "step" : undefined}
                  aria-label={`Question ${i + 1}${v === "correct" ? ", juste" : v === "incorrect" ? ", fausse" : v ? ", validée" : ""}`}
                  className="group flex h-6 w-full items-center"
                >
                  <span
                    className={cn(
                      "h-1.5 w-full rounded-full transition-colors group-hover:h-2",
                      v === "correct" && "bg-success",
                      v === "incorrect" && "bg-danger",
                      v === "pending" && "bg-signal",
                      !v && (i === index ? "bg-ink" : "bg-[#d6deea]"),
                    )}
                  />
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      <AnimatePresence mode="wait" initial={false} custom={direction}>
        <m.div
          key={item.id}
          initial={{ opacity: 0, x: 24 * direction }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -24 * direction }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          className="rounded-xl border border-line bg-card p-5 sm:p-8"
        >
          <p className="text-sm font-semibold text-muted-foreground">
            {item.type === "mcq" ? (multiple ? "Choisissez les bonnes réponses" : "Choisissez une réponse") : item.type === "true_false" ? "Vrai ou faux ?" : "Rédigez votre réponse"}
          </p>
          {item.type === "true_false" && item.context ? (
            <div className="mt-3 rounded-lg border border-line bg-secondary/40 px-4 py-3">
              <p className="text-sm font-semibold text-muted-foreground">Mise en situation</p>
              <p className="mt-1 text-[#2b3850]">{item.context}</p>
            </div>
          ) : null}
          <h2 className="mt-2 text-xl font-bold leading-snug sm:text-[1.55rem]" id={`q-${item.id}`}>
            {promptOf(item)}
          </h2>

          <div className="mt-6">
            {item.type === "mcq" ? (
              <div
                role={multiple ? "group" : "radiogroup"}
                aria-labelledby={`q-${item.id}`}
                aria-describedby={multiple ? `hint-${item.id}` : undefined}
                className="space-y-2"
              >
                {multiple ? (
                  <p id={`hint-${item.id}`} className="text-sm font-semibold text-signal">
                    Plusieurs réponses possibles — cochez toutes les bonnes
                  </p>
                ) : null}
                {item.options.map((opt, i) => {
                  const chosen = multiple ? toAnswerList(answer).includes(opt) : answer === opt;
                  const rightList = mcqCorrectAnswers(item);
                  const isRight = isValidated && rightList !== undefined && rightList.some((t) => t.trim() === opt.trim());
                  const isWrongChoice = isValidated && chosen && !isRight && rightList !== undefined;
                  return (
                    <label
                      key={opt}
                      className={cn(
                        "flex items-start gap-3 rounded-lg border px-4 py-3 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
                        isValidated ? "cursor-default" : "cursor-pointer hover:bg-secondary/50",
                        isRight && "border-success bg-success-soft",
                        isWrongChoice && "border-danger bg-danger-soft",
                        !isRight && !isWrongChoice && (chosen ? "border-signal bg-signal-soft/60" : "border-line"),
                      )}
                    >
                      <input
                        type={multiple ? "checkbox" : "radio"}
                        name={`answer-${item.id}`}
                        value={opt}
                        checked={chosen}
                        disabled={isValidated}
                        onChange={() => (multiple ? toggleOption(opt) : setAnswer(opt))}
                        className="sr-only"
                      />
                      <span
                        aria-hidden="true"
                        className={cn(
                          "tabular mt-0.5 grid size-6 shrink-0 place-items-center border text-xs font-bold",
                          multiple ? "rounded-md" : "rounded-full",
                          chosen ? "border-signal bg-signal text-white" : "border-[#c3cddd] text-muted-foreground",
                          isRight && "border-success bg-success text-white",
                          isWrongChoice && "border-danger bg-danger text-white",
                        )}
                      >
                        {String.fromCharCode(65 + i)}
                      </span>
                      <span className="flex-1 text-ink">{opt}</span>
                      {isRight ? <CheckCircle2 className="mt-0.5 size-5 text-success" aria-label={multiple && !chosen ? "Bonne réponse, oubliée" : "Bonne réponse"} /> : null}
                      {isWrongChoice ? <XCircle className="mt-0.5 size-5 text-danger" aria-label={multiple ? "Cochée à tort" : "Votre réponse, incorrecte"} /> : null}
                    </label>
                  );
                })}
              </div>
            ) : item.type === "true_false" ? (
              <div role="radiogroup" aria-labelledby={`q-${item.id}`} className="grid grid-cols-2 gap-3">
                {[true, false].map((val) => {
                  const chosen = answer === val;
                  const isRight = isValidated && item.correct_answer === val;
                  const isWrongChoice = isValidated && chosen && item.correct_answer !== undefined && item.correct_answer !== val;
                  return (
                    <label
                      key={String(val)}
                      className={cn(
                        "flex items-center justify-center gap-2 rounded-lg border px-4 py-4 text-lg font-bold transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal",
                        isValidated ? "cursor-default" : "cursor-pointer hover:bg-secondary/50",
                        isRight && "border-success bg-success-soft text-success",
                        isWrongChoice && "border-danger bg-danger-soft text-danger",
                        !isRight && !isWrongChoice && (chosen ? "border-signal bg-signal-soft/60 text-ink" : "border-line text-ink"),
                      )}
                    >
                      <input
                        type="radio"
                        name={`answer-${item.id}`}
                        checked={chosen}
                        disabled={isValidated}
                        onChange={() => setAnswer(val)}
                        className="sr-only"
                      />
                      {val ? "Vrai" : "Faux"}
                    </label>
                  );
                })}
              </div>
            ) : (
              <div>
                <label htmlFor={`open-${item.id}`} className="sr-only">
                  Votre réponse
                </label>
                <Textarea
                  id={`open-${item.id}`}
                  rows={5}
                  maxLength={5000}
                  value={typeof answer === "string" ? answer : ""}
                  onChange={(e) => setAnswer(e.target.value)}
                  disabled={isValidated}
                  placeholder="Écrivez votre réponse, puis comparez-la à la réponse attendue."
                />
              </div>
            )}
          </div>

          {/* Correction de la question */}
          <AnimatePresence initial={false}>
            {isValidated ? (
              <m.div
                key="feedback"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.2 }}
                className="mt-6 border-t border-line pt-5"
                aria-live="polite"
              >
                {item.type === "open" ? (
                  <div>
                    <p className="font-semibold text-ink">Réponse attendue</p>
                    <p className="mt-1 text-[#2b3850]">{item.expected_answer ?? "Elle sera affichée dans la correction finale."}</p>
                    {item.key_points?.length ? (
                      <fieldset className="mt-4">
                        <legend className="font-semibold text-ink">Points clés : cochez ceux que votre réponse contenait</legend>
                        <ul className="mt-2 space-y-1.5">
                          {item.key_points.map((k, i) => (
                            <li key={k}>
                              <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line px-3 py-2.5 text-[#2b3850] has-[:checked]:border-success/40 has-[:checked]:bg-success-soft/60 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-signal">
                                <input
                                  type="checkbox"
                                  className="mt-1 size-[1.1rem] shrink-0 accent-[#2f5bea]"
                                  checked={Boolean(pointsHit[item.id]?.[i])}
                                  onChange={(e) => togglePoint(item, i, e.target.checked)}
                                />
                                <span>
                                  {k}
                                  <span className="sr-only"> : ma réponse contenait ce point</span>
                                </span>
                              </label>
                            </li>
                          ))}
                        </ul>
                        {pointsHit[item.id] && !selfManual[item.id] ? (
                          <p className="mt-2 text-sm text-muted-foreground" aria-live="polite">
                            Suggestion :{" "}
                            {pointsHit[item.id]!.every(Boolean) && pointsHit[item.id]!.length === item.key_points.length
                              ? "tous les points y sont, « J'avais juste »."
                              : "il manque des points, « À revoir »."}{" "}
                            Vous gardez le dernier mot ci-dessous.
                          </p>
                        ) : null}
                      </fieldset>
                    ) : null}
                    <div className="mt-4">
                      <p className="text-sm font-semibold text-ink" id={`self-${item.id}`}>
                        Au final, votre réponse était-elle juste ?
                      </p>
                      <div role="radiogroup" aria-labelledby={`self-${item.id}`} className="mt-2 flex flex-wrap gap-2">
                        {(["correct", "incorrect"] as const).map((v) => (
                          <Button
                            key={v}
                            type="button"
                            size="sm"
                            role="radio"
                            aria-checked={selfAssess[item.id] === v}
                            variant={selfAssess[item.id] === v ? (v === "correct" ? "default" : "ink") : "outline"}
                            onClick={() => {
                              setSelfManual((mn) => ({ ...mn, [item.id]: true }));
                              setSelfAssess((s) => ({ ...s, [item.id]: v }));
                            }}
                          >
                            {v === "correct" ? "J'avais juste" : "À revoir"}
                          </Button>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : verdict === "pending" ? (
                  <p className="font-semibold text-ink">Réponse enregistrée. La correction s&apos;affichera à la fin du quiz.</p>
                ) : (
                  <>
                    <p className={cn("flex items-center gap-2 font-bold", verdict === "correct" ? "text-success" : "text-danger")}>
                      {verdict === "correct" ? <CheckCircle2 className="size-5" aria-hidden="true" /> : <XCircle className="size-5" aria-hidden="true" />}
                      {verdict === "correct"
                        ? multiple
                          ? "Bonne réponse : vous avez coché toutes les bonnes options."
                          : "Bonne réponse."
                        : multiple
                          ? "Ce n'est pas ça. Il fallait cocher exactement les bonnes réponses."
                          : `Ce n'est pas ça. Réponse correcte : ${
                              item.type === "true_false" ? (item.correct_answer ? "vrai" : "faux") : item.correct_answer
                            }.`}
                    </p>
                    {multiple && item.type === "mcq" && verdict === "incorrect" ? (
                      <McqReview options={item.options} correct={mcqCorrectAnswers(item) ?? []} chosen={toAnswerList(answer)} />
                    ) : null}
                  </>
                )}
                {item.explanation ? <p className="mt-3 text-[#2b3850]">{item.explanation}</p> : null}
                <SourceNote source={item.source} docName={docName} />
              </m.div>
            ) : null}
          </AnimatePresence>
        </m.div>
      </AnimatePresence>

      {submitError ? (
        <p role="alert" className="mt-4 rounded-md border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">
          Le score n&apos;a pas pu être enregistré : {submitError}
        </p>
      ) : null}

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <Button variant="outline" onClick={() => go(index - 1)} disabled={index === 0}>
          <ArrowLeft aria-hidden="true" />
          Précédente
        </Button>
        <div className="flex flex-wrap gap-2">
          {!isValidated ? (
            <Button
              onClick={() => {
                markStarted();
                setValidated((v) => ({ ...v, [item.id]: true }));
              }}
              disabled={!canValidate}
            >
              Valider
            </Button>
          ) : isLast ? null : (
            <Button onClick={() => go(index + 1)}>
              Suivante
              <ArrowRight aria-hidden="true" />
            </Button>
          )}
          {!isValidated && !isLast ? (
            <Button variant="ghost" onClick={() => go(index + 1)}>
              Passer
            </Button>
          ) : null}
          {isLast || answeredCount === total ? (
            <Button variant="ink" onClick={finish} disabled={submitting}>
              {submitting ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
              Terminer et voir mon score
            </Button>
          ) : null}
        </div>
      </div>
      {answeredCount < total && isLast ? (
        <p className="mt-3 text-right text-sm text-muted-foreground">
          {total - answeredCount > 1
            ? `${total - answeredCount} questions sans réponse : elles compteront comme non répondues.`
            : "1 question sans réponse : elle comptera comme non répondue."}
        </p>
      ) : null}
    </section>
  );
}

function answerText(v: unknown): string {
  if (Array.isArray(v)) return v.length ? v.join(" ; ") : "Sans réponse";
  if (v === true) return "Vrai";
  if (v === false) return "Faux";
  if (v == null || v === "") return "Sans réponse";
  return String(v);
}

function QuizResult({ attempt, items, onRestart }: { attempt: Attempt; items: QuizItem[]; onRestart: () => void }) {
  const pct = attemptPercent(attempt) ?? 0;
  const tone = scoreTone(pct);
  const byId = new Map(items.map((it) => [it.id, it]));
  return (
    <section aria-labelledby="result-title" className="mx-auto max-w-3xl">
      <m.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: "easeOut" }}
        className="rounded-xl border border-line bg-card p-6 sm:p-8"
      >
        <h2 id="result-title" className="text-lg font-bold">
          Quiz terminé
        </h2>
        <div className="mt-4 flex flex-wrap items-end gap-x-8 gap-y-4">
          <p
            className={cn(
              "tabular font-display text-6xl font-extrabold leading-none",
              tone === "success" ? "text-success" : tone === "info" ? "text-signal" : "text-warning",
            )}
          >
            {pct} %
          </p>
          <dl className="grid grid-cols-3 gap-x-6 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Justes</dt>
            <dt className="text-muted-foreground">Fausses</dt>
            <dt className="text-muted-foreground">Sans réponse</dt>
            <dd className="tabular text-lg font-bold text-success">{attempt.correct_count}</dd>
            <dd className="tabular text-lg font-bold text-danger">{attempt.incorrect_count}</dd>
            <dd className="tabular text-lg font-bold text-ink">{attempt.unanswered_count}</dd>
          </dl>
        </div>
        <p className="mt-4 flex items-center gap-1.5 text-sm text-muted-foreground">
          <Clock className="size-4" aria-hidden="true" />
          Durée : {formatDuration(attempt.duration_seconds)}
          {attempt.self_assessed_count > 0
            ? `. ${plural(attempt.self_assessed_count, "réponse ouverte notée par vous", "réponses ouvertes notées par vous")}.`
            : ""}
        </p>
        <div className="mt-6 flex flex-wrap gap-2">
          <Button onClick={onRestart}>
            <RotateCcw aria-hidden="true" />
            Recommencer
          </Button>
          <Button variant="outline" asChild>
            <Link href={`/attempts/${attempt.id}`}>Voir la correction détaillée</Link>
          </Button>
        </div>
      </m.div>

      <h3 className="mt-8 font-display text-base font-bold">Correction</h3>
      <ol className="mt-3 space-y-3">
        {[...attempt.results]
          .sort((a, b) => a.position - b.position)
          .map((r, i) => {
            const it = byId.get(r.question_id);
            return (
              <li key={r.question_id} className="rounded-lg border border-line bg-card p-4">
                <p className="flex items-start gap-2">
                  {r.status === "correct" ? (
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-label="Juste" />
                  ) : r.status === "incorrect" ? (
                    <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-label="Fausse" />
                  ) : (
                    <span className="mt-1.5 size-2.5 shrink-0 rounded-full bg-[#c3cddd]" aria-label="Sans réponse" />
                  )}
                  <span className="font-semibold text-ink">
                    {i + 1}. {it ? promptOf(it) : "Question"}
                  </span>
                </p>
                {it?.type === "mcq" && (isMultiple(it) || Array.isArray(r.correct_answer)) ? (
                  <div className="pl-6">
                    <p className="mt-1.5 text-sm text-muted-foreground">Votre réponse</p>
                    {toAnswerList(r.user_answer).length ? (
                      <ul className="list-disc pl-5 text-sm text-ink">
                        {toAnswerList(r.user_answer).map((t) => (
                          <li key={t}>{t}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-sm text-ink">Sans réponse</p>
                    )}
                    {r.status !== "correct" && r.correct_answer != null ? (
                      <McqReview options={it.options} correct={toAnswerList(r.correct_answer)} chosen={toAnswerList(r.user_answer)} />
                    ) : null}
                  </div>
                ) : (
                  <p className="mt-1.5 pl-6 text-sm text-muted-foreground">
                    Votre réponse : <span className="text-ink">{answerText(r.user_answer)}</span>
                    {r.status !== "correct" && r.correct_answer != null ? (
                      <>
                        {" "}
                        ; réponse attendue : <span className="font-semibold text-ink">{answerText(r.correct_answer)}</span>
                      </>
                    ) : null}
                  </p>
                )}
                {r.explanation ? <p className="mt-1.5 pl-6 text-sm text-[#2b3850]">{r.explanation}</p> : null}
              </li>
            );
          })}
      </ol>
    </section>
  );
}
