"use client";

import Link from "next/link";
import { LineChart as LineIcon } from "lucide-react";
import { ITEM_TYPE_LABELS, api, scorePercent, type ItemType } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatDate, formatDuration, plural } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { ColumnChart, DataTable, LineChart, type Point } from "@/components/charts";
import { ScoreBar } from "@/components/score";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const dayShort = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short" });
const dayLong = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function ProgressView() {
  const progress = useApi("progress", api.progress);
  const dash = useApi("dashboard", api.dashboard);
  const p = progress.data;

  if (progress.error && !p) {
    return (
      <>
        <PageHeader title="Progression" />
        <ErrorState error={progress.error} onRetry={progress.refresh} title="Vos statistiques n'ont pas pu être chargées" />
      </>
    );
  }

  if (!p) {
    return (
      <>
        <PageHeader title="Progression" description="L'évolution de vos résultats, par jour, par cours et par type de question." />
        <div className="grid gap-6 lg:grid-cols-2" aria-busy="true" aria-label="Chargement">
          <Skeleton className="h-72 rounded-lg" />
          <Skeleton className="h-72 rounded-lg" />
          <Skeleton className="h-56 rounded-lg lg:col-span-2" />
        </div>
      </>
    );
  }

  const daily = [...p.daily].sort((a, b) => a.day.localeCompare(b.day)).slice(-30);
  const toPoint = (day: string, value: number | null): Point => {
    const d = new Date(`${day.slice(0, 10)}T12:00:00`);
    return { key: day, label: dayShort.format(d), fullLabel: dayLong.format(d), value };
  };
  const scoreSeries = daily.map((d) => toPoint(d.day, scorePercent(d.average_score)));
  const attemptsSeries = daily.map((d) => toPoint(d.day, d.attempts));
  const empty = daily.length === 0 && p.courses.every((c) => c.attempts_count === 0);

  return (
    <>
      <PageHeader title="Progression" description="L'évolution de vos résultats, par jour, par cours et par type de question." />

      {dash.data ? (
        <dl className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[
            ["Score moyen", scorePercent(dash.data.average_score) != null ? `${scorePercent(dash.data.average_score)} %` : "—"],
            ["Meilleur score", scorePercent(dash.data.best_score) != null ? `${scorePercent(dash.data.best_score)} %` : "—"],
            ["Questions posées", String(dash.data.questions_asked ?? dash.data.questions_answered)],
            ["Temps de révision", dash.data.study_seconds ? formatDuration(dash.data.study_seconds) : "—"],
          ].map(([label, value]) => (
            <div key={label} className="rounded-lg border border-line bg-card p-4">
              <dt className="text-sm font-semibold text-muted-foreground">{label}</dt>
              <dd className="tabular mt-1 font-display text-2xl font-extrabold text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {empty ? (
        <EmptyState
          icon={LineIcon}
          title="Pas encore de résultats à suivre"
          description="Terminez un premier quiz : votre score, votre régularité et vos points forts par cours apparaîtront ici."
          action={
            <Button asChild>
              <Link href="/history">Choisir un quiz</Link>
            </Button>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Score moyen par jour</CardTitle>
                <p className="mt-0.5 text-sm text-muted-foreground">En pourcentage, 30 derniers jours actifs</p>
              </div>
            </CardHeader>
            <CardContent>
              {scoreSeries.length ? (
                <>
                  <LineChart data={scoreSeries} title="Score moyen par jour, en pourcentage" formatValue={(v) => (v == null ? "—" : `${v} %`)} />
                  <DataTable
                    caption="Score moyen par jour"
                    columns={["Jour", "Score moyen"]}
                    rows={scoreSeries.map((s) => [s.fullLabel ?? s.label, s.value == null ? "—" : `${s.value} %`])}
                  />
                </>
              ) : (
                <p className="text-sm text-muted-foreground">Aucune donnée journalière.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Quiz terminés par jour</CardTitle>
                <p className="mt-0.5 text-sm text-muted-foreground">Votre régularité</p>
              </div>
            </CardHeader>
            <CardContent>
              {attemptsSeries.length ? (
                <>
                  <ColumnChart data={attemptsSeries} title="Nombre de quiz terminés par jour" formatValue={(v) => plural(v ?? 0, "quiz", "quiz")} />
                  <DataTable
                    caption="Quiz terminés par jour"
                    columns={["Jour", "Quiz"]}
                    rows={attemptsSeries.map((s) => [s.fullLabel ?? s.label, String(s.value ?? 0)])}
                  />
                </>
              ) : (
                <p className="text-sm text-muted-foreground">Aucune donnée journalière.</p>
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Par cours</CardTitle>
            </CardHeader>
            <CardContent>
              {p.courses.length === 0 ? (
                <p className="text-sm text-muted-foreground">Aucun cours avec des résultats.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[36rem] text-left text-sm">
                    <caption className="sr-only">Résultats par cours</caption>
                    <thead>
                      <tr className="border-b border-line text-muted-foreground">
                        <th scope="col" className="py-2 pr-4 font-semibold">Cours</th>
                        <th scope="col" className="w-[38%] py-2 pr-4 font-semibold">Taux de bonnes réponses</th>
                        <th scope="col" className="py-2 pr-4 font-semibold">Quiz</th>
                        <th scope="col" className="py-2 pr-4 font-semibold">Dernier score</th>
                        <th scope="col" className="py-2 font-semibold">Dernier quiz</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...p.courses]
                        .sort((a, b) => (b.last_attempt_at ?? "").localeCompare(a.last_attempt_at ?? ""))
                        .map((c) => (
                          <tr key={c.course_id} className="border-b border-line/70 last:border-0">
                            <th scope="row" className="py-3 pr-4 font-semibold text-ink">
                              <Link href={`/courses/${c.course_id}`} className="hover:text-signal hover:underline">
                                {c.course_title}
                              </Link>
                            </th>
                            <td className="py-3 pr-4">
                              <ScoreBar pct={scorePercent(c.accuracy)} label={`Taux de bonnes réponses, ${c.course_title}`} />
                            </td>
                            <td className="tabular py-3 pr-4">{c.attempts_count}</td>
                            <td className="tabular py-3 pr-4">
                              {scorePercent(c.last_score) != null ? `${scorePercent(c.last_score)} %` : "—"}
                            </td>
                            <td className="py-3 text-muted-foreground">{formatDate(c.last_attempt_at)}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Par type de question</CardTitle>
            </CardHeader>
            <CardContent>
              {p.by_item_type.length === 0 ? (
                <p className="text-sm text-muted-foreground">Aucune réponse enregistrée.</p>
              ) : (
                <ul className="grid gap-4 sm:grid-cols-3">
                  {p.by_item_type.map((t) => (
                    <li key={t.item_type} className="rounded-md border border-line p-4">
                      <p className="font-semibold text-ink">{ITEM_TYPE_LABELS[t.item_type as ItemType] ?? t.item_type}</p>
                      <p className="tabular mb-2 text-sm text-muted-foreground">
                        {t.correct > 1 ? `${t.correct} justes` : `${t.correct} juste`} sur {t.asked ?? t.answered}
                      </p>
                      <ScoreBar pct={scorePercent(t.accuracy)} label={`Taux de réussite, ${ITEM_TYPE_LABELS[t.item_type as ItemType] ?? t.item_type}`} />
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
