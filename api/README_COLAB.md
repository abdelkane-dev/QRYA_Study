# Serveur API du modèle QLoRA (`api/`) pour Google Colab

Ce dossier remplace le téléchargement de `api/` depuis Hugging Face lorsque le dépôt `Lamana121/quiz-qwen2.5-1.5b-fr` est privé ou inaccessible.

## 1. Téléverser et décompresser dans Google Colab

Dans une cellule Colab (en remplacement de la cellule 3 qui téléchargeait depuis Hugging Face) :

```python
from google.colab import files
import zipfile, os

uploaded = files.upload()  # Sélectionne api.zip
with zipfile.ZipFile("api.zip", "r") as z:
    z.extractall("/content")

DOSSIER_API = "/content/api"
print(sorted(os.listdir(DOSSIER_API)))
```

## 2. IMPORTANT : accès aux poids du modèle

`api/main.py` est le **code du serveur API**, mais il a quand même besoin des **poids + tokenizer** du modèle (~3 Go) pour répondre.
Trois solutions possibles :
1. **Passer le dépôt en public** sur Hugging Face (`Lamana121/quiz-qwen2.5-1.5b-fr` → *Settings → Change visibility → Public*).
2. **Utiliser un token Hugging Face** en lecture : dans la cellule 4 du notebook, remplace `'HF_TOKEN': ''` par `'HF_TOKEN': 'hf_...'` (fourni par ton coéquipier).
3. **Téléverser le dossier local du modèle** (contenant `config.json`, `model.safetensors`, `tokenizer.json`, `tokenizer_config.json`, etc.) dans `/content/modele` (ou Google Drive) et mettre `DEPOT_MODELE = '/content/modele'` dans la cellule 2.
