"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { BookOpen, FileText, Plus, Search } from "lucide-react";
import { api } from "@/lib/api";
import { invalidate, useApi } from "@/lib/use-api";
import { formatDate, plural } from "@/lib/utils";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { CourseFormDialog } from "@/components/course-dialogs";
import { useToast } from "@/components/toaster";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

export function CoursesView({ openNew }: { openNew: boolean }) {
  const router = useRouter();
  const { notify } = useToast();
  const courses = useApi("courses", () => api.courses());
  const [creating, setCreating] = useState(openNew);
  const [query, setQuery] = useState("");

  const list = (courses.data ?? [])
    .filter((c) => c.title.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));

  return (
    <>
      <PageHeader
        title="Mes cours"
        description="Un cours par matière, avec ses documents et ses révisions."
        actions={
          courses.data && courses.data.length > 0 ? (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" />
              Nouveau cours
            </Button>
          ) : null
        }
      />

      {courses.data && courses.data.length > 3 ? (
        <div className="relative mb-5 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Rechercher un cours"
            aria-label="Rechercher un cours"
            className="pl-9"
          />
        </div>
      ) : null}

      {courses.error && !courses.data ? (
        <ErrorState error={courses.error} onRetry={courses.refresh} title="Vos cours n'ont pas pu être chargés" />
      ) : !courses.data ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-label="Chargement des cours">
          {[0, 1, 2].map((i) => (
            <div key={i} className="rounded-lg border border-line bg-card p-5">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="mt-3 h-3 w-full" />
              <Skeleton className="mt-2 h-3 w-4/5" />
              <Skeleton className="mt-6 h-3 w-1/3" />
            </div>
          ))}
        </div>
      ) : courses.data.length === 0 ? (
        <EmptyState
          icon={BookOpen}
          title="Vous n'avez pas encore de cours"
          description="Créez un cours pour une matière, puis importez-y votre support (PDF, Word, PowerPoint ou texte)."
          action={<Button onClick={() => setCreating(true)}>Créer mon premier cours</Button>}
        />
      ) : list.length === 0 ? (
        <p className="text-muted-foreground">Aucun cours ne correspond à « {query} ».</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {list.map((c) => (
            <li key={c.id}>
              <Link
                href={`/courses/${c.id}`}
                className="flex h-full flex-col rounded-lg border border-line bg-card p-5 transition-colors hover:border-[#b7c4dc]"
              >
                <h2 className="line-clamp-2 text-lg font-bold">{c.title}</h2>
                <p className="mt-1.5 line-clamp-2 flex-1 text-sm text-muted-foreground">
                  {c.description || ""}
                </p>
                <p className="mt-5 flex items-center justify-between text-sm text-muted-foreground">
                  <span className="flex items-center gap-1.5">
                    <FileText className="size-4" aria-hidden="true" />
                    {plural(c.document_count, "document", "documents")}
                  </span>
                  <span>Modifié le {formatDate(c.updated_at)}</span>
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}

      <CourseFormDialog
        open={creating}
        onOpenChange={setCreating}
        onSaved={(course) => {
          notify(`Cours « ${course.title} » créé.`);
          invalidate("courses");
          invalidate("dashboard");
          router.push(`/courses/${course.id}`);
        }}
      />
    </>
  );
}
