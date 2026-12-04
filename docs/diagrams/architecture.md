# Architecture

Vue d'ensemble des composants, d'après le code réel (`frontend/src`, `backend/app`, `ml/`).

```mermaid
flowchart LR
    subgraph Navigateur
        UI["Pages Next.js<br/>(App Router, React)"]
    end

    subgraph Frontend["frontend/ (Next.js, port 3000)"]
        AuthRoutes["Routes /api/auth/*<br/>(JWT en cookie httpOnly)"]
        Proxy["Proxy /api/proxy/*<br/>(ajoute Bearer, anti-CSRF)"]
    end

    subgraph Backend["backend/ (FastAPI, /api/v1, port 8000)"]
        Routes["api/routes<br/>auth, courses, documents,<br/>generations, stats"]
        Services["services/<br/>generation, document, quiz,<br/>export, stats"]
        Integrations["services/integrations.py<br/>(chargement tardif)"]
        Storage["storage/LocalFileStorage<br/>(backend/storage/, privé)"]
        DB[("Base : PostgreSQL<br/>ou SQLite")]
    end

    subgraph Documents["app/documents/"]
        Pipeline["process_file<br/>extraction, nettoyage, découpage"]
        Retrieval["select_chunks<br/>BM25"]
    end

    subgraph AI["app/ai/"]
        Registry["registry.py<br/>get_engine / list_engines"]
        Validation["validation.py<br/>validate_result"]
        ApiEngine["api_engine/<br/>ApiEngine (httpx)"]
        CustomEngine["custom_engine/adapter.py<br/>CustomEngine (torch paresseux)"]
    end

    Provider["Fournisseur LLM externe<br/>(Anthropic / compatible OpenAI)"]
    Checkpoint["ml/checkpoints/&lt;nom&gt;/<br/>manifest.json + poids"]
    MLCode["ml/qrya_gpt/<br/>(entraînement, plugin)"]

    UI --> AuthRoutes
    UI --> Proxy
    Proxy -->|"HTTP + Bearer"| Routes
    Routes --> Services
    Services --> DB
    Services --> Storage
    Services --> Integrations
    Integrations --> Pipeline
    Integrations --> Retrieval
    Integrations --> Registry
    Integrations --> Validation
    Registry --> ApiEngine
    Registry --> CustomEngine
    ApiEngine -->|"si clé et modèle configurés"| Provider
    CustomEngine -->|"si manifest valide"| Checkpoint
    MLCode -. "produit" .-> Checkpoint
```

## Notes

- **Moteur indisponible** : `ApiEngine` sans clé ou `CustomEngine` sans manifest renvoient `available = false` avec une raison. Aucun contenu n'est simulé.
- **Le frontend ne voit jamais le JWT** : il passe par ses routes Next.
- **Les modules documents et moteurs sont chargés à la demande** (`integrations.py`) : une absence n'empêche pas le démarrage.
- Le détail des endpoints est dans [ARCHITECTURE.md](../ARCHITECTURE.md).
