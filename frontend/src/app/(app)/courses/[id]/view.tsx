"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowLeft, CheckSquare, FileText, Layers, ListChecks, Pencil, PenLine, RotateCw, ScrollText, Sparkles, Trash2 } from "lucide-react";
import { api, type StudyDocument } from "@/lib/api";
import { invalidate, useApi } from "@/lib/use-api";
import { formatBytes, formatDateTime, plural } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { ConfirmDialog, CourseFormDialog } from "@/components/course-dialogs";
import { DocumentUploader } from "@/components/document-uploader";
import { DocumentStatusBadge } from "@/components/score";
import { GenerationRow, ListSkeleton } from "@/components/lists";
import { useToast } from "@/components/toaster";
import { Hint } from "@/components/hint";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const PENDING = new Set(["uploaded", "processing"]);

export function CourseDetailView({ courseId }: { courseId: string }) {
  const router = useRouter();
  const { notify } = useToast();
  const course = useApi(`course:${courseId}`, () => api.course(courseId));
  const docs = useApi(`documents:${courseId}`, () => api.documents(courseId), {
    // Rafraîchit toutes les 3 s tant qu'un document est en cours de traitement.
    refreshInterval: (list) => (list?.some((d) => PENDING.has(d.status)) ? 3000 : false),
  });
  const gens = useApi(`generations:course:${courseId}`, () => api.generations({ course_id: courseId }));

  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [docToDelete, setDocToDelete] = useState<StudyDocument | null>(null);

  if (course.error && !course.data) {
    return (
      <>
        <BackLink />
        <ErrorState error={course.error} onRetry={course.refresh} title="Ce cours n'a pas pu être chargé" className="mt-4" />
      </>
    );
  }

  const c = course.data;
  const readyCount = docs.data?.filter((d) => d.status === "ready").length ?? 0;
  const processing = docs.data?.filter((d) => PENDING.has(d.status)).length ?? 0;

  return (
    <>
      <PageHeader
        back={<BackLink />}
        title={c ? c.title : <Skeleton className="h-8 w-64" />}
        description={c ? c.description || undefined : undefined}
        actions={
          c ? (
            <>
              <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
                <Pencil aria-hidden="true" />
                Renommer
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setDeleting(true)} className="text-danger hover:bg-danger-soft">
                <Trash2 aria-hidden="true" />
                Supprimer
              </Button>
            </>
          ) : null
        }
      />

      {docs.data && readyCount === 0 ? (
        <p className="mb-5 rounded-lg border border-signal/25 bg-signal-soft px-4 py-3 text-ink" aria-live="polite">
          {processing > 0
            ? "Votre document est en cours de lecture. Cela prend en général moins d'une minute ; la page se met à jour toute seule."
            : "Importez un document de ce cours (PDF, Word, PowerPoint ou texte) : c'est à partir de lui que vos révisions seront créées."}
        </p>
      ) : null}
      {readyCount > 0 && gens.data?.length === 0 ? (
        <p className="mb-5 rounded-lg border border-success/25 bg-success-soft px-4 py-3 text-success" aria-live="polite">
          Votre document est prêt. Étape suivante : choisissez ce que vous voulez créer dans le bloc « Que voulez-vous créer ? » ci-dessous.
        </p>
      ) : null}

      {readyCount > 0 ? <CreatePanel courseId={courseId} /> : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card id="importer" className="scroll-mt-24">
          <CardHeader>
            <div>
              <CardTitle className="flex items-center gap-2">
                Documents
                <Hint label="documents" align="start">
                  Chaque fichier est lu puis découpé en passages. Les questions s&apos;appuient uniquement sur ces passages,
                  avec la source indiquée.
                </Hint>
              </CardTitle>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {docs.data
                  ? `${plural(docs.data.length, "document", "documents")}, ${readyCount > 1 ? `${readyCount} prêts` : `${readyCount} prêt`}`
                  : "Chargement…"}
              </p>
            </div>
            {processing > 0 ? (
              <span className="flex items-center gap-1.5 text-sm text-muted-foreground" aria-live="polite">
                <RotateCw className="size-3.5 animate-spin" aria-hidden="true" />
                Actualisation automatique
              </span>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-5">
            <DocumentUploader
              courseId={courseId}
              primary={Boolean(docs.data) && readyCount === 0 && processing === 0}
              onUploaded={() => {
                void docs.refresh();
                invalidate("courses");
                invalidate("dashboard");
              }}
            />

            {docs.error && !docs.data ? (
              <ErrorState error={docs.error} onRetry={docs.refresh} title="La liste des documents n'a pas pu être chargée" />
            ) : !docs.data ? (
              <ListSkeleton />
            ) : docs.data.length === 0 ? (
              <p className="text-sm text-muted-foreground">Aucun document pour l&apos;instant.</p>
            ) : (
              <ul className="divide-y divide-line rounded-md border border-line">
                {docs.data.map((d) => (
                  <li key={d.id} className="flex flex-col gap-2 p-3.5 sm:flex-row sm:items-start sm:justify-between">
                    <div className="flex min-w-0 gap-3">
                      <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-md bg-secondary text-[0.68rem] font-bold uppercase text-ink">
                        {d.extension || <FileText className="size-4" aria-hidden="true" />}
                      </span>
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-ink" title={d.original_filename}>
                          {d.original_filename}
                        </p>
                        <p className="text-sm text-muted-foreground">
                          {formatBytes(d.size_bytes)}
                          {d.page_count ? `, ${plural(d.page_count, "page", "pages")}` : ""}
                          {d.status === "ready" ? `, ${plural(d.chunk_count, "passage", "passages")}` : ""}
                          {`, importé le ${formatDateTime(d.created_at)}`}
                        </p>
                        {d.status === "failed" && d.error_message ? (
                          <p className="mt-1 text-sm text-danger">{d.error_message}</p>
                        ) : null}
                        {d.warnings?.length ? (
                          <ul className="mt-1 list-disc pl-4 text-sm text-warning">
                            {d.warnings.slice(0, 3).map((w) => (
                              <li key={w}>{w}</li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 pl-12 sm:pl-0">
                      <DocumentStatusBadge status={d.status} />
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-9 text-muted-foreground hover:text-danger"
                        onClick={() => setDocToDelete(d)}
                        aria-label={`Supprimer ${d.original_filename}`}
                      >
                        <Trash2 aria-hidden="true" />
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="self-start">
          <CardHeader>
            <CardTitle>Révisions de ce cours</CardTitle>
          </CardHeader>
          <CardContent>
            {gens.error && !gens.data ? (
              <ErrorState error={gens.error} onRetry={gens.refresh} />
            ) : !gens.data ? (
              <ListSkeleton />
            ) : gens.data.length === 0 ? (
              <EmptyState
                compact
                icon={Layers}
                title="Rien pour l'instant"
                description={
                  readyCount > 0
                    ? "Votre document est prêt : créez votre première fiche de révision avec le bloc ci-dessus."
                    : "Dès qu'un document est prêt, vous pourrez créer une fiche de révision complète, ou un seul type (QCM, flashcards, résumé…)."
                }
              />
            ) : (
              <ul className="divide-y divide-line">
                {gens.data.map((g) => (
                  <GenerationRow key={g.id} g={g} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {c ? (
        <CourseFormDialog
          open={editing}
          onOpenChange={setEditing}
          course={c}
          onSaved={(saved) => {
            course.mutate(saved);
            invalidate("courses");
            notify("Cours mis à jour.");
          }}
        />
      ) : null}

      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Supprimer ce cours ?"
        description="Le cours, ses documents et les supports générés seront supprimés définitivement. Cette action est irréversible."
        confirmLabel="Supprimer le cours"
        onConfirm={async () => {
          await api.deleteCourse(courseId);
          invalidate("courses");
          invalidate("dashboard");
          notify("Cours supprimé.");
          router.replace("/courses");
        }}
      />

      <ConfirmDialog
        open={docToDelete !== null}
        onOpenChange={(o) => {
          if (!o) setDocToDelete(null);
        }}
        title="Supprimer ce document ?"
        description={`« ${docToDelete?.original_filename ?? ""} » et ses passages seront supprimés définitivement.`}
        confirmLabel="Supprimer le document"
        onConfirm={async () => {
          if (!docToDelete) return;
          await api.deleteDocument(docToDelete.id);
          await docs.refresh();
          invalidate("courses");
          invalidate("dashboard");
          notify("Document supprimé.");
        }}
      />
    </>
  );
}

function BackLink() {
  return (
    <Link href="/courses" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted-foreground hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden="true" />
      Mes cours
    </Link>
  );
}

const SHORTCUTS = [
  { type: "mcq", label: "QCM", icon: ListChecks },
  { type: "true_false", label: "Vrai/faux", icon: CheckSquare },
  { type: "flashcard", label: "Flashcards", icon: Layers },
  { type: "summary", label: "Résumé", icon: ScrollText },
  { type: "open", label: "Questions ouvertes", icon: PenLine },
] as const;

/** Que créer ? Une fiche complète d'un coup, ou un seul type à la carte. */
function CreatePanel({ courseId }: { courseId: string }) {
  const base = `/generate?course=${encodeURIComponent(courseId)}`;
  return (
    <section aria-labelledby="create-title" className="mb-6 rounded-2xl border border-line bg-card p-5 sm:p-6">
      <h2 id="create-title" className="text-lg font-extrabold">
        Que voulez-vous créer ?
      </h2>
      <div className="mt-4 flex flex-col gap-5 lg:flex-row lg:items-center lg:gap-8">
        <div className="lg:max-w-sm">
          <Button asChild size="lg" className="w-full sm:w-auto">
            <Link href={`${base}&mode=pack`}>
              <Sparkles aria-hidden="true" />
              Fiche de révision complète
            </Link>
          </Button>
          <p className="mt-2 text-sm text-muted-foreground">Résumé, flashcards, QCM, vrai/faux et questions ouvertes, en une fois.</p>
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-ink" id="single-type">
            Ou un seul type
          </p>
          <ul aria-labelledby="single-type" className="mt-2 flex flex-wrap gap-2">
            {SHORTCUTS.map((t) => (
              <li key={t.type}>
                <Button variant="outline" size="sm" asChild>
                  <Link href={`${base}&type=${t.type}`}>
                    <t.icon aria-hidden="true" />
                    {t.label}
                  </Link>
                </Button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
