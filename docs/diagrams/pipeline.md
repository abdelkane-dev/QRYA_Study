# Pipeline : du document au quiz

Séquences d'après `backend/app/services/document_service.py`, `generation_service.py` et `quiz_service.py`.

## 1. Import et traitement d'un document

```mermaid
sequenceDiagram
    actor E as Étudiant
    participant F as Frontend (Next)
    participant B as Backend (FastAPI)
    participant S as Stockage privé
    participant D as Traitement (tâche de fond)
    participant DB as Base

    E->>F: Dépose un fichier
    F->>B: POST /courses/{id}/documents (multipart)
    B->>B: Validation : extension, MIME, taille, magic bytes, nom nettoyé
    B->>S: Enregistre sous une clé serveur
    B->>DB: Document (statut uploaded)
    B-->>F: 201 + document
    B->>D: Lance le traitement (BackgroundTasks)
    D->>DB: statut processing
    D->>D: process_file : extraction, nettoyage, découpage (~800 car.)
    alt Succès
        D->>DB: DocumentChunk (pages et sections conservées), statut ready
    else Échec (fichier protégé, vide, corrompu, sans texte...)
        D->>DB: statut failed + message
    end
    F->>B: GET /courses/{id}/documents (relu toutes les 3 s pendant le traitement)
    B-->>F: statut
```

## 2. Génération

```mermaid
sequenceDiagram
    actor E as Étudiant
    participant F as Frontend (Next)
    participant B as Backend (FastAPI)
    participant DB as Base
    participant R as Recherche (BM25)
    participant M as Moteur (api ou custom)
    participant V as Validation

    E->>F: Choisit documents, type, nombre, difficulté, moteur
    F->>B: POST /generations
    B->>DB: Charge les chunks des documents ready (appartenant à l'utilisateur)
    B->>R: select_chunks dans le budget GENERATION_MAX_CONTEXT_CHARS
    B->>M: get_engine(engine), is_available()
    alt Moteur indisponible
        B-->>F: 409 engine_unavailable (raison)
    else Disponible
        B->>M: generate(request)
        alt Échec moteur (timeout, quota, erreur fournisseur)
            M-->>B: EngineError
            B->>DB: Génération en statut failed (historique)
            B-->>F: code d'erreur (504, 429, 502 ou 409)
        else Sortie reçue
            M-->>B: GenerationResult
            B->>V: validate_result (schéma, réponse correcte, doublons, sources réelles)
            B->>DB: Questions ou flashcards, statut completed
            B-->>F: 201 + items
        end
    end
```

## 3. Quiz : réponses et correction

```mermaid
sequenceDiagram
    actor E as Étudiant
    participant F as Frontend (Next)
    participant B as Backend (FastAPI)
    participant DB as Base

    E->>F: Répond aux questions
    F->>B: POST /generations/{id}/attempts (réponses, durée)
    B->>DB: Charge les bonnes réponses (serveur seul)
    B->>B: Correction : QCM (casse ignorée), vrai/faux, ouvertes = auto-évaluation
    B->>DB: QuizAttempt + mise à jour de UserProgress (même transaction)
    B-->>F: score, non répondues, détail par question
    F->>B: GET /dashboard, GET /progress
    B->>DB: Calculs par cours, par jour, par type
    B-->>F: statistiques
```

## Points à retenir

- Les **documents sont des données non fiables** : ils sont placés dans un bloc délimité dans le prompt.
- La **validation est côté serveur** : un item invalide ou une source inventée est refusé ou signalé.
- Le détail d'une génération peut être demandé avec `hide_answers=true` (mode quiz) : les bonnes réponses ne sont alors pas renvoyées.
- Les étapes d'import (`processing`) sont en mémoire du processus, sans file persistante (voir [LIMITES.md](../LIMITES.md)).
