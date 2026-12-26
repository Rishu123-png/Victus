"""Deterministic local embeddings (stdlib only, no model download).

Feature-hashed TF vectors over word n-grams + char n-grams, L2-normalized.
This is a lexical-semantic sketch, NOT a neural embedding: it captures
word overlap and morphology (Hinglish-friendly) offline. The `vectors`
table tolerates a future real model embedding behind this same `embed()`
interface — just backfill again.

Deterministic across runs and platforms (md5-based buckets, never the
process-salted `hash()`), which keeps stored vectors comparable forever.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re

DIM = 384

_TOKEN = re.compile(r"[a-z0-9]+")


def _features(text: str) -> list[str]:
    tokens = [t for t in _TOKEN.findall(text.lower()) if len(t) >= 2]
    feats: list[str] = list(tokens)
    feats += [f"{a} {b}" for a, b in itertools.pairwise(tokens)]
    for tok in tokens:
        for n in (3, 4):
            feats += [tok[i : i + n] for i in range(len(tok) - n + 1)]
    return feats


def _bucket(feature: str) -> tuple[int, float]:
    digest = hashlib.md5(feature.encode("utf-8")).digest()
    idx = int.from_bytes(digest[:4], "little") % DIM
    sign = 1.0 if digest[4] % 2 == 0 else -1.0
    return idx, sign


def embed(text: str) -> list[float]:
    """Return an L2-normalized DIM-vector for *text* (zeros if no features)."""
    vec = [0.0] * DIM
    counts: dict[str, int] = {}
    for feat in _features(text or ""):
        counts[feat] = counts.get(feat, 0) + 1
    for feat, count in counts.items():
        idx, sign = _bucket(feat)
        vec[idx] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]
