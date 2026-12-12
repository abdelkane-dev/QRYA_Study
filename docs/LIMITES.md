# Limites connues

Ce document liste ce qui ne marche pas encore, ce qui n'est pas testé, et ce qu'il ne faut pas promettre. Il est à jour au 2 déc. 2026.

## Modèle perso

- **Non entraîné pour la génération.** Le seul calcul réel est un essai de pré-entraînement de 400 pas sur un modèle de ~0,97 M de paramètres : perte de validation 4,36 (perplexité ≈ 79). Ce checkpoint n'a pas de `manifest.json` et n'est pas utilisable par l'application.
- **Étape instruct jamais menée à terme.** Aucun modèle capable de produire un quiz n'existe.
- **Données.** Le corpus (~5 000 mots) a été rédigé localement pour le projet et n'a pas été relu par un expert. Les paires d'entraînement sont **synthétiques**, produites par gabarits à partir de phrases définitoires. Aucune donnée réelle n'est prétendue.
- **Attendu même après entraînement** : distracteurs peu pertinents, erreurs de fond, qualité très inférieure à un modèle commercial. Le décodage contraint garantit le format des sorties, pas leur justesse.
- **Évaluation** : `evaluate.py` n'a jamais été exécuté sur un modèle instruct.

## Moteur API

- **Aucun appel à un vrai fournisseur.** Les tests utilisent un faux transport HTTP. La clé, le modèle et la compatibilité réelle restent à vérifier.
- **Identifiant du modèle** : à vérifier chez le fournisseur ; aucun modèle n'est codé en dur.
- **Coût** : non calculé sans tarifs `API_ENGINE_PRICE_*`.
- **Incohérence de configuration** : `.env.example` mentionne `openai`, le code attend `openai_compatible`.

## Documents

- **OCR, audio, vidéo : codés, jamais testés contre le vrai Google.** Ils fonctionnent uniquement avec `API_ENGINE_PROVIDER=gemini` + clé + modèle (voir « Médias » ci-dessous). Sans cela : erreur claire `ocr_unavailable` / `transcription_unavailable`, jamais de texte inventé. pytesseract et RapidOCR restent des solutions de repli non installées et non testées.
- **Embeddings** : non faits. La sélection des passages repose sur BM25 (recherche lexicale).
- **Nettoyage** : une ligne répétée en haut ou en bas de page est retirée si elle apparaît sur au moins 50 % des pages. Certaines césures peuvent être mal recollées.

## Médias (images, PDF scannés, audio, vidéo)

Formats : png, jpg, jpeg, webp, mp3, wav, m4a, mp4, mov, webm (signature du fichier vérifiée, pas seulement l'extension). Les mkv, avi, ogg, flac, heic ne sont pas acceptés.

- **Jamais testé en réel.** Les tests utilisent un faux transport HTTP ; un faux serveur local a servi à vérifier le chemin complet (client, sous-processus). Le comportement réel de Gemini (formats acceptés, qualité, limites de votre compte) n'est pas constaté.
- **Taille : 14 Mo par fichier** (`MAX_MEDIA_UPLOAD_MB`, `MEDIA_INLINE_MAX_MB`). C'est la limite de 20 Mo par requête de Gemini, base64 compris. Au-delà : refus à l'import (HTTP 413) ou erreur `media_too_large` en français. Il n'y a pas d'envoi par l'API Files de Google : une vidéo de cours longue (souvent plusieurs centaines de Mo) **ne passe pas**. Il faut la compresser ou la découper. Ordre de grandeur : un MP3 de 14 Mo dure environ 15 minutes à 128 kbit/s.
- **Coût.** Chaque lecture est facturée à votre compte Google selon le modèle (voir les tarifs dans la doc Google). Ordres de grandeur documentés : audio ≈ 32 tokens par seconde ; vidéo ≈ 100 tokens par seconde en basse résolution ; image ≈ 258 tokens par tuile de 768 px. Une page de PDF scanné = une requête d'image. Le palier gratuit existe mais est limité par minute et par jour. Le coût de ces lectures n'est pas compté dans le quota par utilisateur (`API_QUOTA_*`) ni dans le champ `cost_usd` des générations ; seuls la limite d'imports (30 par heure et par utilisateur) et `MEDIA_OCR_MAX_PAGES` (40 pages) bornent la dépense.
- **Qualité dépendante de Gemini.** L'OCR peut se tromper sur l'écriture manuscrite, les formules, les tableaux et les scans de mauvaise qualité (le modèle écrit `[illisible]` ou `[inaudible]` quand il le signale, mais il peut aussi se tromper sans le dire). La transcription peut mal gérer les accents forts, le bruit, plusieurs voix, les mots techniques. Chaque document lu ainsi porte un avertissement « relisez avant de réviser ». Aucune mesure de précision n'a été faite.
- **Horodatages** : « mm:ss » donnés par le modèle, approximatifs (souvent à quelques secondes près), parfois absents. Ils servent de repère de source (`section`, ex. « 02:10–03:05 »), pas de preuve exacte.
- **Réponse trop longue** : au-delà de `MEDIA_MAX_OUTPUT_TOKENS` la transcription échoue avec un message clair plutôt que d'être tronquée en silence.
- **Délai** : 180 s par appel HTTP, 600 s pour tout le traitement d'un fichier ; un PDF scanné de nombreuses pages peut dépasser et échouer.
- **Quotas** : le rythme (`API_ENGINE_RPM`) est tenu **dans un fichier** ; deux imports simultanés ne se coordonnent pas entre eux (compteurs par processus), donc un 429 de Google reste possible. Il est signalé (`provider_quota_exceeded`).
- **Confidentialité.** Le contenu des pages, images, audios et vidéos est **envoyé à Google**. Ne pas importer de document confidentiel ou de données personnelles sans en avoir le droit. Voir les conditions de Google pour l'usage des données selon le palier (gratuit ou payant).
- **Injection de prompt** : un média peut contenir des instructions ; le prompt demande de les transcrire sans les suivre, ce qui réduit le risque sans le supprimer. Le texte lu est ensuite traité comme tout contenu de cours non fiable.
- **Vidéo** : seule la bande son et le texte affiché à l'écran sont visés ; le contenu purement visuel (schémas sans texte) n'est pas décrit.
- **Interface** : la liste des extensions acceptées du frontend (`DOCUMENT_EXTENSIONS` dans `frontend/src/lib/api.ts`) n'a pas encore été mise à jour : tant qu'elle ne l'est pas, l'interface refuse ces fichiers avant l'envoi.

## Base et traitement en arrière-plan

- **PostgreSQL non testé** : Docker n'était pas démarré. Les tests passent sur SQLite.
- **Traitement des documents** : `BackgroundTasks` de FastAPI, en mémoire du processus. Pas de file persistante (Redis ou Celery) ; un redémarrage pendant un traitement peut laisser un document bloqué (non vérifié).
- **Génération synchrone** : `POST /generations` attend la réponse du moteur. Le proxy du frontend laisse 180 s.
- **Stockage** : disque local (`backend/storage/`), pas S3.
- **Pas de limitation de débit** sur la connexion ni sur la génération (prévu).

## Interface

- **Non vérifiée contre le vrai backend.** Elle a été testée contre le serveur factice `dev-mock`. Un passage de bout en bout reste à faire.
- **Pas de tests automatisés** (unitaires ni e2e). Seuls `typecheck`, `lint` et `build` sont exécutés.
- **Flashcards** : le suivi « su / à revoir » reste dans la session, car il n'existe pas d'endpoint serveur pour cela.
- **Pages non testées dans le navigateur** : flashcards, résumé, historique, correction, progression, profil, export.

## Sécurité et déploiement

- **Rien n'est déployé.** Aucune configuration de production n'a été testée.
- **OpenAPI désactivée** en production.
- **Licence PyMuPDF (AGPL-3.0)** : l'extraction PDF utilise PyMuPDF (`pymupdf`), sous licence AGPL ; un service web accessible à des tiers qui l'intègre doit publier son code source sous AGPL, ou acheter une licence commerciale (Artifex), ou remplacer la bibliothèque (ex. pypdf, BSD). `pymupdf4llm`/`pymupdf_layout` ne sont pas utilisés.
- **Audit de sécurité** : voir [rapports/PROGRESS.md](rapports/PROGRESS.md) et [rapports/SECURITY_AUDIT.md](rapports/SECURITY_AUDIT.md).

## Évolutions prévues (non faites)

File de tâches persistante, stockage S3, embeddings, OCR réel, limitation de débit. Ne pas les présenter comme faits.
