"use client";

import { api, isQuizType, type FlashcardItem, type QuizItem, type SummaryItem } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { ErrorState } from "@/components/states";
import { QuizPlayer } from "@/components/study/quiz-player";
import { FlashcardDeck } from "@/components/study/flashcard-deck";
import { SummaryView } from "@/components/study/summary-view";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Contenu d'une génération (quiz, cartes ou résumé), sans en-tête.
 * Partagé par la page d'un contenu et par la fiche de révision (onglets).
 * Utilise les mêmes clés de cache que la page : pas de requête en double.
 */
export function GenerationBody({ generationId, docName }: { generationId: string; docName: (id: string) => string | undefined }) {
  // Réponses masquées : la correction arrive avec le résultat de la tentative (serveur).
  const gen = useApi(`generation:${generationId}`, () => api.generation(generationId, { hideAnswers: true }));
  const g = gen.data;
  // Questions ouvertes : l'auto-évaluation a besoin de la réponse attendue, chargée à part.
  const full = useApi(g?.item_type === "open" ? `generation:${generationId}:full` : null, () => api.generation(generationId));

  if (gen.error && !g) return <ErrorState error={gen.error} onRetry={gen.refresh} title="Ce contenu n'a pas pu être chargé" />;
  if (!g) return <Skeleton className="mx-auto h-80 max-w-3xl rounded-xl" />;

  const items = (g.item_type === "open" ? full.data?.items : g.items) ?? [];
  const quizItems = items.filter((i): i is QuizItem => i.type === "mcq" || i.type === "true_false" || i.type === "open");
  const cards = items.filter((i): i is FlashcardItem => i.type === "flashcard");
  const sections = items.filter((i): i is SummaryItem => i.type === "summary");

  if (g.status === "failed") {
    return (
      <ErrorState
        error={g.error_message || "La génération a échoué ; aucun contenu n'a été produit."}
        title="La création a échoué"
      />
    );
  }
  if (g.item_type === "open" && !full.data) {
    return full.error ? (
      <ErrorState error={full.error} onRetry={full.refresh} title="Les questions n'ont pas pu être chargées" />
    ) : (
      <Skeleton className="mx-auto h-80 max-w-3xl rounded-xl" />
    );
  }
  if (items.length === 0) return <p className="text-muted-foreground">Ce contenu est vide.</p>;
  if (isQuizType(g.item_type)) return <QuizPlayer generationId={g.id} items={quizItems} docName={docName} />;
  if (g.item_type === "flashcard") return <FlashcardDeck items={cards} docName={docName} generationId={g.id} />;
  return <SummaryView items={sections} docName={docName} />;
}
