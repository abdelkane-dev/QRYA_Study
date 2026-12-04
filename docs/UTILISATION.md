# Utilisation : parcours étudiant

Ce guide suit le parcours d'un étudiant, de l'inscription au suivi de ses résultats. Les écrans sont ceux de l'interface Next.js (voir [frontend/README.md](../frontend/README.md)).

## 1. Compte

1. Ouvrir http://localhost:3000 puis **Créer un compte** (`/register`).
2. Se connecter (`/login`). Le jeton est gardé dans un cookie `httpOnly` : le navigateur ne le voit pas.
3. Le bouton « Se déconnecter » révoque le jeton côté serveur.

## 2. Créer un cours

Dans **Cours** (`/courses`), créez un cours (nom, description). Chaque cours regroupe ses documents et ses révisions. Un étudiant ne voit que ses propres cours.

## 3. Importer des documents

Dans un cours (`/courses/[id]`) :

- Formats acceptés : **PDF, TXT, DOCX, PPTX**.
- Taille maximale : **20 Mo** par défaut (`MAX_UPLOAD_MB`).
- Glissez le fichier dans la zone, ou cliquez pour choisir.

Le document passe par les statuts suivants :

| Statut | Signification |
|---|---|
| `uploaded` | Fichier reçu, pas encore lu |
| `processing` | Extraction et découpage en cours (la liste se rafraîchit toutes les 3 s) |
| `ready` | Prêt : on peut générer à partir de ce document |
| `failed` | Échec, avec un message (fichier protégé, vide, corrompu, etc.) |

Un PDF scanné (images sans texte) ne peut pas être lu : il n'y a pas d'OCR. Le document passera en `failed` avec un message clair.

## 4. Générer une révision

Dans **Générer** (`/generate`) :

1. Choisir le cours et un ou plusieurs documents `ready`.
2. Choisir le type : **QCM**, **vrai/faux**, **question ouverte**, **flashcards** ou **résumé**.
3. Choisir le nombre d'items (de 1 à 50, 10 par défaut) et la difficulté (facile, moyen, difficile).
4. Vérifier le **moteur** dans la barre du haut. Un moteur grisé est indisponible ; son motif s'affiche au survol.

Si le moteur choisi est indisponible, l'application refuse la génération et explique pourquoi. Elle ne fabrique jamais de contenu de remplacement.

Les passages envoyés au moteur sont choisis par recherche lexicale (BM25) dans la limite de `GENERATION_MAX_CONTEXT_CHARS`.

## 5. Réviser

- **QCM, vrai/faux, ouvertes** (`/generations/[id]`) : répondre question par question. La correction est faite par le serveur. Chaque réponse affiche la source (document, page ou section) et une explication.
- **Ouvertes** : vous vous auto-évaluez en comparant à la réponse attendue.
- **Flashcards** : retourner la carte, puis marquer « su » ou « à revoir ». Ce suivi reste dans la session ; il n'est pas enregistré sur le serveur.
- **Résumé** : lecture avec points clés et sources.

Le score, le nombre de questions non répondues et la durée sont enregistrés pour chaque tentative.

## 6. Suivre sa progression

- **Tableau de bord** (`/dashboard`) : vue d'ensemble.
- **Progression** (`/progress`) : résultats par cours, par jour et par type (graphiques SVG avec tableau accessible).
- **Historique** (`/history`) : générations et quiz passés. Les tentatives se revoient dans `/attempts/[id]`.

## 7. Exporter

Depuis une génération, exportez en **CSV**, **Anki** (TSV à importer) ou **JSON**. Le CSV protège contre l'injection de formules (les cellules commençant par `=`, `+`, `-` ou `@` sont neutralisées).

## Limites à connaître

- Qualité du contenu : elle dépend du moteur choisi et du texte du cours. Vérifiez toujours les réponses.
- Le moteur API n'a jamais été testé avec un vrai fournisseur (voir [LIMITES.md](LIMITES.md)).
- Le modèle perso n'est pas entraîné : il reste indisponible.
