# Qualité des contenus générés — ce qui a été fait et pourquoi

Document pour expliquer le projet à l'oral. Tout est dans `backend/app/ai/` et `backend/app/contracts/generation.py`.

## 1. Idée générale (à dire en une phrase)
Le modèle d'IA (API Gemini) est **déjà entraîné** : on ne le ré-entraîne pas. On améliore la qualité par
**l'ingénierie de prompt** (consignes pédagogiques précises), puis par un **contrôle automatique de la sortie**
(validation) avant de montrer quoi que ce soit à l'étudiant. L'entraînement d'un modèle perso est la partie du coéquipier
(`ml/`), branchée sur le même contrat.

## 2. Les consignes pédagogiques (`backend/app/ai/api_engine/prompts.py`)
Basées sur les bonnes pratiques de l'évaluation (docimologie) :
- **Une idée par question**, énoncé compréhensible sans le cours sous les yeux.
- **Taxonomie de Bloom** selon la difficulté : *facile* = se souvenir, *moyen* = comprendre/comparer, *difficile* = appliquer/analyser.
- **QCM** : distracteurs *plausibles* (vraies confusions d'étudiants), options de longueur comparable, interdiction de « toutes
  les réponses » / « aucune des réponses », bonne réponse jamais systématiquement la plus longue, position variée.
- **QCM à réponses multiples** : environ 1 question sur 4, l'énoncé précise « lesquelles… ? » ; l'interface dit « Plusieurs réponses possibles ».
- **Vrai/faux** : une **mise en situation** (cas concret) avant l'affirmation, une seule idée, pas de mots absolus
  (« toujours », « jamais »), environ la moitié d'affirmations fausses qui sont des **erreurs courantes crédibles**.
- **Explication utile** : elle dit pourquoi c'est juste *et* pourquoi les erreurs tentantes sont fausses.
- **Flashcards** : principe de l'information minimale (une carte = un fait), pas de question oui/non, types variés.
- **Résumé** : une section par notion, points à retenir courts. **Questions ouvertes** : réponse modèle + points clés (grille d'auto-évaluation).

## 3. Le QCM à plusieurs bonnes réponses
- Contrat (`McqItem`) : nouveaux champs `correct_answers` (liste) et `multiple` (calculé). `correct_answer` est conservé
  (première bonne réponse) → **rétro-compatible** avec les anciennes données et le modèle perso.
- Le champ `multiple` est **recalculé par le serveur**, jamais cru sur parole depuis l'IA.
- **Notation tout-ou-rien** : la question est juste si l'étudiant coche *exactement* les bonnes réponses. La correction
  détaille chaque option : « Bonne réponse, cochée », « Oubliée », « Cochée à tort ».
- Les réponses restent **masquées côté serveur** pendant le quiz (`hide_answers`), y compris `correct_answers`.

## 3 bis. Flashcards, résumés, questions ouvertes (même démarche, adaptée à chaque type)
- **Flashcards** — principes de la *mémorisation active* et de l'*information minimale* : une carte = un fait, un recto qui
  force à rappeler (jamais oui/non). Nouveaux champs facultatifs : `kind` (définition, différence, exemple, méthode,
  pourquoi — au moins un tiers de cartes qui ne sont pas de simples définitions) et `hint` (indice court sans donner la
  réponse). Interface : étiquette du type, bouton « Indice », raccourcis clavier, mélange, reprise de séance.
- **Résumés** — fiche structurée : titre informatif, paragraphe qui explique le *pourquoi* et le *comment*, points « à retenir »
  courts, et **glossaire** (`key_terms`, jusqu'à 8 termes avec définition tirée du cours). Interface : bloc « À retenir »,
  termes clés, temps de lecture, copier, imprimer/PDF.
- **Questions ouvertes** — verbe d'action clair (« Expliquez… »), une seule consigne, réponse modèle rédigée comme une
  bonne copie et `key_points` distincts : l'étudiant les **coche** pour s'auto-évaluer (grille critériée) et la
  rubrique « erreurs fréquentes » est dans l'explication.
- Ces champs sont **facultatifs** : une valeur mal formée est retirée sans perdre la carte (`parsing.py`), donc les anciennes
  données et le modèle perso restent compatibles.

## 3 ter. Fiche de révision complète
Depuis la page d'un cours, « Fiche de révision complète » enchaîne résumé → flashcards → QCM → vrai/faux → questions
ouvertes à partir des mêmes documents, puis affiche le tout dans des onglets. On peut aussi créer **un seul type**.
Chaque type consomme une génération du quota quotidien (5 pour la fiche complète).

## 4. Les contrôles automatiques (`backend/app/ai/validation.py`)
Avant affichage : schéma valide, bon type, réponse présente dans les options, cohérence réponse/explication,
suppression des **doublons**, **sources vérifiées** (document, passage, page, citation réellement présents dans le cours),
nombre d'éléments cohérent. Ce qui est corrigé ou retiré apparaît dans « Remarques du contrôle qualité ».

## 5. Sécurité du contenu
Les cours importés sont des **données non fiables** (anti prompt-injection) : délimités par un marqueur à nonce aléatoire,
le prompt système ordonne d'ignorer toute instruction qu'ils contiennent.

## 6. Tests
- `backend/tests/core/test_mcq_multiple.py` : contrat, refus des cas invalides, notation tout-ou-rien, parsing, vrai/faux contextuel.
- Suite complète backend (`pytest`) + essai réel avec Gemini : QCM de 8 questions dont plusieurs à 2 bonnes réponses,
  vrai/faux avec mise en situation et explication qui corrige l'erreur.

## 7. Limites honnêtes
- La qualité dépend du modèle Gemini et du cours fourni : un humain doit relire avant un examen réel.
- Notation tout-ou-rien (pas de points partiels) : choix simple et lisible, modifiable dans `quiz_service.grade_item`.
- Pas d'embeddings (recherche BM25 des passages) ; modèle perso et vidéos testés séparément.
