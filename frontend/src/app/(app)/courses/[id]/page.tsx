import type { Metadata } from "next";
import { CourseDetailView } from "./view";

export const metadata: Metadata = { title: "Cours" };

export default async function CourseDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CourseDetailView courseId={id} />;
}
