import type { Metadata } from "next";
import { AttemptView } from "./view";

export const metadata: Metadata = { title: "Correction" };

export default async function AttemptPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AttemptView attemptId={id} />;
}
