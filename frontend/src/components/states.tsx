import { AlertTriangle, RotateCw } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export function ErrorState({
  error,
  onRetry,
  title = "Impossible de charger ces données",
  className,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
  className?: string;
}) {
  return (
    <div role="alert" className={cn("flex flex-col items-start gap-3 rounded-lg border border-danger/25 bg-danger-soft/60 p-5", className)}>
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 size-5 shrink-0 text-danger" aria-hidden="true" />
        <div>
          <p className="font-semibold text-ink">{title}</p>
          <p className="mt-1 text-sm text-[#5b2620]">{typeof error === "string" ? error : errorMessage(error)}</p>
        </div>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry} className="ml-8">
          <RotateCw aria-hidden="true" />
          Réessayer
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
  compact = false,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
  compact?: boolean;
}) {
  return (
    <div className={cn("flex flex-col items-start gap-3 rounded-lg border border-dashed bg-card/60", compact ? "p-4" : "p-6 sm:p-8", className)}
      style={{ borderColor: "var(--line-strong)" }}>
      <span className="grid size-10 place-items-center rounded-md bg-signal-soft text-signal">
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <div>
        <p className="font-display font-bold text-ink">{title}</p>
        {description ? <p className="measure mt-1 text-sm text-muted-foreground">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}
