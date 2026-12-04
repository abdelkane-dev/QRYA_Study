# Démonstration devant l'enseignant

Procédure pas à pas. Elle présente ce qui marche vraiment, et ce qu'il ne faut **pas** promettre. Voir aussi [LIMITES.md](LIMITES.md).

## Avant la démo (checklist)

- [ ] Fichier `.env` présent à la racine (copie de `.env.example`).
- [ ] Base prête : SQLite (ligne `DATABASE_URL` retirée de `.env`) ou PostgreSQL démarré.
- [ ] `alembic upgrade head` exécuté dans `backend/`.
- [ ] Deux fichiers de cours prêts : un TXT et un DOCX ou PDF **avec du texte** (pas un scan).
- [ ] Navigateur en fenêtre privée, zoom à 100 %.
- [ ] Décider d'avance : montrer le moteur API **seulement** si une vraie clé et un vrai modèle sont configurés. Sinon, le dire explicitement.

## Déroulé

### 1. Lancer (2 minutes)

Dans trois terminaux, dans l'ordre :

```powershell
# Terminal 1 (backend, dans backend/)
.venv\Scripts\activate
uvicorn app.main:app --reload

# Terminal 2 (frontend, dans frontend/)
npm run dev
```

Vérifier http://127.0.0.1:8000/api/v1/health (réponse `{"status": "ok"}`), puis ouvrir http://localhost:3000.

### 2. Compte et cours

1. **Créer un compte** (`/register`), puis se connecter.
2. Dans **Cours**, créer un cours, par exemple « Statistiques L1 ».

Ce qu'il faut dire : un cours ne voit que les données de son propriétaire. Les jetons sont dans un cookie httpOnly.

### 3. Importer un document

1. Ouvrir le cours, glisser le TXT dans la zone d'import.
2. Attendre le statut **ready** (la liste se rafraîchit toute seule).
3. Montrer qu'un fichier refusé (ex. `.exe`) est bloqué avant l'envoi.

Ce qui a été vérifié : upload réel d'un TXT jusqu'à `ready` (5 passages), refus d'un `.exe` (415).

### 4. Vérifier le sélecteur de moteur

Dans la barre du haut :

- **Moteur perso** : grisé, avec la raison « Modèle perso non entraîné ». C'est le comportement attendu. Dire qu'il n'est pas entraîné.
- **Moteur API** : sans clé, grisé avec la raison. Si une clé est configurée, il devient sélectionnable.

Montrer qu'une génération avec un moteur indisponible est refusée avec un message clair. **Rien n'est simulé.**

### 5. Générer (uniquement si le moteur API est configuré)

1. Aller dans **Générer**, choisir le document `ready`, le type QCM, 5 items, difficulté moyenne.
2. Lancer. Le résultat s'affiche avec les sources.

Si le moteur API n'est pas configuré, sauter cette étape et l'expliquer.

### 6. Réviser

1. Répondre à quelques questions dans le quiz.
2. Valider : le score, les questions non répondues et la durée s'affichent. La correction est faite par le serveur.
3. Montrer l'explication et la source de chaque réponse.

### 7. Suivi et export

1. **Progression** (`/progress`) : graphiques par cours et par jour.
2. **Historique** (`/history`) : la tentative apparaît.
3. Export d'une génération en CSV, Anki ou JSON.

## Ce qu'il ne faut pas promettre

- **« Le modèle perso génère des quiz »** : faux aujourd'hui. Il n'est pas entraîné.
- **« La génération par API fonctionne »** : non testée avec un vrai fournisseur. Ne le dire que si une génération réelle a été faite pendant la démo.
- **« Les PDF scannés sont lus »** : pas d'OCR. Ils échouent avec un message clair.
- **Images, audio, vidéo** : non disponibles.
- **« La qualité est comparable à un modèle commercial »** : non démontré.
- **« C'est déployé »** : non. La démo tourne en local.
- **Mode serveur factice (`dev-mock`)** : données de test marquées `[DEV MOCK]`. Ne jamais le présenter comme du vrai contenu. Ne l'utiliser qu'en le disant.

## Si quelque chose casse

| Problème | Action |
|---|---|
| « Le serveur QRYA ne répond pas » | Vérifier le terminal backend, relancer `uvicorn` |
| Document bloqué en `processing` | Redémarrer le backend et réimporter (traitement en mémoire, voir LIMITES) |
| Erreur de base | Passer en SQLite (retirer `DATABASE_URL`), relancer `alembic upgrade head` |
