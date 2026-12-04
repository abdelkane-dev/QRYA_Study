"""Moteur « custom » : point d'accueil du modèle perso (déposé dans ml/checkpoints/).

Contrat de branchement (détaillé dans ml/PLUGIN_GUIDE.md) :
  ml/checkpoints/<dossier>/manifest.json   description du modèle (validée ici, sans torch)
  ml/checkpoints/<dossier>/<poids>, <tokenizer>
  ml/<module>.py exposant load(model_dir, manifest) -> objet avec
      generate_item(task: str, context: str, seed: int) -> dict | None

- Tant qu'aucun modèle n'est déposé : is_available() -> (False, raison en français).
- `torch` et le code du modèle sont importés PARESSEUSEMENT (le backend démarre sans torch).
- Jamais de contenu codé en dur ni simulé : chaque item vient du modèle déposé, puis est
  validé avec le contrat ; si aucun n'est valide -> EngineError(code="invalid_output").

Variables d'environnement facultatives :
  QRYA_ML_DIR               dossier ml/ (défaut : <dépôt>/ml)
  QRYA_CUSTOM_MODEL_DIR     dossier du modèle à utiliser (défaut : manifest le plus récent dans
                            <ML_DIR>/checkpoints). RECOMMANDÉ en production : choix explicite.
  QRYA_CUSTOM_PLUGIN_SHA256 liste blanche d'intégrité (sha256 séparés par des virgules) de TOUS les
                            fichiers du plugin : manifest.json, poids, tokenizer et chaque .py du module
                            d'entrée (paquet entier). Calcul :
                              python -m app.ai.custom_engine.adapter hashes [dossier_du_modele]
                            - définie : tout fichier dont l'empreinte est absente -> moteur indisponible ;
                            - absente en développement : autorisé, avec un avertissement dans les logs ;
                            - absente avec APP_ENV=production : moteur indisponible (obligatoire).

Le dossier ml/ est AJOUTÉ en fin de sys.path (append) : il ne masque aucun module installé, et le
module chargé doit provenir de ml/ (sinon refus).
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator

from app.contracts.generation import (
    EngineError,
    GenerationRequest,
    GenerationResult,
    Item,
    ItemType,
    SourceRef,
    UsageInfo,
)

logger = logging.getLogger("qrya.ai.custom_engine")

_REPO = Path(__file__).resolve().parents[4]
HASH_ENV = "QRYA_CUSTOM_PLUGIN_SHA256"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_hash_cache: dict[tuple[str, int, int], str] = {}
_hash_lock = threading.Lock()
_warned: set[str] = set()
_DEFAULT_ML_DIR = _REPO / "ml"
_ITEM_ADAPTER = TypeAdapter(Item)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀÂÉÈÊÎÔÛÇ0-9])")
_PRIMARY = {"mcq": "question", "true_false": "statement", "open": "question", "flashcard": "front", "summary": "heading"}
GUIDE = "ml/PLUGIN_GUIDE.md"
QUALITY_WARNING = ("Contenu produit par le modèle perso (petit modèle entraîné localement) : qualité limitée, "
                   "non comparable à un modèle commercial. Vérifiez chaque élément.")


class ManifestError(ValueError):
    """manifest.json absent, illisible ou non conforme."""


class Manifest(BaseModel):
    """Schéma de ml/checkpoints/<dossier>/manifest.json."""

    model_config = ConfigDict(extra="allow")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+([.-][\w.]+)?$")
    format: str = Field(min_length=1, max_length=64)
    weights: str = Field(min_length=1)
    tokenizer: str = Field(min_length=1)
    entrypoint: str = Field(default="qrya_gpt.plugin:load", pattern=r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
    item_types: list[ItemType] = Field(min_length=1)
    language: str = "fr"
    requires: list[str] = Field(default_factory=lambda: ["torch"])
    description: str | None = None

    @field_validator("weights", "tokenizer")
    @classmethod
    def _relative(cls, v: str) -> str:
        p = Path(v)
        if p.is_absolute() or ".." in p.parts or v.startswith(("/", "\\")):
            raise ValueError("doit être un chemin relatif au dossier du modèle, sans '..'")
        return v


def _format_errors(exc: ValidationError) -> str:
    parts = []
    for e in exc.errors()[:4]:
        loc = ".".join(str(x) for x in e.get("loc", ())) or "manifest"
        parts.append(f"champ « {loc} » : {e.get('msg')}")
    return " ; ".join(parts)


def load_manifest(model_dir: Path) -> Manifest:
    """Lit et valide le manifest d'un dossier de modèle ; lève ManifestError avec un message clair."""
    path = model_dir / "manifest.json"
    if not path.is_file():
        raise ManifestError(f"manifest.json absent dans {model_dir.name}/")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ManifestError(f"manifest.json illisible dans {model_dir.name}/ (JSON invalide : {exc.__class__.__name__})") from exc
    if not isinstance(data, dict):
        raise ManifestError("manifest.json doit contenir un objet JSON")
    try:
        m = Manifest.model_validate(data)
    except ValidationError as exc:
        raise ManifestError(f"manifest.json invalide dans {model_dir.name}/ : {_format_errors(exc)}") from exc
    root = model_dir.resolve()
    for label, rel in (("weights", m.weights), ("tokenizer", m.tokenizer)):
        f = (model_dir / rel).resolve()
        if root not in f.parents:
            raise ManifestError(f"champ « {label} » : chemin hors du dossier du modèle")
        if not f.is_file():
            raise ManifestError(f"champ « {label} » : fichier « {rel} » introuvable dans {model_dir.name}/")
    return m


def _sha256(path: Path) -> str:
    """Empreinte d'un fichier, mise en cache par (chemin, taille, date de modification)."""
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    with _hash_lock:
        cached = _hash_cache.get(key)
    if cached:
        return cached
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    digest = h.hexdigest()
    with _hash_lock:
        _hash_cache[key] = digest
    return digest


def plugin_files(ml_dir: Path, model_dir: Path, manifest: Manifest) -> list[tuple[str, Path]]:
    """Fichiers couverts par la liste blanche : (libellé relatif affichable, chemin)."""
    files = [(f"{model_dir.name}/manifest.json", model_dir / "manifest.json"),
             (f"{model_dir.name}/{manifest.weights}", model_dir / manifest.weights),
             (f"{model_dir.name}/{manifest.tokenizer}", model_dir / manifest.tokenizer)]
    top = manifest.entrypoint.split(":")[0].split(".")[0]
    pkg = ml_dir / top
    if pkg.is_dir():
        files += [(p.relative_to(ml_dir).as_posix(), p) for p in sorted(pkg.rglob("*.py"))]
    else:
        files.append((f"{top}.py", ml_dir / f"{top}.py"))
    return files


def _allowlist() -> set[str] | None:
    raw = (os.environ.get(HASH_ENV) or "").strip()
    if not raw:
        return None
    values = {v.lower() for v in re.split(r"[\s,;]+", raw) if v}
    bad = [v for v in values if not _HEX64.match(v)]
    if bad:
        raise ManifestError(f"{HASH_ENV} invalide : empreintes sha256 hexadécimales (64 caractères) attendues")
    return values


def _is_production() -> bool:
    return (os.environ.get("APP_ENV") or "").strip().lower() == "production"


def _warn_once(key: str, message: str) -> None:
    if key not in _warned:
        _warned.add(key)
        logger.warning(message)


def _sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    return [s for s in _SENT_SPLIT.split(text) if s.strip()]


class CustomEngine:
    """Implémente GenerationEngine (cf. app.contracts.generation) avec le modèle déposé."""

    name = "custom"

    def __init__(self, model_dir: str | os.PathLike | None = None,
                 ml_dir: str | os.PathLike | None = None, seed: int = 0) -> None:
        self.ml_dir = Path(ml_dir or os.environ.get("QRYA_ML_DIR") or _DEFAULT_ML_DIR)
        explicit = model_dir or os.environ.get("QRYA_CUSTOM_MODEL_DIR")
        self._explicit_dir = Path(explicit) if explicit else None
        self.seed = seed
        self._lock = threading.Lock()
        self._plugin = None
        self._plugin_key: tuple | None = None

    # ------------------------------------------------------------------ détection
    def _candidates(self) -> list[Path]:
        if self._explicit_dir is not None:
            return [self._explicit_dir]
        root = self.ml_dir / "checkpoints"
        if not root.is_dir():
            return []
        dirs = [p.parent for p in root.glob("*/manifest.json")]
        return sorted(dirs, key=lambda d: (d / "manifest.json").stat().st_mtime, reverse=True)

    def _resolve(self) -> tuple[Path, Manifest]:
        """Dossier + manifest du modèle à utiliser ; ManifestError sinon (message pour l'utilisateur)."""
        cands = self._candidates()
        if not cands:
            raise ManifestError(
                "Modèle perso non entraîné : aucun modèle déposé dans ml/checkpoints/ "
                f"(dossier avec manifest.json attendu, voir {GUIDE}).")
        model_dir = cands[0]  # le manifest le plus récent
        return model_dir, load_manifest(model_dir)

    def _check_entrypoint(self, manifest: Manifest) -> None:
        module = manifest.entrypoint.split(":")[0]
        rel = Path(*module.split("."))
        root = self.ml_dir.resolve()
        for cand in (root / rel.with_suffix(".py"), root / rel / "__init__.py"):
            if cand.resolve().is_file() and root in cand.resolve().parents:
                return
        raise ManifestError(f"champ « entrypoint » : module « {module} » introuvable dans le dossier ml/")

    def _check_integrity(self, model_dir: Path, manifest: Manifest) -> None:
        """Liste blanche sha256 (côté serveur, jamais dans le manifest). Lève ManifestError si refus."""
        if _is_production() and self._explicit_dir is None:
            _warn_once("model_dir", "Production : QRYA_CUSTOM_MODEL_DIR non défini, le modèle le plus récent "
                                    "de ml/checkpoints est utilisé (choix explicite recommandé).")
        allowed = _allowlist()
        if allowed is None:
            if _is_production():
                raise ManifestError(f"Modèle perso refusé : {HASH_ENV} (liste blanche sha256 des fichiers du "
                                    "plugin) est obligatoire en production (voir .env.example).")
            _warn_once("no_allowlist", f"{HASH_ENV} non défini : intégrité du plugin custom NON vérifiée "
                                       "(accepté en développement uniquement).")
            return
        for label, path in plugin_files(self.ml_dir.resolve(), model_dir, manifest):
            try:
                digest = _sha256(path)
            except OSError:
                raise ManifestError(f"Intégrité du modèle perso : fichier « {label} » illisible.") from None
            if digest not in allowed:
                raise ManifestError(f"Intégrité du modèle perso refusée : empreinte de « {label} » absente de "
                                    f"{HASH_ENV}.")

    @property
    def model(self) -> str:
        try:
            _, m = self._resolve()
        except ManifestError:
            return ""
        return f"{m.name}@{m.version}"

    def is_available(self) -> tuple[bool, str]:
        try:
            model_dir, manifest = self._resolve()
            self._check_entrypoint(manifest)
            self._check_integrity(model_dir, manifest)
        except ManifestError as exc:
            return False, str(exc)
        for dep in manifest.requires:
            if importlib.util.find_spec(dep) is None:
                return False, f"Dépendance « {dep} » non installée pour le modèle perso (voir ml/README.md)."
        return True, ""

    # ------------------------------------------------------------------ chargement
    def _load_plugin(self, model_dir: Path, manifest: Manifest):
        key = (str(model_dir), manifest.name, manifest.version)
        with self._lock:
            if self._plugin is not None and self._plugin_key == key:
                return self._plugin
            try:
                self._check_integrity(model_dir, manifest)  # revérifié juste avant d'exécuter du code
            except ManifestError as exc:
                raise EngineError(str(exc), code="not_configured") from exc
            root = self.ml_dir.resolve()
            if str(root) not in sys.path:
                sys.path.append(str(root))  # en fin de chemin : ne masque aucun module installé
            module_name, func_name = manifest.entrypoint.split(":")
            try:
                module = importlib.import_module(module_name)
                origin = Path(getattr(module, "__file__", "") or "").resolve()
                if root not in origin.parents:
                    raise EngineError("Le module du plugin ne provient pas du dossier ml/ (nom déjà pris par un "
                                      "autre module) : chargement refusé.", code="engine_error")
                loader = getattr(module, func_name)
                plugin = loader(model_dir, manifest.model_dump(mode="json"))
            except EngineError:
                raise
            except Exception as exc:
                # Détail (chemins disque possibles) dans les logs uniquement, jamais vers le client.
                logger.exception("Chargement du plugin custom impossible")
                raise EngineError(f"Chargement du modèle perso impossible ({exc.__class__.__name__}). "
                                  "Détails dans les journaux du serveur.", code="engine_error") from exc
            if not callable(getattr(plugin, "generate_item", None)):
                raise EngineError("Le plugin du modèle perso n'expose pas generate_item(task, context, seed).",
                                  code="engine_error")
            self._plugin, self._plugin_key = plugin, key
            return plugin

    # ------------------------------------------------------------------ génération
    @staticmethod
    def _windows(request: GenerationRequest, size: int, max_chars: int = 480) -> list[tuple[str, object]]:
        """Découpe les passages en fenêtres de quelques phrases."""
        out: list[tuple[str, object]] = []
        for chunk in request.chunks:
            sents = _sentences(chunk.text)
            i = 0
            while i < len(sents):
                win: list[str] = []
                while i < len(sents) and len(win) < size and (not win or len(" ".join(win + [sents[i]])) <= max_chars):
                    win.append(sents[i])
                    i += 1
                text = " ".join(win)[:max_chars]
                if len(text) >= 20:
                    out.append((text, chunk))
        return out

    def generate(self, request: GenerationRequest) -> GenerationResult:
        ok, reason = self.is_available()
        if not ok:
            raise EngineError(reason, code="not_configured")
        model_dir, manifest = self._resolve()
        task = request.item_type.value if isinstance(request.item_type, ItemType) else str(request.item_type)
        if task not in {t.value for t in manifest.item_types}:
            raise EngineError(f"Le modèle perso ne sait pas produire le type « {task} ».",
                              code="unsupported_item_type")
        plugin = self._load_plugin(model_dir, manifest)
        windows = self._windows(request, size=4 if task == "summary" else 3)
        if not windows:
            raise EngineError("Passages trop courts pour le modèle perso.", code="invalid_input")

        t0 = time.perf_counter()
        items, seen, invalid = [], set(), 0
        for attempt in range(max(request.count * 3, len(windows))):
            if len(items) >= request.count:
                break
            text, chunk = windows[attempt % len(windows)]
            try:
                raw = plugin.generate_item(task, text, seed=self.seed + attempt)
            except Exception:  # sortie du plugin non exploitable : comptée comme invalide
                raw = None
            if not isinstance(raw, dict):
                invalid += 1
                continue
            data = {k: v for k, v in raw.items() if k not in ("source", "difficulty")}
            data["difficulty"] = request.difficulty
            data["source"] = SourceRef(document_id=chunk.document_id, chunk_id=chunk.chunk_id, page=chunk.page,
                                       section=chunk.section, quote=text[:500])
            try:
                item = _ITEM_ADAPTER.validate_python(data)
            except ValidationError:
                invalid += 1
                continue
            if item.type != task:
                invalid += 1
                continue
            key = str(data.get(_PRIMARY[task], "")).lower().strip()
            if key in seen:
                continue
            seen.add(key)
            items.append(item)

        if not items:
            raise EngineError(
                f"Le modèle perso n'a produit aucun élément valide ({invalid} sortie(s) rejetée(s)).",
                code="invalid_output", retryable=True)
        warnings = [QUALITY_WARNING]
        if len(items) < request.count:
            warnings.append(f"{len(items)} élément(s) produit(s) sur {request.count} demandés "
                            f"({invalid} sortie(s) invalide(s) rejetée(s)).")
        if request.language.lower()[:2] != manifest.language.lower()[:2]:
            warnings.append(f"Le modèle perso est prévu pour la langue « {manifest.language} ».")
        return GenerationResult(
            title=request.title, items=items, engine="custom", model=f"{manifest.name}@{manifest.version}",
            usage=UsageInfo(latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0),
            warnings=warnings)


def _main(argv: list[str]) -> int:
    """`python -m app.ai.custom_engine.adapter hashes [dossier_du_modele]` : affiche la ligne .env."""
    if not argv or argv[0] != "hashes":
        print("Usage : python -m app.ai.custom_engine.adapter hashes [dossier_du_modele]")
        return 2
    engine = CustomEngine(model_dir=argv[1] if len(argv) > 1 else None)
    model_dir, manifest = engine._resolve()
    engine._check_entrypoint(manifest)
    files = plugin_files(engine.ml_dir.resolve(), model_dir, manifest)
    for label, path in files:
        print(f"# {_sha256(path)}  {label}")
    print(f"{HASH_ENV}=" + ",".join(sorted({_sha256(p) for _, p in files})))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
