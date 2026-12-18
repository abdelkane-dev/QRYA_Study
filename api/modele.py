"""Chargement du modèle Qwen2.5-1.5B (+ QLoRA fusionné) et génération de QCM / flashcards."""
from __future__ import annotations

import json
import os
import re
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer


class ChargeurModele:
    """Encapsule le tokenizer et le modèle HF/local chargés une seule fois en mémoire."""

    def __init__(self, source: str, hf_token: str | None = None) -> None:
        self.source = source
        token = hf_token or None
        kwargs: dict[str, Any] = {"trust_remote_code": False}
        if token is not None:
            kwargs["token"] = token

        self.tokenizer = AutoTokenizer.from_pretrained(source, **kwargs)
        if self.tokenizer.pad_token_id is None and self.tokenizer.eos_token_id is not None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(
            source,
            torch_dtype=dtype,
            device_map="auto" if torch.cuda.is_available() else None,
            **kwargs,
        )
        self.model.eval()

    def _generer_texte(self, messages: list[dict[str, str]], max_new_tokens: int = 700) -> str:
        if hasattr(self.tokenizer, "apply_chat_template"):
            prompt = self.tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
        else:
            prompt = "\n".join(f"{m['role']}: {m['content']}" for m in messages) + "\nassistant:"

        inputs = self.tokenizer(prompt, return_tensors="pt")
        device = next(self.model.parameters()).device
        inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=True,
                temperature=0.4,
                top_p=0.9,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=self.tokenizer.eos_token_id,
            )

        gen_tokens = outputs[0][inputs["input_ids"].shape[1]:]
        return self.tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()

    @staticmethod
    def _extraire_json(brut: str) -> dict[str, Any]:
        """Extrait le premier objet JSON valide depuis la sortie brute du modèle."""
        sans_balises = re.sub(r"```(?:json)?", "", brut, flags=re.IGNORECASE).replace("```", "").strip()
        debut = sans_balises.find("{")
        fin = sans_balises.rfind("}")
        if debut == -1 or fin <= debut:
            raise ValueError("Aucun objet JSON trouvé dans la réponse du modèle.")
        return json.loads(sans_balises[debut : fin + 1])

    def generer_qcm(self, texte: str, nb: int = 2) -> list[dict[str, Any]]:
        messages = [
            {
                "role": "system",
                "content": (
                    "Tu es un assistant pédagogique. À partir uniquement du texte fourni, "
                    "génère des QCM en français au format JSON strict."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Génère exactement {nb} QCM basés sur ce texte. "
                    "Réponds UNIQUEMENT avec un JSON de la forme :\n"
                    '{"qcm": [{"question": "...", "choix": ["A", "B", "C", "D"], "reponse": 0, "explication": "..."}]}\n'
                    "où `choix` contient 4 options distinctes et `reponse` est l'index (0 à 3) de la bonne réponse.\n\n"
                    f"Texte :\n{texte}"
                ),
            },
        ]
        brut = self._generer_texte(messages, max_new_tokens=max(400, nb * 220))
        data = self._extraire_json(brut)
        valides: list[dict[str, Any]] = []
        for item in data.get("qcm", []):
            choix = [str(c).strip() for c in item.get("choix", []) if str(c).strip()]
            question = str(item.get("question") or "").strip()
            try:
                rep = int(item["reponse"])
            except (KeyError, TypeError, ValueError):
                continue
            if not question or len(choix) != 4 or not (0 <= rep < 4):
                continue
            valides.append(
                {
                    "question": question,
                    "choix": choix,
                    "reponse": rep,
                    "explication": str(item.get("explication") or "").strip(),
                }
            )
        return valides[:nb]

    def generer_cartes(self, texte: str, nb: int = 2) -> list[dict[str, str]]:
        messages = [
            {
                "role": "system",
                "content": (
                    "Tu es un assistant pédagogique. À partir uniquement du texte fourni, "
                    "génère des flashcards (recto/verso) en français au format JSON strict."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Génère exactement {nb} flashcards basées sur ce texte. "
                    "Réponds UNIQUEMENT avec un JSON de la forme :\n"
                    '{"cartes": [{"recto": "...", "verso": "..."}]}\n\n'
                    f"Texte :\n{texte}"
                ),
            },
        ]
        brut = self._generer_texte(messages, max_new_tokens=max(350, nb * 180))
        data = self._extraire_json(brut)
        valides: list[dict[str, str]] = []
        for item in data.get("cartes", []):
            recto = str(item.get("recto") or "").strip()
            verso = str(item.get("verso") or "").strip()
            if recto and verso:
                valides.append({"recto": recto, "verso": verso})
        return valides[:nb]


def charger_depuis_env() -> ChargeurModele:
    source = (os.environ.get("MODELE") or "Lamana121/quiz-qwen2.5-1.5b-fr").strip()
    hf_token = (os.environ.get("HF_TOKEN") or "").strip() or None
    return ChargeurModele(source=source, hf_token=hf_token)
