"use client";

import { useRef, useState } from "react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { CheckCircle2, FileUp, Loader2, X, XCircle } from "lucide-react";
import {
  ACCEPTED_EXTENSIONS,
  DOCUMENT_EXTENSIONS,
  MAX_MEDIA_MB,
  MAX_UPLOAD_MB,
  MEDIA_EXTENSIONS,
  errorMessage,
  isMediaExtension,
  uploadDocumentWithProgress,
} from "@/lib/api";
import { cn, formatBytes } from "@/lib/utils";
import { Button } from "@/components/ui/button";

interface UploadEntry {
  id: number;
  name: string;
  size: number;
  progress: number;
  status: "uploading" | "done" | "error";
  error?: string;
}

const ACCEPT_ATTR = [...DOCUMENT_EXTENSIONS, ...MEDIA_EXTENSIONS].map((e) => `.${e}`).join(",");

function extensionOf(name: string) {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i + 1).toLowerCase() : "";
}

function validate(file: File): string | null {
  const ext = extensionOf(file.name);
  if (!(ACCEPTED_EXTENSIONS as readonly string[]).includes(ext)) {
    return `Format « .${ext || "?"} » non accepté. Documents : PDF, Word, PowerPoint, texte. Médias : images, audio, vidéo.`;
  }
  if (file.size === 0) return "Le fichier est vide.";
  const maxMb = isMediaExtension(ext) ? MAX_MEDIA_MB : MAX_UPLOAD_MB;
  if (file.size > maxMb * 1024 * 1024) return `Fichier trop volumineux : ${maxMb} Mo maximum. Réduisez sa taille ou découpez-le.`;
  return null;
}

export function DocumentUploader({
  courseId,
  onUploaded,
  primary = false,
}: {
  courseId: string;
  onUploaded: () => void;
  /** Bouton plein quand l'import est l'action principale de l'écran. */
  primary?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const counter = useRef(0);
  const [dragging, setDragging] = useState(false);
  const [entries, setEntries] = useState<UploadEntry[]>([]);

  const update = (id: number, patch: Partial<UploadEntry>) =>
    setEntries((list) => list.map((e) => (e.id === id ? { ...e, ...patch } : e)));

  async function handleFiles(files: FileList | File[]) {
    const arr = Array.from(files);
    // Envois l'un après l'autre : plus fiable sur une connexion lente.
    for (const file of arr) {
      counter.current += 1;
      const id = counter.current;
      const problem = validate(file);
      setEntries((list) => [
        { id, name: file.name, size: file.size, progress: 0, status: problem ? "error" : "uploading", error: problem ?? undefined },
        ...list,
      ]);
      if (problem) continue;
      try {
        await uploadDocumentWithProgress(courseId, file, (p) => update(id, { progress: p }));
        update(id, { status: "done", progress: 1 });
        onUploaded();
      } catch (err) {
        update(id, { status: "error", error: errorMessage(err) });
      }
    }
  }

  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer.files.length) void handleFiles(e.dataTransfer.files);
        }}
        className={cn(
          "flex flex-col items-center gap-3 rounded-lg border-2 border-dashed px-5 py-8 text-center transition-colors",
          dragging ? "border-signal bg-signal-soft" : "border-[#c3cddd] bg-card",
        )}
      >
        <span className="grid size-11 place-items-center rounded-full bg-signal-soft text-signal">
          <FileUp className="size-5" aria-hidden="true" />
        </span>
        <div>
          <p className="font-semibold text-ink">
            <span className="sm:hidden">Ajoutez votre document</span>
            <span className="hidden sm:inline">
              Glissez vos fichiers ici <span className="font-normal text-muted-foreground">ou</span>
            </span>
          </p>
          <dl className="mt-2 grid gap-1 text-sm text-muted-foreground">
            <div>
              <dt className="inline font-semibold text-ink">Documents : </dt>
              <dd className="inline">PDF, Word, PowerPoint, texte ({MAX_UPLOAD_MB} Mo max.)</dd>
            </div>
            <div>
              <dt className="inline font-semibold text-ink">Images, audio et vidéo : </dt>
              <dd className="inline">PNG, JPG, WebP, MP3, WAV, M4A, MP4, MOV, WebM ({MAX_MEDIA_MB} Mo max.)</dd>
            </div>
          </dl>
          <p className="measure mx-auto mt-2 text-xs text-muted-foreground">
            Les images, l&apos;audio et la vidéo sont transformés en texte par l&apos;IA en ligne : il faut une clé API configurée.
          </p>
        </div>
        <Button type="button" variant={primary ? "default" : "outline"} size={primary ? "lg" : "default"} onClick={() => inputRef.current?.click()}>
          Choisir un fichier
        </Button>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT_ATTR}
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          onChange={(e) => {
            if (e.target.files?.length) void handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      <ul aria-live="polite" className="mt-3 space-y-2">
        <AnimatePresence initial={false}>
          {entries.map((e) => (
            <m.li
              key={e.id}
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
              className="flex items-start gap-3 rounded-md border border-line bg-card px-3 py-2.5 text-sm"
            >
              {e.status === "uploading" ? (
                <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-signal" aria-hidden="true" />
              ) : e.status === "done" ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
              ) : (
                <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden="true" />
              )}
              <div className="min-w-0 flex-1">
                <p className="flex justify-between gap-3">
                  <span className="truncate font-semibold text-ink">{e.name}</span>
                  <span className="tabular shrink-0 text-muted-foreground">{formatBytes(e.size)}</span>
                </p>
                {e.status === "uploading" ? (
                  <div className="mt-1.5 flex items-center gap-2">
                    <div
                      className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#e6ebf3]"
                      role="progressbar"
                      aria-label={`Envoi de ${e.name}`}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.round(e.progress * 100)}
                    >
                      <div className="h-full origin-left rounded-full bg-signal transition-transform" style={{ transform: `scaleX(${e.progress})` }} />
                    </div>
                    <span className="tabular w-10 text-right text-xs text-muted-foreground">{Math.round(e.progress * 100)} %</span>
                  </div>
                ) : e.status === "done" ? (
                  <p className="text-muted-foreground">Envoyé. QRYA lit le document, cela prend en général moins d&apos;une minute.</p>
                ) : (
                  <p className="text-danger">{e.error}</p>
                )}
              </div>
              {e.status !== "uploading" ? (
                <button
                  type="button"
                  onClick={() => setEntries((list) => list.filter((x) => x.id !== e.id))}
                  className="-m-1 rounded p-1 text-muted-foreground hover:text-ink"
                >
                  <X className="size-4" aria-hidden="true" />
                  <span className="sr-only">Retirer {e.name} de la liste</span>
                </button>
              ) : null}
            </m.li>
          ))}
        </AnimatePresence>
      </ul>
    </div>
  );
}
