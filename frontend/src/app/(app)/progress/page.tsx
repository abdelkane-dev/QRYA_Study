import type { Metadata } from "next";
import { ProgressView } from "./view";

export const metadata: Metadata = { title: "Progression" };

export default function ProgressPage() {
  return <ProgressView />;
}
