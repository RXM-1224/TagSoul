"""Rank eligible catalog items and report the strategy used for each request."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from tagsoul_catalog.ranking import rank_products

from .embeddings import FACETS, EmbeddingError, OllamaEncoder, query_text, unit_vector
from .models import Profile

Rows = list[dict[str, Any]]
FEATURE_NAMES = ("rule_score", *FACETS)


@dataclass
class RankingResult:
    rows: Rows
    name: str
    fallback_reason: str | None = None


class Ranker(Protocol):
    name: str

    def rank(self, profile: Profile, products: Rows, *, raw_query: str = "") -> RankingResult: ...


class RuleRanker:
    name = "rules-v1"

    def rank(self, profile: Profile, products: Rows, *, raw_query: str = "") -> RankingResult:
        return RankingResult(rank_products(profile, products), self.name)


def normalize(values: list[float]) -> list[float]:
    low, high = min(values), max(values)
    if high - low <= 1e-12:
        return [0.0] * len(values)
    return [(score - low) / (high - low) for score in values]


def finish(rows: Rows, scores: list[float]) -> Rows:
    for row, score in zip(rows, scores, strict=True):
        row["score"] = score
    return sorted(rows, key=lambda row: (-row["score"], row["product_id"]))


class HybridRanker:
    fallback_name = "rules-v1-bge-fallback"

    def __init__(
        self, index_path: Path | None, encoder: OllamaEncoder | None,
        catalog_version: str | None, texts: dict[str, str] | None,
    ):
        self.name = self.fallback_name
        self.encoder = encoder
        self.reason = None
        try:
            if index_path is None or not index_path.is_file():
                raise EmbeddingError("index_missing")
            index = json.loads(index_path.read_text(encoding="utf-8"))
            if index["catalog_version"] != catalog_version:
                raise EmbeddingError("catalog_version_mismatch")
            if encoder is None or index["encoder"] != encoder.model:
                raise EmbeddingError("encoder_mismatch")
            self.dim = index["dim"]
            if type(self.dim) is not int or self.dim <= 0:
                raise EmbeddingError("index_dimension_mismatch")
            self.digest = index["model_digest"]
            if not isinstance(self.digest, str) or not self.digest:
                raise EmbeddingError("invalid_index_digest")
            if texts is None or index["products"].keys() != texts.keys():
                raise EmbeddingError("index_coverage_mismatch")
            self.vectors = {}
            for product_id, expected_hash in texts.items():
                record = index["products"][product_id]
                if record["text_hash"] != expected_hash:
                    raise EmbeddingError("index_text_mismatch")
                if not isinstance(record["vector"], list) or len(record["vector"]) != self.dim:
                    raise EmbeddingError("index_dimension_mismatch")
                self.vectors[product_id] = unit_vector(record["vector"], self.dim)
            self.version = index["index_version"]
            if not isinstance(self.version, str) or not self.version:
                raise EmbeddingError("invalid_index_version")
        except EmbeddingError as exc:
            self.reason = str(exc)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            self.reason = "invalid_index"
        if self.reason is None:
            try:
                if encoder.digest() == self.digest:
                    self.name = self.version
            except EmbeddingError:
                pass

    def rank(self, profile: Profile, products: Rows, *, raw_query: str = "") -> RankingResult:
        rows = rank_products(profile, products)
        if self.reason:
            return RankingResult(rows, self.fallback_name, self.reason)
        if not rows:
            return RankingResult(rows, RuleRanker.name)
        try:
            assert self.encoder is not None
            if self.encoder.digest() != self.digest:
                raise EmbeddingError("model_digest_mismatch")
            query = unit_vector(self.encoder.embed([query_text(profile, raw_query)])[0], self.dim)
            similarities = [math.fsum(a * b for a, b in zip(query, self.vectors[row["product_id"]], strict=True))
                            for row in rows]
        except (EmbeddingError, KeyError) as exc:
            reason = str(exc) if isinstance(exc, EmbeddingError) else "index_coverage_mismatch"
            return RankingResult(rows, self.fallback_name, reason)

        rules = normalize([row["score"] for row in rows])
        semantic = normalize(similarities)
        for row, similarity in zip(rows, similarities, strict=True):
            row["rule_score"] = row["score"]
            row["bge_score"] = similarity
        return RankingResult(finish(rows, [0.7 * bge + 0.3 * rule for bge, rule in zip(semantic, rules, strict=True)]),
                             self.version)


def features(row: dict[str, Any]) -> list[float]:
    matched = row["matched_features"]
    return [row["score"], *(float(bool(matched.get(field))) for field in FACETS)]


class LearnedRanker:
    fallback_name = "rules-v1-learned-fallback"

    def __init__(self, path: Path | None, catalog_version: str | None):
        self.name = self.fallback_name
        self.reason = "learned_model_missing"
        if path is None or not path.is_file():
            return
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if doc["catalog_version"] != catalog_version:
                self.reason = "learned_catalog_version_mismatch"
                return
            if (doc["feature_names"] != list(FEATURE_NAMES) or
                    doc["annotation_source"] != "rule_synthetic" or
                    len(doc["weights"]) != len(FEATURE_NAMES) or
                    not all(type(w) in (int, float) and math.isfinite(w) for w in doc["weights"])):
                raise ValueError("invalid learned model")
            self.weights = doc["weights"]
            self.name = "logreg-synthetic-v1"
            self.reason = None
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            self.reason = "learned_model_invalid"

    def rank(self, profile: Profile, products: Rows, *, raw_query: str = "") -> RankingResult:
        rows = rank_products(profile, products)
        if self.reason:
            return RankingResult(rows, self.name, self.reason)
        return RankingResult(finish(rows, [math.fsum(a * b for a, b in zip(self.weights, features(row), strict=True))
                                           for row in rows]), self.name)


def build_ranker(
    ranker: str, index_path: Path | None, *, encoder: OllamaEncoder | None = None,
    catalog_version: str | None = None, texts: dict[str, str] | None = None,
    learned_model: Path | None = None,
) -> Ranker:
    if ranker == "bge":
        return HybridRanker(index_path, encoder, catalog_version, texts)
    if ranker == "learned_synthetic":
        return LearnedRanker(learned_model, catalog_version)
    return RuleRanker()
