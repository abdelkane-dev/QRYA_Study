import type { Metadata } from "next";
import { HistoryView } from "./view";

export const metadata: Metadata = { title: "Réviser" };

export default async function HistoryPage({ searchParams }: { searchParams: Promise<{ tab?: string }> }) {
  const sp = await searchParams;
  return <HistoryView initialTab={sp.tab === "attempts" ? "attempts" : "generations"} />;
}
