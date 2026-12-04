import { CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";
import { DOCUMENT_STATUS_LABELS, type DocumentStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

/** Seuils de lecture d'un score (en %). */
export function scoreTone(pct: number): "success" | "info" | "warning" {
  if (pct >= 70) return "success";
  if (pct >= 40) return "info";
  return "warning";
}

const TONE_BAR = { success: "bg-success", info: "bg-signal", warning: "bg-warning" } as const;
const TONE_TEXT = { success: "text-success", info: "text-signal", warning: "text-warning" } as const;

export function ScoreBadge({ pct }: { pct: number | null }) {
  if (pct == null) return <Badge tone="outline">Non noté</Badge>;
  return (
    <Badge tone={scoreTone(pct)} className="tabular">
      {pct} %
    </Badge>
  );
}

/** Jauge horizontale fine : la valeur est toujours écrite en clair à côté. */
export function ScoreBar({ pct, className, label }: { pct: number | null; className?: string; label: string }) {
  const tone = pct == null ? null : scoreTone(pct);
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
        aria-valuetext={pct == null ? "Aucune donnée" : `${pct} %`}
        className="h-2 flex-1 overflow-hidden rounded-full bg-[#e6ebf3]"
      >
        {pct != null && tone ? (
          <div className={cn("h-full rounded-full", TONE_BAR[tone])} style={{ width: `${Math.max(pct, 2)}%` }} />
        ) : null}
      </div>
      <span className={cn("tabular w-12 text-right text-sm font-bold", tone ? TONE_TEXT[tone] : "text-muted-foreground")}>
        {pct == null ? "—" : `${pct} %`}
      </span>
    </div>
  );
}

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const label = DOCUMENT_STATUS_LABELS[status];
  switch (status) {
    case "ready":
      return (
        <Badge tone="success">
          <CheckCircle2 aria-hidden="true" />
          {label}
        </Badge>
      );
    case "failed":
      return (
        <Badge tone="danger">
          <XCircle aria-hidden="true" />
          {label}
        </Badge>
      );
    case "processing":
      return (
        <Badge tone="info">
          <Loader2 className="animate-spin" aria-hidden="true" />
          {label}
        </Badge>
      );
    default:
      return (
        <Badge tone="neutral">
          <CircleDashed aria-hidden="true" />
          {label}
        </Badge>
      );
  }
}
