/**
 * Redirection après connexion : n'accepte qu'un chemin interne strict.
 * Refuse tout ce qui pourrait être interprété comme une autre origine par un navigateur
 * (« // », « /\ », tabulations/retours à la ligne ignorés par les navigateurs, schéma, etc.).
 */
export function safeNext(next: string | undefined | null, fallback = "/dashboard"): string {
  if (typeof next !== "string" || next.length === 0 || next.length > 2048) return fallback;
  // Un seul « / » au début, puis ni « / » ni « \ ».
  if (next[0] !== "/" || next[1] === "/" || next[1] === "\\") return fallback;
  // Caractères de contrôle, espaces et antislash : refusés partout (les navigateurs en retirent certains).
  if (/[\u0000- \u007f-\u009f\\]/.test(next)) return fallback;
  // Vérification finale : résolu contre une origine factice, le résultat doit y rester.
  try {
    const base = "http://internal.invalid";
    const url = new URL(next, base);
    if (url.origin !== base) return fallback;
  } catch {
    return fallback;
  }
  return next;
}
