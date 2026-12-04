import { BookMarked } from "lucide-react";
import type { SourceRef } from "@/lib/api";

/** Référence vers le passage du cours qui justifie la réponse. */
export function SourceNote({ source, docName }: { source?: SourceRef | null; docName?: (id: string) => string | undefined }) {
  if (!source) return null;
  const parts = [
    docName?.(source.document_id) ?? "Document du cours",
    source.page != null ? `page ${source.page}` : null,
    source.section ? `section « ${source.section} »` : null,
  ].filter(Boolean);
  return (
    <div className="mt-3 rounded-md border-l-[3px] border-[#9fb4ee] bg-[#f3f6fd] px-3.5 py-2.5 text-sm">
      <p className="flex items-center gap-1.5 font-semibold text-ink">
        <BookMarked className="size-3.5 text-signal" aria-hidden="true" />
        Source : {parts.join(", ")}
      </p>
      {source.quote ? (
        <blockquote className="mt-1 text-[#3c4a63]">
          <span aria-hidden="true">« </span>
          {source.quote}
          <span aria-hidden="true"> »</span>
        </blockquote>
      ) : null}
    </div>
  );
}
