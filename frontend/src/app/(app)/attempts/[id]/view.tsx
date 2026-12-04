"use client";

import Link from "next/link";
import { ArrowLeft, CheckCircle2, RotateCcw, XCircle } from "lucide-react";
import { api, attemptPercent, toAnswerList, type Item } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatDateTime, formatDuration } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { ErrorState } from "@/components/states";
import { ScoreBar } from "@/components/score";
import { SourceNote } from "@/components/study/source-ref";
import { McqReview } from "@/components/study/quiz-player";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";

function promptOf(item: Item | undefined): string {
  if (!item) return "Question";
  switch (item.type) {
    case "true_false":
      return item.statement;
    case "mcq":
    case "open":
      return item.question;
    case "flashcard":
      return item.front;
    default:
      return item.heading;
  }
}

function answerText(v: unknown): string {
  if (Array.isArray(v)) return v.length ? v.join(" ; ") : "Sans réponse";
  if (v === true) return "Vrai";
  if (v === false) return "Faux";
  if (v == null || v === "") return "Sans réponse";
  return String(v);
}

export function AttemptView({ attemptId }: { attemptId: string }) {
  const attempt = useApi(`attempt:${attemptId}`, () => api.attempt(attemptId));
  const a = attempt.data;
  const gen = useApi(a ? `generation:${a.generation_id}` : null, () => api.generation(a!.generation_id));
  const docs = useApi(gen.data ? `documents:${gen.data.course_id}` : null, () => api.documents(gen.data!.course_id));
  const docName = (id: string) => docs.data?.find((d) => d.id === id)?.original_filename;
  const itemById = new Map((gen.data?.items ?? []).map((i) => [i.id, i]));

  const back = (
    <Link href="/history?tab=attempts" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted-foreground hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden="true" />
      Mes notes
    </Link>
  );

  if (attempt.error && !a) {
    return (
      <>
        {back}
        <ErrorState error={attempt.error} onRetry={attempt.refresh} title="Cette correction n'a pas pu être chargée" className="mt-4" />
      </>
    );
  }
  if (!a) {
    return (
      <div aria-busy="true" aria-label="Chargement">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="mt-4 h-8 w-72" />
        <Skeleton className="mt-8 h-32 w-full rounded-lg" />
      </div>
    );
  }

  const pct = attemptPercent(a);

  return (
    <>
      <PageHeader
        back={back}
        title={gen.data ? `Correction : ${gen.data.title}` : "Correction du quiz"}
        description={`Terminé le ${formatDateTime(a.submitted_at)}, en ${formatDuration(a.duration_seconds)}.`}
        actions={
          <Button asChild>
            <Link href={`/generations/${a.generation_id}`}>
              <RotateCcw aria-hidden="true" />
              Refaire ce quiz
            </Link>
          </Button>
        }
      />

      <Card className="mb-8 grid gap-5 p-5 sm:grid-cols-[1fr_auto] sm:items-center sm:p-6">
        <div>
          <p className="text-sm font-semibold text-muted-foreground">Score</p>
          <ScoreBar pct={pct} label="Score de la tentative" className="mt-2 max-w-md" />
        </div>
        <dl className="grid grid-cols-3 gap-x-6 text-sm">
          <dt className="text-muted-foreground">Justes</dt>
          <dt className="text-muted-foreground">Fausses</dt>
          <dt className="text-muted-foreground">Sans réponse</dt>
          <dd className="tabular text-xl font-bold text-success">{a.correct_count}</dd>
          <dd className="tabular text-xl font-bold text-danger">{a.incorrect_count}</dd>
          <dd className="tabular text-xl font-bold text-ink">{a.unanswered_count}</dd>
        </dl>
      </Card>

      <ol className="space-y-3">
        {[...a.results]
          .sort((x, y) => x.position - y.position)
          .map((r, i) => {
            const item = itemById.get(r.question_id);
            return (
              <li key={r.question_id} className="rounded-lg border border-line bg-card p-4 sm:p-5">
                <div className="flex items-start gap-3">
                  {r.status === "correct" ? (
                    <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-success" aria-hidden="true" />
                  ) : r.status === "incorrect" ? (
                    <XCircle className="mt-0.5 size-5 shrink-0 text-danger" aria-hidden="true" />
                  ) : (
                    <span className="mt-1.5 size-3 shrink-0 rounded-full border-2 border-[#c3cddd]" aria-hidden="true" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-ink">
                      {i + 1}. {promptOf(item)}
                    </p>
                    <p className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                      <Badge tone={r.status === "correct" ? "success" : r.status === "incorrect" ? "danger" : "neutral"}>
                        {r.status === "correct" ? "Juste" : r.status === "incorrect" ? "Fausse" : "Sans réponse"}
                      </Badge>
                      {r.self_assessed ? <Badge tone="outline">Auto-évaluée</Badge> : null}
                    </p>
                    {item?.type === "mcq" && (item.multiple === true || Array.isArray(r.correct_answer)) ? (
                      <div className="mt-2 text-sm">
                        <p className="text-muted-foreground">Votre réponse</p>
                        {toAnswerList(r.user_answer).length ? (
                          <ul className="list-disc pl-5 text-ink">
                            {toAnswerList(r.user_answer).map((t) => (
                              <li key={t}>{t}</li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-ink">Sans réponse</p>
                        )}
                        {r.correct_answer != null ? (
                          <McqReview options={item.options} correct={toAnswerList(r.correct_answer)} chosen={toAnswerList(r.user_answer)} />
                        ) : null}
                      </div>
                    ) : (
                    <dl className="mt-2 grid gap-1 text-sm sm:grid-cols-[9rem_1fr]">
                      <dt className="text-muted-foreground">Votre réponse</dt>
                      <dd className="text-ink">{answerText(r.user_answer)}</dd>
                      {r.correct_answer != null ? (
                        <>
                          <dt className="text-muted-foreground">Réponse attendue</dt>
                          <dd className="font-semibold text-ink">{answerText(r.correct_answer)}</dd>
                        </>
                      ) : null}
                    </dl>
                    )}
                    {r.explanation ? <p className="mt-2 text-sm text-[#2b3850]">{r.explanation}</p> : null}
                    <SourceNote source={item?.source} docName={docName} />
                  </div>
                </div>
              </li>
            );
          })}
      </ol>
    </>
  );
}
