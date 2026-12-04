import type { Metadata } from "next";
import { GenerationView } from "./view";

export const metadata: Metadata = { title: "Révision" };

export default async function GenerationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <GenerationView generationId={id} />;
}
