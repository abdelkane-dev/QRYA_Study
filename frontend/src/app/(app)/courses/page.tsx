import type { Metadata } from "next";
import { CoursesView } from "./view";

export const metadata: Metadata = { title: "Mes cours" };

export default async function CoursesPage({ searchParams }: { searchParams: Promise<{ new?: string }> }) {
  const sp = await searchParams;
  return <CoursesView openNew={sp.new === "1"} />;
}
