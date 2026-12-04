"use client";

import { Cpu, Globe } from "lucide-react";
import { api, engineLabel } from "@/lib/api";
import { resolveEngine, setPreferredEngine, usePreferredEngine } from "@/lib/engine-preference";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { useToast } from "@/components/toaster";

/** Libellés courts pour l'écran étroit. */
const SHORT: Record<string, string> = { api: "En ligne", custom: "QRYA" };

/**
 * « Générer avec : IA en ligne / Modèle QRYA », toujours visible dans la barre du haut. Un clic suffit.
 * Un moteur indisponible reste affiché, grisé, avec sa raison (survol, lecteur d'écran, et message au clic
 * pour les écrans tactiles). La liste est relue toutes les 60 s : un moteur qui devient disponible
 * devient sélectionnable tout seul, sans changement de code.
 */
export function EngineSwitcher({ compact = false }: { compact?: boolean }) {
  const engines = useApi("engines", api.engines, { refreshInterval: 60_000 });
  const preferred = usePreferredEngine();
  const current = resolveEngine(engines.data, preferred);
  const { notify } = useToast();

  if (engines.error && !engines.data) {
    return (
      <span className="text-xs text-muted-foreground" title="La liste n'a pas pu être chargée. Elle sera relue dans une minute.">
        Génération indisponible
      </span>
    );
  }
  if (!engines.data) return <span className="skeleton h-8 w-40 rounded-md" aria-hidden="true" />;

  return (
    <div className="flex items-center gap-2">
      {!compact ? (
        <span id="engine-switcher-label" className="text-sm text-muted-foreground">
          Générer avec
        </span>
      ) : null}
      <div
        role="radiogroup"
        aria-label={compact ? "Générer avec" : undefined}
        aria-labelledby={compact ? undefined : "engine-switcher-label"}
        className="inline-flex rounded-full border border-line bg-card p-0.5"
      >
        {engines.data.map((e) => {
          const active = current === e.name;
          const reason = e.available ? null : e.reason || "indisponible pour le moment";
          const Icon = e.name === "custom" ? Cpu : Globe;
          const label = engineLabel(e.name);
          return (
            <button
              key={e.name}
              type="button"
              role="radio"
              aria-checked={active}
              // aria-disabled (et non disabled) : la raison reste lisible au survol et au clic.
              aria-disabled={!e.available}
              aria-describedby={reason ? `engine-reason-${e.name}` : undefined}
              title={reason ? `${label} : ${reason}` : label}
              onClick={() => {
                if (e.available) setPreferredEngine(e.name);
                else notify(`${label} indisponible : ${reason}.`, "error");
              }}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[0.8rem] font-semibold transition-colors",
                active && "bg-ink text-white",
                !active && e.available && "text-ink hover:bg-secondary",
                !e.available && "cursor-not-allowed text-[#6b7891] opacity-70",
              )}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              {compact ? (SHORT[e.name] ?? label) : label}
              {reason ? (
                <span id={`engine-reason-${e.name}`} className="sr-only">
                  Indisponible : {reason}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}
