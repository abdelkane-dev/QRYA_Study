import type { Metadata } from "next";
import { GenerateView, type WizardMode } from "./view";

export const metadata: Metadata = { title: "Créer une révision" };

const TYPES = ["mcq", "true_false", "flashcard", "summary", "open"];

/** `mode=pack` (fiche complète) ou `type=…` (un seul type) : une valeur inconnue est ignorée. */
function parseMode(mode?: string, type?: string): WizardMode | undefined {
  if (mode === "pack") return "pack";
  if (type && TYPES.includes(type)) return type as WizardMode;
  return undefined;
}

export default async function GeneratePage({
  searchParams,
}: {
  searchParams: Promise<{ course?: string; mode?: string; type?: string }>;
}) {
  const sp = await searchParams;
  return <GenerateView initialCourseId={sp.course ?? ""} initialMode={parseMode(sp.mode, sp.type)} />;
}
