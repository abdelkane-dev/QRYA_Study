"""Tokenizer BPE au niveau octet, écrit from scratch.

Idée (lab 1) : un texte devient une suite d'identifiants entiers (encodage) et inversement
(décodage). Au lieu d'un vocabulaire de mots (qui échoue sur un mot inconnu, cf.
SimpleTokenizerV1/V2 du lab), on part des 256 octets UTF-8 : tout texte est encodable,
sans jeton <unk>. L'algorithme BPE fusionne ensuite les paires d'octets les plus fréquentes
du corpus pour obtenir des sous-mots (comme le tokenizer GPT-2 de tiktoken).

Disposition du vocabulaire :
    [0, S)            jetons spéciaux (<pad>, <bos>, <eos>, marqueurs de format)
    [S, S+256)        les 256 octets
    [S+256, V)        jetons issus des fusions BPE (dans l'ordre d'apprentissage)

Sécurité : par défaut `encode` n'interprète PAS les jetons spéciaux écrits dans le texte
(un document importé contenant "<ans>" reste du texte ordinaire). Les marqueurs sont
insérés uniquement par le code, via `special_id`.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

SPECIAL_TOKENS: list[str] = [
    "<pad>", "<bos>", "<eos>",
    # type de tâche
    "<task:mcq>", "<task:true_false>", "<task:open>", "<task:flashcard>", "<task:summary>",
    # structure du prompt et des sorties
    "<ctx>", "<q>", "<opt>", "<ans>", "<exp>", "<stmt>", "<kp>",
    "<front>", "<back>", "<head>", "<content>", "<bp>",
]

# Pré-découpage (proche de GPT-2) : mots avec leur espace initial, nombres, ponctuation, espaces.
PRETOKEN_PATTERN = r"""['’]| ?[^\W\d_]+| ?\d+| ?[^\s\w]+|\s+(?!\S)|\s+"""

FORMAT_NAME = "qrya-bpe-bytelevel"
FORMAT_VERSION = 1


class BPETokenizer:
    def __init__(self, merges: list[tuple[int, int]] | None = None,
                 special_tokens: list[str] | None = None,
                 pattern: str = PRETOKEN_PATTERN) -> None:
        self.special_tokens = list(special_tokens or SPECIAL_TOKENS)
        self.pattern = pattern
        self._re = re.compile(pattern)
        self.n_special = len(self.special_tokens)
        self.byte_offset = self.n_special
        self.merges: list[tuple[int, int]] = [tuple(m) for m in (merges or [])]
        self._build()

    # ------------------------------------------------------------------ construction
    def _build(self) -> None:
        self.special_to_id = {t: i for i, t in enumerate(self.special_tokens)}
        self.id_to_bytes: dict[int, bytes] = {self.byte_offset + b: bytes([b]) for b in range(256)}
        self.ranks: dict[tuple[int, int], int] = {}
        for rank, (a, b) in enumerate(self.merges):
            new_id = self.byte_offset + 256 + rank
            self.id_to_bytes[new_id] = self.id_to_bytes[a] + self.id_to_bytes[b]
            self.ranks[(a, b)] = rank
        self._special_re = re.compile("(" + "|".join(re.escape(t) for t in self.special_tokens) + ")")
        self._cache: dict[str, list[int]] = {}

    @property
    def vocab_size(self) -> int:
        return self.n_special + 256 + len(self.merges)

    def special_id(self, token: str) -> int:
        return self.special_to_id[token]

    @property
    def pad_id(self) -> int:
        return self.special_to_id["<pad>"]

    @property
    def bos_id(self) -> int:
        return self.special_to_id["<bos>"]

    @property
    def eos_id(self) -> int:
        return self.special_to_id["<eos>"]

    # ------------------------------------------------------------------ apprentissage
    @classmethod
    def train(cls, texts: Iterable[str], vocab_size: int,
              special_tokens: list[str] | None = None, min_frequency: int = 2,
              verbose: bool = False) -> "BPETokenizer":
        """Apprend les fusions BPE sur des textes (comptage incrémental des paires)."""
        tok = cls(special_tokens=special_tokens)
        n_merges = vocab_size - tok.n_special - 256
        if n_merges < 0:
            raise ValueError("vocab_size trop petit (spéciaux + 256 octets minimum)")

        # Fréquence de chaque pré-jeton, représenté comme une liste d'identifiants d'octets.
        word_freq: Counter[str] = Counter()
        for text in texts:
            word_freq.update(tok._re.findall(text))
        words: list[list[int]] = [[tok.byte_offset + b for b in w.encode("utf-8")] for w in word_freq]
        freqs: list[int] = list(word_freq.values())

        pair_counts: Counter[tuple[int, int]] = Counter()
        where: dict[tuple[int, int], set[int]] = defaultdict(set)  # paire -> mots qui la contiennent
        for wi, w in enumerate(words):
            for p in zip(w, w[1:]):
                pair_counts[p] += freqs[wi]
                where[p].add(wi)

        merges: list[tuple[int, int]] = []
        for step in range(n_merges):
            if not pair_counts:
                break
            best, count = max(pair_counts.items(), key=lambda kv: (kv[1], -kv[0][0], -kv[0][1]))
            if count < min_frequency:
                break
            new_id = tok.byte_offset + 256 + len(merges)
            merges.append(best)
            for wi in list(where.get(best, ())):
                w = words[wi]
                f = freqs[wi]
                for p in zip(w, w[1:]):  # retire les anciennes paires du mot
                    pair_counts[p] -= f
                    if pair_counts[p] <= 0:
                        del pair_counts[p]
                    where[p].discard(wi)
                merged: list[int] = []
                i = 0
                while i < len(w):
                    if i < len(w) - 1 and (w[i], w[i + 1]) == best:
                        merged.append(new_id)
                        i += 2
                    else:
                        merged.append(w[i])
                        i += 1
                words[wi] = merged
                for p in zip(merged, merged[1:]):  # ajoute les nouvelles paires
                    pair_counts[p] += f
                    where[p].add(wi)
            where.pop(best, None)
            if verbose and step % 200 == 0:
                print(f"fusion {step}/{n_merges} : {best} (fréquence {count})")
        return cls(merges=merges, special_tokens=tok.special_tokens, pattern=tok.pattern)

    # ------------------------------------------------------------------ encodage
    def _encode_piece(self, piece: str) -> list[int]:
        cached = self._cache.get(piece)
        if cached is not None:
            return cached
        ids = [self.byte_offset + b for b in piece.encode("utf-8")]
        while len(ids) > 1:
            # fusion de rang minimal (la plus ancienne apprise) parmi les paires présentes
            best_rank, best_i = None, -1
            for i in range(len(ids) - 1):
                r = self.ranks.get((ids[i], ids[i + 1]))
                if r is not None and (best_rank is None or r < best_rank):
                    best_rank, best_i = r, i
            if best_rank is None:
                break
            new_id = self.byte_offset + 256 + best_rank
            pair = (ids[best_i], ids[best_i + 1])
            out: list[int] = []
            i = 0
            while i < len(ids):
                if i < len(ids) - 1 and (ids[i], ids[i + 1]) == pair:
                    out.append(new_id)
                    i += 2
                else:
                    out.append(ids[i])
                    i += 1
            ids = out
        if len(self._cache) < 100_000:
            self._cache[piece] = ids
        return ids

    def encode(self, text: str, allow_special: bool = False) -> list[int]:
        """Texte -> identifiants. Les jetons spéciaux écrits dans `text` ne sont reconnus
        que si allow_special=True (jamais pour un document importé)."""
        ids: list[int] = []
        parts = self._special_re.split(text) if allow_special else [text]
        for part in parts:
            if not part:
                continue
            if allow_special and part in self.special_to_id:
                ids.append(self.special_to_id[part])
                continue
            for piece in self._re.findall(part):
                ids.extend(self._encode_piece(piece))
        return ids

    def decode(self, ids: Iterable[int], skip_special: bool = False) -> str:
        chunks: list[bytes] = []
        for i in ids:
            i = int(i)
            if i < self.n_special:
                if not skip_special:
                    chunks.append(self.special_tokens[i].encode("utf-8"))
            elif i in self.id_to_bytes:
                chunks.append(self.id_to_bytes[i])
            else:
                raise ValueError(f"identifiant hors vocabulaire : {i}")
        return b"".join(chunks).decode("utf-8", errors="replace")

    def token_str(self, i: int) -> str:
        if i < self.n_special:
            return self.special_tokens[i]
        return self.id_to_bytes[i].decode("utf-8", errors="replace")

    # ------------------------------------------------------------------ persistance
    def to_dict(self) -> dict:
        return {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "pattern": self.pattern,
            "special_tokens": self.special_tokens,
            "merges": [list(m) for m in self.merges],
            "vocab_size": self.vocab_size,
        }

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False), encoding="utf-8")

    @classmethod
    def from_dict(cls, d: dict) -> "BPETokenizer":
        if d.get("format") != FORMAT_NAME:
            raise ValueError("fichier tokenizer non reconnu")
        return cls(merges=[tuple(m) for m in d["merges"]], special_tokens=d["special_tokens"],
                   pattern=d["pattern"])

    @classmethod
    def load(cls, path: str | Path) -> "BPETokenizer":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
