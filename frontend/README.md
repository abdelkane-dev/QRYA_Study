# QRYA Study Studio : frontend

Next.js 16 (App Router) + TypeScript strict + Tailwind CSS 4 + composants shadcn/ui (Radix) + `motion` pour les animations.

## Installation

```powershell
cd frontend
npm install
copy .env.example .env.local   # puis ajuster si besoin
```

## Lancement

| Commande | Rôle |
|---|---|
| `npm run dev` | Serveur de développement sur http://localhost:3000 |
| `npm run build` puis `npm start` | Build et serveur de production |
| `npm run lint` | ESLint (règles Next + React Hooks + TypeScript) |
| `npm run typecheck` | `tsc --noEmit` |

Le backend FastAPI doit tourner (par défaut sur http://localhost:8000). S'il est arrêté, l'interface affiche un message clair (« Le serveur QRYA ne répond pas ») : aucune donnée simulée n'est affichée.

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | URL du backend (sans `/api/v1`). Lue **côté serveur Next** par le proxy. |
| `API_URL` | (vide) | Optionnelle, prioritaire sur la précédente. Variable serveur pure. |
| `NEXT_PUBLIC_MAX_UPLOAD_MB` | `20` | Taille max des documents, affichée et vérifiée avant l'envoi (le backend reste l'autorité : `MAX_UPLOAD_MB`). |
| `NEXT_PUBLIC_MAX_MEDIA_MB` | `20` | Idem pour les images, l'audio et la vidéo. Le proxy refuse en 413 (message français) un envoi plus gros que la plus grande des deux limites. |

Aucun secret n'est nécessaire côté frontend.

## Architecture

- `src/lib/api.ts` : client API typé. Les types reflètent `backend/app/contracts/generation.py` (items) et `backend/app/schemas/*.py` (ressources). Erreurs normalisées `{"error": {code, message}}` -> `ApiError` avec message en français.
- **Authentification** : `POST /api/auth/login|register|logout` (routes Next) appellent FastAPI et rangent le JWT dans un **cookie httpOnly** (`SameSite=Lax`, `Secure` + préfixe `__Host-` en production). Le JavaScript du navigateur ne voit jamais le token.
- **Proxy** : `src/app/api/proxy/[...path]/route.ts` relaie `/api/proxy/*` vers `<backend>/api/v1/*` en ajoutant `Authorization: Bearer`. Contrôle d'origine (anti-CSRF) sur les requêtes qui modifient des données, délai max 180 s (générations longues), 401 -> cookie effacé puis retour à la connexion.
- **Routes privées** : `src/proxy.ts` (ex-middleware) redirige vers `/login` sans cookie de session.
- `src/lib/use-api.ts` : petit cache de requêtes (affichage immédiat de la dernière donnée, rafraîchissement, polling conditionnel : les documents en traitement sont relus toutes les 3 s).
- `src/lib/engine-preference.ts` + `src/components/engine-switcher.tsx` : sélecteur de moteur toujours visible dans la barre du haut (un clic). Alimenté par `GET /engines` (relu toutes les 60 s) ; un moteur indisponible reste visible, grisé, avec sa raison au survol. Choix mémorisé dans `localStorage`, utilisé par défaut dans l'assistant de génération (modifiable pour une génération donnée). Le moteur `custom` deviendra sélectionnable dès que le backend le déclare disponible, sans changement de code.
- Polices auto-hébergées (`src/fonts`, licence OFL) : Schibsted Grotesk (titres) et Atkinson Hyperlegible (texte, conçue pour la lisibilité). Aucun appel à Google Fonts.
- Graphiques en SVG maison (`src/components/charts.tsx`), sans librairie : infobulle au survol et au clavier, tableau de données accessible.

## Pages et parcours

Navigation en 5 entrées : **Accueil** (`/dashboard`), **Mes cours** (`/courses`), **Réviser** (`/history`, qui regroupe aussi `/generate`, `/generations/[id]` et `/attempts/[id]`), **Progression** (`/progress`), **Profil** (`/profile`, avec déconnexion). Aide : `/help` (« Comment ça marche ? » + questions fréquentes), accessible depuis la barre latérale, l'icône « ? » mobile et le profil.

- Accueil : tant que l'étudiant n'a pas fini, carte « Commencer en 3 étapes » (créer un cours, importer un document, générer un quiz), cochées d'après `GET /dashboard` (cours, documents prêts, générations), avec un seul gros bouton vers l'étape suivante. Ensuite : « Refaire ce quiz », 3 repères (score moyen, quiz passés, temps), derniers quiz, cours.
- Assistant `/generate` en 3 étapes (document, type avec icône et phrase, nombre et difficulté avec valeurs par défaut) ; écran d'attente sans fausse progression ; message et action conseillée si la génération est indisponible ou échoue.
- Bulles « ? » (`src/components/hint.tsx`) : ouvertes au clic, fermées par Échap ; fonctionnent au toucher.
- Quiz : la génération est chargée avec `hide_answers=true` (QCM, vrai/faux) ; la correction vient du résultat de la tentative. Questions ouvertes : chargées sans masquage (l'auto-évaluation a besoin de la réponse attendue).
- Téléchargements (CSV, Anki, JSON) : repliés en bas de la page d'un contenu.
- Changement de mot de passe : si le backend renvoie un jeton frais (`PATCH /me`), le proxy le range dans le cookie httpOnly et le retire de la réponse (`session_renewed: true`) ; sinon déconnexion puis `/login?reason=password`.
- Import : documents (PDF, Word, PowerPoint, texte) et médias (images, audio, vidéo, transformés en texte par l'IA en ligne) ; messages clairs pour `ocr_unavailable` / `transcription_unavailable`.

## Serveur factice (DEV UNIQUEMENT)

`dev-mock/server.mjs` imite l'API pour tester l'interface sans le backend. **Jamais utilisé en production** (refuse de démarrer avec `NODE_ENV=production`) ; ses contenus sont marqués `[DEV MOCK]`.

```powershell
node dev-mock/server.mjs                     # port 8010
$env:API_URL="http://localhost:8010"; npm run dev
```

## Accessibilité et performance

Navigation clavier complète (lien d'évitement, focus visible, groupes radio natifs), contrastes AA, `aria-live` pour les statuts, `prefers-reduced-motion` respecté (`MotionConfig reducedMotion="user"` + CSS). `LazyMotion` (`domAnimation`) pour limiter le JavaScript d'animation ; animations limitées à `transform`/`opacity`.
