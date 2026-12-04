/**
 * ============================================================================
 *  DEV UNIQUEMENT — SERVEUR FACTICE POUR TESTER L'INTERFACE SANS LE BACKEND.
 *  N'EST JAMAIS UTILISÉ PAR L'APPLICATION EN PRODUCTION.
 *  Les contenus « générés » ici sont des textes de test marqués [DEV MOCK],
 *  pas des sorties d'un moteur d'IA.
 * ============================================================================
 *
 * Lancement :  node dev-mock/server.mjs        (port 8010 par défaut, MOCK_PORT pour changer)
 * Puis :       API_URL=http://localhost:8010 npm run dev
 *
 * Imite les schémas de backend/app/schemas/*.py (données en mémoire, perdues à l'arrêt).
 */
import http from "node:http";
import { randomUUID } from "node:crypto";

// Refus de démarrer en production ou dès qu'une variable typique d'hébergement/production est détectée.
const PROD_MARKERS = ["VERCEL", "VERCEL_ENV", "NETLIFY", "RAILWAY_ENVIRONMENT", "RENDER", "FLY_APP_NAME", "KUBERNETES_SERVICE_HOST", "DYNO", "AWS_EXECUTION_ENV", "K_SERVICE", "WEBSITE_SITE_NAME"];
const detected = PROD_MARKERS.filter((k) => process.env[k]);
if (process.env.NODE_ENV === "production" || process.env.APP_ENV === "production" || detected.length > 0) {
  console.error(`dev-mock refuse de démarrer : environnement de production détecté (${["NODE_ENV/APP_ENV", ...detected].join(", ")}).`);
  process.exit(1);
}

const PORT = Number(process.env.MOCK_PORT) || 8010;
const now = () => new Date().toISOString();
const db = { users: [], tokens: new Map(), courses: [], documents: [], generations: [], attempts: [] };

const send = (res, status, body) => {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(body === undefined ? "" : JSON.stringify(body));
};
const err = (res, status, code, message) => send(res, status, { error: { code, message } });
const page = (items) => ({ items, total: items.length, limit: 100, offset: 0 });

async function readBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  return Buffer.concat(chunks);
}
const json = async (req) => {
  try {
    return JSON.parse((await readBody(req)).toString("utf8") || "{}");
  } catch {
    return {};
  }
};

function auth(req) {
  const t = (req.headers.authorization || "").replace(/^Bearer /, "");
  return db.tokens.get(t);
}

function userOut(u) {
  return { id: u.id, email: u.email, full_name: u.full_name, created_at: u.created_at };
}

function courseOut(c) {
  return { ...c, document_count: db.documents.filter((d) => d.course_id === c.id).length };
}

function mockItems(type, count, docId) {
  const src = { document_id: docId, chunk_id: null, page: 1, section: "Introduction", quote: "[DEV MOCK] Passage de test." };
  return Array.from({ length: count }, (_, i) => {
    const base = { id: randomUUID(), position: i, explanation: `[DEV MOCK] Explication de test n°${i + 1}.`, source: src, difficulty: "medium" };
    switch (type) {
      case "mcq":
        {
          const multiple = i % 3 === 1;
          const correct_answers = multiple ? ["Option B", "Option D"] : ["Option B"];
          return { ...base, type, question: `[DEV MOCK] Question de test n°${i + 1} ?`, options: ["Option A", "Option B", "Option C", "Option D"], multiple, correct_answer: correct_answers[0], correct_answers };
        }
      case "true_false":
        return { ...base, type, context: i % 2 === 0 ? "[DEV MOCK] Un étudiant relit son cours avant l'examen." : null, statement: `[DEV MOCK] Affirmation de test n°${i + 1}.`, correct_answer: i % 2 === 0 };
      case "open":
        return { ...base, type, question: `[DEV MOCK] Question ouverte n°${i + 1} ?`, expected_answer: "[DEV MOCK] Réponse attendue.", key_points: ["Point 1", "Point 2"] };
      case "flashcard":
        return { ...base, type, front: `[DEV MOCK] Notion n°${i + 1}`, back: "[DEV MOCK] Définition de test.", hint: i % 2 === 0 ? "[DEV MOCK] Pensez au début du chapitre." : null, kind: ["definition", "difference", "example", "process", "why"][i % 5] };
      default:
        return { ...base, type: "summary", heading: `[DEV MOCK] Section ${i + 1}`, content: "[DEV MOCK] Contenu de test du résumé.", bullet_points: ["Idée 1", "Idée 2"], key_terms: [{ term: "Terme A", definition: "[DEV MOCK] Définition du terme A." }, { term: "Terme B", definition: "[DEV MOCK] Définition du terme B." }] };
    }
  });
}

function summary(g) {
  const { items, ...rest } = g;
  void items;
  return rest;
}

function attemptSummary(a) {
  const { results, ...rest } = a;
  void results;
  return rest;
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  const p = url.pathname.replace(/^\/api\/v1/, "");
  const m = req.method;
  const seg = p.split("/").filter(Boolean);

  // ---- Auth publique
  if (m === "POST" && p === "/auth/register") {
    const b = await json(req);
    if (!b.email || !b.password || b.password.length < 8) return err(res, 422, "validation_error", "E-mail valide et mot de passe de 8 caractères minimum requis.");
    if (db.users.some((u) => u.email === b.email.toLowerCase())) return err(res, 409, "email_taken", "Un compte existe déjà avec cette adresse e-mail.");
    const u = { id: randomUUID(), email: b.email.toLowerCase(), full_name: b.full_name ?? null, password: b.password, created_at: now() };
    db.users.push(u);
    return send(res, 201, userOut(u));
  }
  if (m === "POST" && p === "/auth/login") {
    const b = await json(req);
    const u = db.users.find((x) => x.email === String(b.email || "").toLowerCase() && x.password === b.password);
    if (!u) return err(res, 401, "invalid_credentials", "Adresse e-mail ou mot de passe incorrect.");
    const token = randomUUID();
    db.tokens.set(token, u);
    return send(res, 200, { access_token: token, token_type: "bearer", expires_in: 28800, user: userOut(u) });
  }

  const user = auth(req);
  if (!user) return err(res, 401, "unauthorized", "Authentification requise.");

  if (m === "POST" && p === "/auth/logout") return send(res, 200, { message: "ok" });
  if (p === "/me") {
    if (m === "GET") return send(res, 200, userOut(user));
    if (m === "PATCH") {
      const b = await json(req);
      if ((b.email || b.new_password) && b.current_password !== user.password) return err(res, 400, "bad_password", "Mot de passe actuel incorrect.");
      if ("full_name" in b) user.full_name = b.full_name;
      if (b.email) user.email = b.email;
      if (b.new_password) {
        user.password = b.new_password;
        // Comme le vrai backend : anciens jetons révoqués, jeton frais renvoyé.
        for (const [t, u] of db.tokens) if (u === user) db.tokens.delete(t);
        const token = randomUUID();
        db.tokens.set(token, user);
        return send(res, 200, { ...userOut(user), access_token: token, token_type: "bearer", expires_in: 28800 });
      }
      return send(res, 200, { ...userOut(user), access_token: null, token_type: null, expires_in: null });
    }
  }

  // ---- Cours
  if (p === "/courses" && m === "GET") return send(res, 200, page(db.courses.filter((c) => c.user_id === user.id).map(courseOut)));
  if (p === "/courses" && m === "POST") {
    const b = await json(req);
    if (!b.title?.trim()) return err(res, 422, "validation_error", "Titre requis.");
    const c = { id: randomUUID(), user_id: user.id, title: b.title.trim(), description: b.description ?? null, created_at: now(), updated_at: now() };
    db.courses.push(c);
    return send(res, 201, courseOut(c));
  }
  if (seg[0] === "courses" && seg[1]) {
    const c = db.courses.find((x) => x.id === seg[1] && x.user_id === user.id);
    if (!c) return err(res, 404, "not_found", "Cours introuvable.");
    if (seg.length === 2) {
      if (m === "GET") return send(res, 200, courseOut(c));
      if (m === "PATCH") {
        Object.assign(c, await json(req), { updated_at: now() });
        return send(res, 200, courseOut(c));
      }
      if (m === "DELETE") {
        db.courses = db.courses.filter((x) => x !== c);
        db.documents = db.documents.filter((d) => d.course_id !== c.id);
        res.writeHead(204);
        return res.end();
      }
    }
    if (seg[2] === "documents") {
      if (m === "GET") return send(res, 200, page(db.documents.filter((d) => d.course_id === c.id)));
      if (m === "POST") {
        const body = await readBody(req);
        const name = /filename="([^"]+)"/.exec(body.toString("latin1"))?.[1] ?? "document.pdf";
        const ext = name.split(".").pop().toLowerCase();
        if (!["pdf", "txt", "docx", "pptx"].includes(ext)) return err(res, 415, "unsupported_media_type", "Format non accepté.");
        const d = {
          id: randomUUID(), course_id: c.id, original_filename: name, extension: ext, mime_type: "application/octet-stream",
          size_bytes: body.length, status: "uploaded", error_message: null, page_count: null, chunk_count: 0, warnings: [],
          created_at: now(), processed_at: null,
        };
        db.documents.unshift(d);
        setTimeout(() => (d.status = "processing"), 1500);
        setTimeout(() => {
          if (name.toLowerCase().includes("echec")) Object.assign(d, { status: "failed", error_message: "Texte illisible : le PDF semble être une image scannée." });
          else Object.assign(d, { status: "ready", page_count: 12, chunk_count: 34, processed_at: now() });
        }, 5000);
        return send(res, 201, d);
      }
    }
  }
  if (seg[0] === "documents" && seg[1] && m === "DELETE") {
    db.documents = db.documents.filter((d) => d.id !== seg[1]);
    res.writeHead(204);
    return res.end();
  }

  // ---- Moteurs / générations
  if (p === "/engines") {
    return send(res, 200, [
      { name: "api", available: true, reason: null, model: "dev-mock" },
      { name: "custom", available: false, reason: "checkpoint du modèle QRYA absent (ml/checkpoints/)", model: null },
    ]);
  }
  if (p === "/generations" && m === "GET") {
    let list = db.generations.filter((g) => g.user_id === user.id);
    if (url.searchParams.get("course_id")) list = list.filter((g) => g.course_id === url.searchParams.get("course_id"));
    if (url.searchParams.get("item_type")) list = list.filter((g) => g.item_type === url.searchParams.get("item_type"));
    return send(res, 200, page(list.map(summary)));
  }
  if (p === "/generations" && m === "POST") {
    const b = await json(req);
    if (b.engine !== "api") return err(res, 503, "engine_unavailable", "Le modèle QRYA n'est pas disponible : checkpoint absent.");
    await new Promise((r) => setTimeout(r, 1200));
    const items = mockItems(b.item_type, Math.min(b.count, 50), b.document_ids[0]);
    const titles = { mcq: "QCM", true_false: "Vrai ou faux", open: "Questions ouvertes", flashcard: "Flashcards", summary: "Résumé" };
    const course = db.courses.find((c) => c.id === b.course_id);
    const g = {
      id: randomUUID(), user_id: user.id, course_id: b.course_id, title: `${titles[b.item_type]} : ${course?.title ?? "cours"}`,
      item_type: b.item_type, count_requested: b.count, item_count: items.length, difficulty: b.difficulty, engine: "api",
      model: "dev-mock", language: "fr", section: b.section ?? null, document_ids: b.document_ids, status: "completed",
      error_code: null, error_message: null, usage: { latency_ms: 1200 }, warnings: [], created_at: now(), items,
    };
    db.generations.unshift(g);
    return send(res, 201, g);
  }
  if (seg[0] === "generations" && seg[1]) {
    const g = db.generations.find((x) => x.id === seg[1] && x.user_id === user.id);
    if (!g) return err(res, 404, "not_found", "Génération introuvable.");
    if (seg.length === 2 && m === "GET") {
      // Comme le vrai backend : hide_answers=true retire les corrections des questions.
      if (url.searchParams.get("hide_answers") !== "true") return send(res, 200, g);
      const HIDDEN = ["correct_answer", "correct_answers", "expected_answer", "key_points", "explanation"];
      const items = g.items.map((it) =>
        ["mcq", "true_false", "open"].includes(it.type) ? Object.fromEntries(Object.entries(it).filter(([k]) => !HIDDEN.includes(k))) : it,
      );
      return send(res, 200, { ...g, items });
    }
    if (seg[2] === "export") {
      const f = url.searchParams.get("format");
      res.writeHead(200, { "content-type": "text/plain; charset=utf-8", "content-disposition": `attachment; filename="qrya-${g.id}.${f === "json" ? "json" : f === "anki" ? "txt" : "csv"}"` });
      return res.end(f === "json" ? JSON.stringify(g.items, null, 2) : g.items.map((i) => `${i.question ?? i.statement ?? i.front ?? i.heading};${i.explanation}`).join("\n"));
    }
    if (seg[2] === "attempts" && m === "POST") {
      const b = await json(req);
      const results = g.items.map((it) => {
        const a = b.answers.find((x) => x.question_id === it.id);
        const given = a?.answer ?? null;
        let status = "unanswered";
        if (it.type === "open") status = a?.self_assessment ?? (given ? "incorrect" : "unanswered");
        else if (given !== null && it.type === "mcq" && it.multiple) {
          const g = Array.isArray(given) ? given : [given];
          status = g.length === it.correct_answers.length && g.every((t) => it.correct_answers.includes(t)) ? "correct" : "incorrect";
        } else if (given !== null) status = given === it.correct_answer ? "correct" : "incorrect";
        return {
          question_id: it.id, position: it.position, item_type: it.type, status, is_correct: status === "correct",
          self_assessed: it.type === "open" && Boolean(a?.self_assessment), user_answer: given,
          correct_answer: it.type === "open" ? it.expected_answer : it.multiple ? it.correct_answers : it.correct_answer, explanation: it.explanation,
        };
      });
      const correct = results.filter((r) => r.status === "correct").length;
      const att = {
        id: randomUUID(), user_id: user.id, generation_id: g.id, course_id: g.course_id, score: results.length ? Math.round((10000 * correct) / results.length) / 100 : 0,
        total_count: results.length, correct_count: correct, incorrect_count: results.filter((r) => r.status === "incorrect").length,
        unanswered_count: results.filter((r) => r.status === "unanswered").length, self_assessed_count: results.filter((r) => r.self_assessed).length,
        duration_seconds: b.duration_seconds, started_at: b.started_at ?? null, submitted_at: now(), results,
      };
      db.attempts.unshift(att);
      return send(res, 201, att);
    }
  }
  if (p === "/attempts") {
    let list = db.attempts.filter((a) => a.user_id === user.id);
    if (url.searchParams.get("generation_id")) list = list.filter((a) => a.generation_id === url.searchParams.get("generation_id"));
    return send(res, 200, page(list.map(attemptSummary)));
  }
  if (seg[0] === "attempts" && seg[1]) {
    const a = db.attempts.find((x) => x.id === seg[1] && x.user_id === user.id);
    return a ? send(res, 200, a) : err(res, 404, "not_found", "Tentative introuvable.");
  }

  // ---- Statistiques
  const mine = (arr) => arr.filter((x) => x.user_id === user.id);
  if (p === "/dashboard") {
    const atts = mine(db.attempts);
    const gens = mine(db.generations);
    const docs = db.documents.filter((d) => mine(db.courses).some((c) => c.id === d.course_id));
    const answered = atts.reduce((s, a) => s + a.correct_count + a.incorrect_count, 0);
    const correct = atts.reduce((s, a) => s + a.correct_count, 0);
    const byStatus = {};
    docs.forEach((d) => (byStatus[d.status] = (byStatus[d.status] ?? 0) + 1));
    return send(res, 200, {
      courses_count: mine(db.courses).length, documents_count: docs.length, documents_by_status: byStatus,
      generations_count: gens.length, generations_by_type: {},
      flashcards_count: gens.filter((g) => g.item_type === "flashcard").reduce((s, g) => s + g.item_count, 0),
      questions_count: gens.filter((g) => g.item_type !== "flashcard").reduce((s, g) => s + g.item_count, 0),
      attempts_count: atts.length,
      average_score: atts.length ? atts.reduce((s, a) => s + a.score, 0) / atts.length : null,
      best_score: atts.length ? Math.max(...atts.map((a) => a.score)) : null,
      questions_answered: answered, correct_answers: correct, accuracy: answered ? (100 * correct) / answered : null,
      study_seconds: atts.reduce((s, a) => s + a.duration_seconds, 0), recent_attempts: atts.slice(0, 5).map(attemptSummary),
    });
  }
  if (p === "/progress") {
    const atts = mine(db.attempts);
    const byDay = new Map();
    atts.forEach((a) => {
      const d = a.submitted_at.slice(0, 10);
      const e = byDay.get(d) ?? { day: d, attempts: 0, sum: 0 };
      e.attempts += 1;
      e.sum += a.score;
      byDay.set(d, e);
    });
    return send(res, 200, {
      courses: mine(db.courses).map((c) => {
        const ca = atts.filter((a) => a.course_id === c.id);
        const ans = ca.reduce((s, a) => s + a.correct_count + a.incorrect_count, 0);
        const cor = ca.reduce((s, a) => s + a.correct_count, 0);
        return {
          course_id: c.id, course_title: c.title, attempts_count: ca.length, questions_answered: ans, correct_answers: cor,
          accuracy: ans ? (100 * cor) / ans : null, average_score: ca.length ? ca.reduce((s, a) => s + a.score, 0) / ca.length : null,
          best_score: null, last_score: ca[0]?.score ?? null, study_seconds: 0, last_attempt_at: ca[0]?.submitted_at ?? null,
        };
      }),
      daily: [...byDay.values()].map((e) => ({ day: e.day, attempts: e.attempts, average_score: e.sum / e.attempts })),
      by_item_type: [],
    });
  }

  return err(res, 404, "not_found", "Route inconnue (dev-mock).");
});

// Boucle locale uniquement : jamais exposé sur le réseau.
server.listen(PORT, "127.0.0.1", () => console.log(`[DEV UNIQUEMENT] dev-mock QRYA sur http://127.0.0.1:${PORT}/api/v1`));
