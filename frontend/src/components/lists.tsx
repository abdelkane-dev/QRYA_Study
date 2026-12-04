import Link from "next/link";
import { ITEM_TYPE_LABELS, type GenerationSummary, type ItemType } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

export function GenerationRow({ g, courseTitle }: { g: GenerationSummary; courseTitle?: string }) {
  return (
    <li>
      <Link
        href={`/generations/${g.id}`}
        className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-3 hover:bg-secondary/60"
      >
        <span className="min-w-0">
          <span className="block truncate font-semibold text-ink">{g.title}</span>
          <span className="block truncate text-sm text-muted-foreground">
            {courseTitle ? `${courseTitle}, ` : ""}
            {formatDate(g.created_at)}
          </span>
        </span>
        {g.status === "failed" ? (
          <Badge tone="danger">Échec</Badge>
        ) : (
          <Badge tone="info">
            {ITEM_TYPE_LABELS[g.item_type as ItemType] ?? g.item_type} ({g.item_count})
          </Badge>
        )}
      </Link>
    </li>
  );
}

export function ListSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-4 py-2" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center justify-between gap-4">
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-3/5" />
            <Skeleton className="h-3 w-2/5" />
          </div>
          <Skeleton className="h-5 w-12 rounded-full" />
        </div>
      ))}
    </div>
  );
}
