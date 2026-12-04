import { cn } from "@/lib/utils";

/** Monogramme : un « Q » construit comme une carte de révision avec sa marque de validation. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-8", className)}>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="#2f5bea" />
      <circle cx="15" cy="15" r="7.2" fill="none" stroke="#fff" strokeWidth="3" />
      <path d="M18.5 18.5 24 24" stroke="#7ee2b0" strokeWidth="3.2" strokeLinecap="round" />
    </svg>
  );
}

export function Logo({ tone = "dark", className }: { tone?: "dark" | "light"; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className="flex flex-col leading-none">
        <span className={cn("font-display text-[1.05rem] font-extrabold tracking-tight", tone === "light" ? "text-white" : "text-ink")}>
          QRYA
        </span>
        <span className={cn("text-[0.72rem] font-semibold", tone === "light" ? "text-[#a9b8d6]" : "text-muted-foreground")}>
          Study Studio
        </span>
      </span>
    </span>
  );
}
