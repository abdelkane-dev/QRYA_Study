import type { Metadata } from "next";
import { PackView } from "./view";

export const metadata: Metadata = { title: "Fiche de révision" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_IDS = 8;

/** `ids` vient de l'adresse : on ne garde que des identifiants valides, sans doublon, 8 au plus. */
function parseIds(raw: string | string[] | undefined): string[] {
  const text = Array.isArray(raw) ? raw.join(",") : (raw ?? "");
  return [...new Set(text.split(",").map((s) => s.trim()).filter((s) => UUID.test(s)))].slice(0, MAX_IDS);
}

export default async function PackPage({ searchParams }: { searchParams: Promise<{ ids?: string | string[] }> }) {
  const sp = await searchParams;
  return <PackView ids={parseIds(sp.ids)} />;
}
