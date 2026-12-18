"""Plugin du moteur custom : relie QRYA au guichet du modèle QLoRA (Qwen2.5-1.5B spécialisé quiz).

Contrat de branchement (ml/PLUGIN_GUIDE.md) :
    load(model_dir, manifest) -> objet avec generate_item(task, context, seed) -> dict | None

Pourquoi un guichet distant ?
    Le modèle (1,5 milliard de paramètres, environ 3 Go) a besoin d'un GPU pour répondre en quelques
    secondes. Il tourne donc sur Google Colab (GPU gratuit), derrière une petite API (« le guichet »),
    rendue accessible par un tunnel Cloudflare. Ce plugin envoie le passage du cours au guichet et
    convertit sa réponse au format du contrat (backend/app/contracts/generation.py).

Réglages (dans le .env du backend) :
    QUIZ_API_URL   adresse du guichet, ex. https://mots-au-hasard.trycloudflare.com
                   (elle change à chaque fois que le guichet est rallumé)
    QUIZ_API_KEY   mot de passe du guichet (en-tête X-API-Key), si activé
    QUIZ_API_DELAI délai maximum d'attente d'une réponse, en secondes (défaut : 120)

Types produits : "mcq" (4 options, une seule bonne réponse) et "flashcard".
Le passage du cours est une DONNÉE : il est transmis tel quel au modèle, jamais interprété ici.
Aucun contenu n'est inventé : si le guichet ne répond pas ou répond mal, generate_item renvoie None.
"""
from __future__ import annotations

import logging
import os
import threading
import time

import httpx

logger = logging.getLogger("qrya.ai.custom_engine.quiz_qlora")

# Nom des types : QRYA -> guichet
_TACHES = {"mcq": "qcm", "flashcard": "cartes"}
TEXTE_MIN = 80                 # le guichet refuse les passages plus courts
QUESTIONS_PAR_APPEL = 2        # on en demande 2 par passage, la seconde est gardée en réserve


def _vers_contrat(task: str, brut: dict) -> dict | None:
    """Convertit un élément du guichet au format du contrat QRYA (sans source ni difficulty)."""
    try:
        if task == "mcq":
            options = [str(c).strip() for c in brut["choix"]]
            bonne = options[int(brut["reponse"])]
            explication = str(brut.get("explication") or "").strip() or f"La bonne réponse est « {bonne} »."
            return {"type": "mcq", "question": str(brut["question"]).strip(), "options": options,
                    "correct_answer": bonne, "explanation": explication}
        if task == "flashcard":
            return {"type": "flashcard", "front": str(brut["recto"]).strip(), "back": str(brut["verso"]).strip(),
                    "explanation": "Carte écrite par le modèle à partir du passage du cours."}
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return None


class GuichetQuiz:
    """Générateur qui interroge le guichet ; garde en réserve les éléments en trop."""

    def __init__(self, url: str, cle: str | None, delai: float, client: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.entetes = {"X-API-Key": cle} if cle else {}
        self.delai = delai
        self._own_client = client is None
        self.client = client or httpx.Client(timeout=30.0, follow_redirects=False)
        self._reserve: dict[tuple[str, str], list[dict]] = {}
        self._verrou = threading.Lock()

    def _demander(self, tache: str, texte: str) -> list[dict]:
        """Dépose le passage au guichet, attend le résultat (ticket), renvoie la liste brute."""
        r = None
        for essai in range(2):
            try:
                r = self.client.post(f"{self.url}/quiz/texte", headers=self.entetes,
                                     json={"texte": texte, "types": [tache], "questions_par_extrait": QUESTIONS_PAR_APPEL,
                                           "extraits_max": 1, "titre": "QRYA"})
                break
            except httpx.TransportError:
                if not self._own_client or essai == 1:
                    raise
                self.client.close()
                self.client = httpx.Client(timeout=30.0, follow_redirects=False)
        assert r is not None
        r.raise_for_status()
        ticket = r.json()["id"]
        fin = time.monotonic() + self.delai
        while time.monotonic() < fin:
            etat = self.client.get(f"{self.url}/quiz/{ticket}", headers=self.entetes)
            etat.raise_for_status()
            etat = etat.json()
            if etat["statut"] == "termine":
                return list(etat["resultat"]["qcm" if tache == "qcm" else "cartes"])
            if etat["statut"] == "erreur":
                logger.warning("Le guichet signale une erreur de génération.")
                return []
            time.sleep(1.0)
        logger.warning("Le guichet n'a pas répondu dans le délai (%s s).", self.delai)
        return []

    def generate_item(self, task: str, context: str, seed: int = 0) -> dict | None:
        tache = _TACHES.get(task)
        texte = " ".join(context.split())
        if tache is None or len(texte) < TEXTE_MIN:
            return None
        cle = (task, texte)
        with self._verrou:
            if cle not in self._reserve:          # première fois pour ce passage : on interroge le guichet
                try:
                    bruts = self._demander(tache, texte)
                except (httpx.HTTPError, KeyError, ValueError) as exc:
                    logger.warning("Guichet injoignable ou réponse illisible (%s) : est-il toujours allumé, "
                                   "à la même adresse ?", exc.__class__.__name__)
                    return None                   # pas mis en réserve : on pourra réessayer
                self._reserve[cle] = [e for e in (_vers_contrat(task, b) for b in bruts) if e]
            reserve = self._reserve[cle]
            # Le modèle répond toujours pareil au même passage : une fois la réserve vide, on ne
            # redemande pas (ce serait des doublons), on renvoie None.
            return reserve.pop(0) if reserve else None


def load(model_dir, manifest: dict, client: httpx.Client | None = None) -> GuichetQuiz:
    """Appelée une fois par le backend. Vérifie que le guichet est réglé et allumé."""
    url = (os.environ.get("QUIZ_API_URL") or "").strip()
    if not url.startswith(("https://", "http://")):
        raise RuntimeError("QUIZ_API_URL absent ou invalide dans le .env : adresse du guichet attendue.")
    delai = float(os.environ.get("QUIZ_API_DELAI") or 120)
    guichet = GuichetQuiz(url, os.environ.get("QUIZ_API_KEY") or None, delai, client)
    try:
        sante = guichet.client.get(f"{guichet.url}/sante", headers=guichet.entetes)
        sante.raise_for_status()
        # Ticket inventé : 404 si le mot de passe est bon, 401 s'il est faux.
        essai_cle = guichet.client.get(f"{guichet.url}/quiz/verification-du-mot-de-passe", headers=guichet.entetes)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Guichet injoignable à QUIZ_API_URL ({exc.__class__.__name__}) : est-il allumé "
                           "(notebook 7) et l'adresse est-elle celle du jour ?") from exc
    if essai_cle.status_code == 401:
        raise RuntimeError("Le guichet refuse le mot de passe : vérifier QUIZ_API_KEY dans le .env.")
    if sante.json().get("modele") != "pret":
        raise RuntimeError("Le guichet répond mais le modèle n'est pas encore chargé : réessayer dans une minute.")
    return guichet
