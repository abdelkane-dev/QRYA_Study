/**
 * Client API typé de QRYA Study Studio.
 *
 * - Items : miroir de `backend/app/contracts/generation.py` (contrat figé) + `id`/`position` ajoutés par l'API.
 * - Ressources : miroir des schémas Pydantic `backend/app/schemas/*.py` (auth, course, document,
 *   generation, quiz, stats) et des endpoints `/api/v1` de `docs/ARCHITECTURE.md`.
 * - Le navigateur ne parle JAMAIS directement au backend : il passe par le proxy Next
 *   (`/api/proxy/*`) qui ajoute le JWT stocké dans un cookie httpOnly. Le token n'est donc
 *   jamais lisible par du JavaScript côté client.
 */

/* ------------------------------------------------------------------ */
/* Contrat de génération (contracts/generation.py)                     */
/* ------------------------------------------------------------------ */

export type Difficulty = "easy" | "medium" | "hard";
export type ItemType = "mcq" | "true_false" | "open" | "flashcard" | "summary";
export type EngineName = "api" | "custom";

export interface SourceRef {
  document_id: string;
  chunk_id?: string | null;
  page?: number | null;
  section?: string | null;
  quote?: string | null;
}

interface ItemBase {
  /** Ajoutés par l'API (GenerationOut.items = item du contrat + id + position). */
  id: string;
  position: number;
  /** Absente si l'API masque les réponses (hide_answers). */
  explanation?: string;
  source?: SourceRef | null;
  difficulty?: Difficulty;
}

export interface McqItem extends ItemBase {
  type: "mcq";
  question: string;
  options: string[];
  /** Toujours présent sur les générations récentes ; absent = QCM à réponse unique. */
  multiple?: boolean;
  /** Absent si l'API masque les réponses (hide_answers). Première bonne réponse. */
  correct_answer?: string;
  /** Toutes les bonnes réponses (2 ou plus si multiple). Masqué comme correct_answer. */
  correct_answers?: string[];
}

export interface TrueFalseItem extends ItemBase {
  type: "true_false";
  /** Courte mise en situation à afficher avant l'affirmation. */
  context?: string | null;
  statement: string;
  correct_answer?: boolean;
}

export interface OpenItem extends ItemBase {
  type: "open";
  question: string;
  expected_answer?: string;
  key_points?: string[];
}

export interface FlashcardItem extends ItemBase {
  type: "flashcard";
  front: string;
  back: string;
  /** Indice court (facultatif), à montrer avant de retourner la carte. */
  hint?: string | null;
  /** Type de carte (facultatif). */
  kind?: FlashcardKind | null;
}

export type FlashcardKind = "definition" | "difference" | "example" | "process" | "why";

export interface SummaryItem extends ItemBase {
  type: "summary";
  heading: string;
  content: string;
  bullet_points: string[];
  /** Glossaire du résumé (facultatif). */
  key_terms?: Array<{ term: string; definition: string }>;
}

export type Item = McqItem | TrueFalseItem | OpenItem | FlashcardItem | SummaryItem;
export type QuizItem = McqItem | TrueFalseItem | OpenItem;

export interface UsageInfo {
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  latency_ms?: number | null;
  cost_usd?: number | null;
}

/* ------------------------------------------------------------------ */
/* Ressources (schemas/*.py)                                           */
/* ------------------------------------------------------------------ */

/** schemas/common.py — Page[T] */
export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

/** schemas/auth.py — UserOut */
export interface User {
  id: string;
  email: string;
  full_name: string | null;
  created_at: string;
}

/** schemas/auth.py — UserUpdateIn (current_password requis pour email / mot de passe) */
export interface UserUpdateInput {
  full_name?: string | null;
  email?: string;
  current_password?: string;
  new_password?: string;
}

/** schemas/course.py — CourseOut */
export interface Course {
  id: string;
  title: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  document_count: number;
}

export interface CourseInput {
  title: string;
  description?: string | null;
}

export type DocumentStatus = "uploaded" | "processing" | "ready" | "failed";

/** schemas/document.py — DocumentOut */
export interface StudyDocument {
  id: string;
  course_id: string;
  original_filename: string;
  extension: string;
  mime_type: string;
  size_bytes: number;
  status: DocumentStatus;
  error_message: string | null;
  page_count: number | null;
  chunk_count: number;
  warnings: string[];
  created_at: string;
  processed_at: string | null;
}

/** schemas/document.py — ChunkOut */
export interface DocumentChunk {
  id: string;
  document_id: string;
  chunk_index: number;
  text: string;
  page: number | null;
  section: string | null;
  char_count: number;
}

/** schemas/generation.py — EngineStatusOut */
export interface EngineInfo {
  name: EngineName | string;
  available: boolean;
  /** Raison d'indisponibilité (clé absente, checkpoint absent…). */
  reason: string | null;
  model: string | null;
}

export type GenerationStatus = "completed" | "failed";

/** schemas/generation.py — GenerationSummaryOut */
export interface GenerationSummary {
  id: string;
  course_id: string;
  title: string;
  item_type: ItemType;
  count_requested: number;
  item_count: number;
  difficulty: Difficulty;
  engine: EngineName;
  model: string | null;
  language: string;
  section: string | null;
  document_ids: string[];
  status: GenerationStatus;
  error_code: string | null;
  error_message: string | null;
  usage: UsageInfo;
  warnings: string[];
  created_at: string;
}

/** schemas/generation.py — GenerationOut */
export interface Generation extends GenerationSummary {
  items: Item[];
}

/** schemas/generation.py — GenerationCreate */
export interface CreateGenerationInput {
  course_id: string;
  document_ids: string[];
  item_type: ItemType;
  count: number;
  difficulty: Difficulty;
  engine: EngineName;
  section?: string;
  language?: string;
  title?: string;
}

/** schemas/quiz.py — AnswerIn */
export interface AttemptAnswer {
  question_id: string;
  /** string[] pour un QCM à réponses multiples (textes des options cochées). */
  answer: string | string[] | boolean | null;
  /** Questions ouvertes uniquement. */
  self_assessment?: "correct" | "incorrect" | null;
}

/** schemas/quiz.py — AttemptCreate */
export interface CreateAttemptInput {
  answers: AttemptAnswer[];
  duration_seconds: number;
  started_at?: string;
}

/** schemas/quiz.py — QuestionResult */
export interface QuestionResult {
  question_id: string;
  position: number;
  item_type: ItemType;
  status: "correct" | "incorrect" | "unanswered";
  is_correct: boolean;
  self_assessed: boolean;
  /** string[] pour un QCM multiple, string / boolean sinon. */
  user_answer: unknown;
  correct_answer: unknown;
  explanation: string | null;
}

/** schemas/quiz.py — AttemptSummaryOut */
export interface AttemptSummary {
  id: string;
  generation_id: string;
  course_id: string;
  score: number;
  total_count: number;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  self_assessed_count: number;
  duration_seconds: number;
  started_at: string | null;
  submitted_at: string;
}

/** schemas/quiz.py — AttemptOut */
export interface Attempt extends AttemptSummary {
  results: QuestionResult[];
}

/** schemas/stats.py — DashboardOut */
export interface DashboardData {
  courses_count: number;
  documents_count: number;
  documents_by_status: Record<string, number>;
  generations_count: number;
  generations_by_type: Record<string, number>;
  flashcards_count: number;
  questions_count: number;
  attempts_count: number;
  average_score: number | null;
  best_score: number | null;
  questions_answered: number;
  /** Questions posées, non répondues comprises (dénominateur du score et de accuracy). */
  questions_asked?: number;
  correct_answers: number;
  accuracy: number | null;
  study_seconds: number;
  recent_attempts: AttemptSummary[];
}

/** schemas/stats.py — CourseProgressOut */
export interface CourseProgress {
  course_id: string;
  course_title: string;
  attempts_count: number;
  questions_answered: number;
  /** Questions posées, non répondues comprises (dénominateur du score et de accuracy). */
  questions_asked?: number;
  correct_answers: number;
  accuracy: number | null;
  average_score: number | null;
  best_score: number | null;
  last_score: number | null;
  study_seconds: number;
  last_attempt_at: string | null;
}

/** schemas/stats.py — ProgressOut */
export interface ProgressData {
  courses: CourseProgress[];
  daily: Array<{ day: string; attempts: number; average_score: number }>;
  by_item_type: Array<{ item_type: ItemType; answered: number; asked?: number; correct: number; accuracy: number | null }>;
}

export type ExportFormat = "csv" | "anki" | "json";

/* ------------------------------------------------------------------ */
/* Erreurs                                                             */
/* ------------------------------------------------------------------ */

/** Erreur normalisée : le backend renvoie `{"error": {"code", "message"}}`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const FALLBACK_MESSAGES: Record<number, string> = {
  400: "La demande est invalide. Vérifiez les champs puis réessayez.",
  401: "Votre session a expiré. Reconnectez-vous.",
  403: "Vous n'avez pas accès à cette ressource.",
  404: "Élément introuvable : il a peut-être été supprimé.",
  409: "Cette action entre en conflit avec des données existantes.",
  413: "Le fichier est trop volumineux.",
  415: "Ce format de fichier n'est pas accepté.",
  422: "Certains champs sont invalides.",
  429: "Trop de demandes en peu de temps. Patientez un instant puis réessayez.",
  500: "Le serveur a rencontré une erreur. Réessayez dans un moment.",
  502: "Le serveur QRYA ne répond pas. Vérifiez que l'API est démarrée puis réessayez.",
  503: "Le service est momentanément indisponible.",
  504: "Le serveur a mis trop de temps à répondre.",
};

/** Durée d'attente lisible à partir de l'en-tête Retry-After (secondes). */
function waitText(retryAfter: string | null | undefined): string | null {
  const s = Number(retryAfter);
  if (!Number.isFinite(s) || s <= 0) return null;
  if (s < 60) return `${Math.ceil(s)} s`;
  if (s < 3600) return `${Math.ceil(s / 60)} min`;
  return `${Math.ceil(s / 3600)} h`;
}

/** Messages clairs pour les codes d'erreur qui demandent une action précise. */
function messageForCode(code: string, retryAfter?: string | null): string | null {
  const wait = waitText(retryAfter);
  switch (code) {
    case "login_locked":
      return `Trop de tentatives de connexion. Pour protéger votre compte, réessayez ${wait ? `dans ${wait}` : "un peu plus tard"}.`;
    case "user_quota_exceeded":
      return `Vous avez atteint votre limite de générations avec « IA en ligne » pour aujourd'hui. Essayez « Modèle QRYA »${wait ? `, ou revenez dans ${wait}` : ", ou revenez demain"}.`;
    case "generation_in_progress":
      return "Une génération est déjà en cours sur votre compte. Attendez qu'elle se termine, puis relancez.";
    case "ocr_unavailable":
      return "Cette image n'a pas pu être lue : la lecture des images passe par l'IA en ligne, qui n'est pas configurée (clé API manquante). Importez plutôt un PDF ou un document Word.";
    case "transcription_unavailable":
      return "Ce fichier audio ou vidéo n'a pas pu être transcrit : la transcription passe par l'IA en ligne, qui n'est pas configurée (clé API manquante). Importez plutôt un document texte.";
    case "server_busy":
      return `Le serveur est très sollicité en ce moment. Réessayez ${wait ? `dans ${wait}` : "dans quelques secondes"}.`;
    default:
      return null;
  }
}

/** Transforme n'importe quel corps d'erreur en ApiError lisible. */
export function toApiError(status: number, body: unknown, retryAfter?: string | null): ApiError {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    const err = b.error as Record<string, unknown> | undefined;
    if (err && typeof err.message === "string") {
      const code = typeof err.code === "string" ? err.code : "error";
      return new ApiError(status, code, messageForCode(code, retryAfter) ?? err.message);
    }
    // FastAPI non enveloppé : {"detail": "..."} ou {"detail": [{msg, loc}]}
    if (typeof b.detail === "string") return new ApiError(status, "error", b.detail);
    if (Array.isArray(b.detail)) {
      const msgs = b.detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : null))
        .filter(Boolean);
      if (msgs.length) return new ApiError(status, "validation_error", msgs.join(" ; "));
    }
  }
  return new ApiError(status, `http_${status}`, FALLBACK_MESSAGES[status] ?? `Erreur inattendue (code ${status}).`);
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.name === "AbortError") return "La demande a été annulée.";
  return "Une erreur inattendue s'est produite. Rechargez la page puis réessayez.";
}

/* ------------------------------------------------------------------ */
/* Transport                                                           */
/* ------------------------------------------------------------------ */

const PROXY = "/api/proxy";

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

interface RequestOptions {
  method?: Method;
  body?: unknown;
  signal?: AbortSignal;
}

function redirectToLogin() {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (pathname.startsWith("/login") || pathname.startsWith("/register")) return;
  // Rechargement complet voulu : il vide le cache client de la session expirée.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/login?expired=1&next=${encodeURIComponent(pathname + search)}`);
}

async function send<T>(url: string, { method = "GET", body, signal }: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res: Response;
  try {
    res = await fetch(url, { method, headers, body: payload, signal, credentials: "same-origin", cache: "no-store" });
  } catch (e) {
    if (e instanceof Error && e.name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "Connexion impossible. Vérifiez votre réseau puis réessayez.");
  }

  if (res.status === 204) return undefined as T;

  const isJson = res.headers.get("content-type")?.includes("application/json");
  const data: unknown = isJson ? await res.json().catch(() => null) : await res.text().catch(() => null);

  if (!res.ok) {
    if (res.status === 401 && !url.startsWith("/api/auth/")) redirectToLogin();
    throw toApiError(res.status, data, res.headers.get("retry-after"));
  }
  return data as T;
}

function request<T>(path: string, options?: RequestOptions): Promise<T> {
  return send<T>(`${PROXY}${path}`, options);
}

/** Accepte une Page {items,…} ou une liste brute. */
function asList<T>(raw: unknown): T[] {
  if (Array.isArray(raw)) return raw as T[];
  if (raw && typeof raw === "object" && Array.isArray((raw as { items?: unknown }).items)) {
    return (raw as { items: T[] }).items;
  }
  return [];
}

function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

const enc = (value: string) => encodeURIComponent(value);

/* ------------------------------------------------------------------ */
/* Endpoints                                                           */
/* ------------------------------------------------------------------ */

export const auth = {
  login: (input: { email: string; password: string }) =>
    send<{ user: User | null }>("/api/auth/login", { method: "POST", body: input }),
  register: (input: { email: string; password: string; full_name?: string }) =>
    send<{ user: User | null }>("/api/auth/register", { method: "POST", body: input }),
  logout: () => send<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
};

interface ListParams {
  limit?: number;
  offset?: number;
}

export const api = {
  me: () => request<User>("/me"),
  /** `session_renewed` : le proxy a rangé le jeton frais (changement de mot de passe) dans le cookie. */
  updateMe: (input: UserUpdateInput) =>
    request<User & { session_renewed?: boolean }>("/me", { method: "PATCH", body: input }),

  courses: async (p: ListParams = {}) => asList<Course>(await request<unknown>(`/courses${qs({ limit: 100, ...p })}`)),
  course: (courseId: string) => request<Course>(`/courses/${enc(courseId)}`),
  createCourse: (input: CourseInput) => request<Course>("/courses", { method: "POST", body: input }),
  updateCourse: (courseId: string, input: Partial<CourseInput>) =>
    request<Course>(`/courses/${enc(courseId)}`, { method: "PATCH", body: input }),
  deleteCourse: (courseId: string) => request<void>(`/courses/${enc(courseId)}`, { method: "DELETE" }),

  documents: async (courseId: string, p: ListParams = {}) =>
    asList<StudyDocument>(await request<unknown>(`/courses/${enc(courseId)}/documents${qs({ limit: 100, ...p })}`)),
  document: (documentId: string) => request<StudyDocument>(`/documents/${enc(documentId)}`),
  deleteDocument: (documentId: string) => request<void>(`/documents/${enc(documentId)}`, { method: "DELETE" }),
  documentChunks: async (documentId: string, p: ListParams = {}) =>
    asList<DocumentChunk>(await request<unknown>(`/documents/${enc(documentId)}/chunks${qs({ limit: 50, ...p })}`)),
  uploadDocument: (courseId: string, file: File, signal?: AbortSignal) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return request<StudyDocument>(`/courses/${enc(courseId)}/documents`, { method: "POST", body: form, signal });
  },

  engines: async () => asList<EngineInfo>(await request<unknown>("/engines")),
  generations: async (p: ListParams & { course_id?: string; item_type?: ItemType; status?: GenerationStatus } = {}) =>
    asList<GenerationSummary>(await request<unknown>(`/generations${qs({ limit: 50, ...p })}`)),
  /** `hideAnswers` : sans les corrections (quiz), qui arrivent ensuite avec le résultat de la tentative. */
  generation: (generationId: string, opts: { hideAnswers?: boolean } = {}) =>
    request<Generation>(`/generations/${enc(generationId)}${opts.hideAnswers ? "?hide_answers=true" : ""}`),
  createGeneration: (input: CreateGenerationInput) => request<Generation>("/generations", { method: "POST", body: input }),

  createAttempt: (generationId: string, input: CreateAttemptInput) =>
    request<Attempt>(`/generations/${enc(generationId)}/attempts`, { method: "POST", body: input }),
  attempts: async (p: ListParams & { generation_id?: string; course_id?: string } = {}) =>
    asList<AttemptSummary>(await request<unknown>(`/attempts${qs({ limit: 50, ...p })}`)),
  attempt: (attemptId: string) => request<Attempt>(`/attempts/${enc(attemptId)}`),

  dashboard: () => request<DashboardData>("/dashboard"),
  progress: () => request<ProgressData>("/progress"),
};

/**
 * Envoi d'un document avec suivi de progression (XHR : fetch ne donne pas la progression d'upload).
 * Champ multipart : `file`.
 */
export function uploadDocumentWithProgress(
  courseId: string,
  file: File,
  onProgress: (ratio: number) => void,
  signal?: AbortSignal,
): Promise<StudyDocument> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${PROXY}/courses/${enc(courseId)}/documents`);
    xhr.setRequestHeader("Accept", "application/json");
    xhr.responseType = "text";
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as StudyDocument);
      else {
        if (xhr.status === 401) redirectToLogin();
        reject(toApiError(xhr.status, data, xhr.getResponseHeader("retry-after")));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, "network_error", "L'envoi a échoué : connexion interrompue."));
    xhr.onabort = () => reject(new ApiError(0, "aborted", "Envoi annulé."));
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    const form = new FormData();
    form.append("file", file, file.name);
    xhr.send(form);
  });
}

/** Taille max indicative côté client (le backend reste l'autorité : MAX_UPLOAD_MB, 20 par défaut). */
export const MAX_UPLOAD_MB = Number(process.env.NEXT_PUBLIC_MAX_UPLOAD_MB) || 20;
/** Taille max indicative pour les images, l'audio et la vidéo (le backend reste l'autorité). */
export const MAX_MEDIA_MB = Number(process.env.NEXT_PUBLIC_MAX_MEDIA_MB) || 14;
export const DOCUMENT_EXTENSIONS = ["pdf", "docx", "pptx", "txt"] as const;
/** Transformés en texte par l'IA en ligne (OCR, transcription). */
export const MEDIA_EXTENSIONS = ["png", "jpg", "jpeg", "webp", "mp3", "wav", "m4a", "mp4", "mov", "webm"] as const;
export const ACCEPTED_EXTENSIONS = [...DOCUMENT_EXTENSIONS, ...MEDIA_EXTENSIONS] as const;
export function isMediaExtension(ext: string): boolean {
  return (MEDIA_EXTENSIONS as readonly string[]).includes(ext.toLowerCase().replace(/^\./, ""));
}

/** URL de téléchargement (le cookie de session est envoyé automatiquement au proxy). */
export function exportUrl(generationId: string, format: ExportFormat): string {
  return `${PROXY}/generations/${enc(generationId)}/export${qs({ format })}`;
}

/* ------------------------------------------------------------------ */
/* Libellés et helpers d'affichage                                     */
/* ------------------------------------------------------------------ */

export const ITEM_TYPE_LABELS: Record<ItemType, string> = {
  mcq: "QCM",
  true_false: "Vrai ou faux",
  open: "Questions ouvertes",
  flashcard: "Flashcards",
  summary: "Résumé",
};

export const DIFFICULTY_LABELS: Record<Difficulty, string> = {
  easy: "Facile",
  medium: "Moyen",
  hard: "Difficile",
};

export const ENGINE_LABELS: Record<EngineName, string> = {
  api: "IA en ligne",
  custom: "Modèle QRYA",
};

export function engineLabel(name: string): string {
  return name === "api" || name === "custom" ? ENGINE_LABELS[name] : name;
}

export const DOCUMENT_STATUS_LABELS: Record<DocumentStatus, string> = {
  uploaded: "En attente de traitement",
  processing: "Traitement en cours",
  ready: "Prêt",
  failed: "Échec du traitement",
};

/** Bonnes réponses d'un QCM (anciennes générations : seulement correct_answer). */
export function mcqCorrectAnswers(item: McqItem): string[] | undefined {
  if (item.correct_answers?.length) return item.correct_answers;
  return item.correct_answer !== undefined ? [item.correct_answer] : undefined;
}

/** Normalise une réponse (string, string[], null) en liste de textes. */
export function toAnswerList(v: unknown): string[] {
  if (Array.isArray(v)) return v.map(String);
  if (v == null || v === "") return [];
  return [String(v)];
}

export function isQuizType(t: string): t is "mcq" | "true_false" | "open" {
  return t === "mcq" || t === "true_false" || t === "open";
}

/** Score d'une tentative en % : calculé depuis les compteurs (fiable quelle que soit l'échelle de `score`). */
export function attemptPercent(a: Pick<AttemptSummary, "score" | "correct_count" | "total_count">): number | null {
  if (a.total_count > 0) return Math.round((a.correct_count / a.total_count) * 100);
  return scorePercent(a.score);
}

/** Arrondit un score de l'API (toujours un pourcentage 0–100) en pourcentage entier. */
export function scorePercent(value: number | null | undefined): number | null {
  if (value == null || !Number.isFinite(value)) return null;
  return Math.round(Math.max(0, Math.min(100, value)));
}
