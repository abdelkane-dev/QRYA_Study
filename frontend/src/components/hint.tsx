"use client";

import { useEffect, useId, useRef, useState } from "react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { cn } from "@/lib/utils";

/**
 * Petite bulle « ? » : une explication courte, ouverte au clic (ou au clavier), fermée par Échap,
 * un clic ailleurs ou un second clic. Fonctionne au toucher, contrairement à l'attribut title.
 */
export function Hint({
  label,
  children,
  className,
  align = "center",
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
  /** Côté d'ancrage de la bulle : « end » près du bord droit, « start » près du bord gauche. */
  align?: "start" | "center" | "end";
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    function onPointer(e: PointerEvent) {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <span ref={root} className={cn("relative inline-flex align-middle", className)}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-label={`Aide : ${label}`}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "grid size-6 place-items-center rounded-full border text-xs font-bold transition-colors",
          open ? "border-signal bg-signal text-white" : "border-input bg-card text-muted-foreground hover:border-signal hover:text-signal",
        )}
      >
        ?
      </button>
      <AnimatePresence>
        {open ? (
          <span
            className={cn(
              "absolute top-full z-50 mt-2 block w-64 max-w-[calc(100vw-2rem)]",
              align === "center" && "left-1/2 -translate-x-1/2",
              align === "start" && "left-0",
              align === "end" && "right-0",
            )}
          >
            <m.span
              id={id}
              role="note"
              initial={{ opacity: 0, y: -4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.15 }}
              className="block rounded-lg bg-ink px-3.5 py-3 text-left text-sm font-normal leading-snug text-white shadow-lg"
            >
              {children}
            </m.span>
          </span>
        ) : null}
      </AnimatePresence>
    </span>
  );
}
