"""Ollama embeddings and reproducible catalog text."""
from __future__ import annotations

import hashlib
import json
import math
import tempfile
from pathlib import Path
from typing import Any

import httpx

from .config import ollama_trust_env
from .models import Profile

FACETS = ("styles", "colors", "materials", "shapes", "finishes")
LABELS = {
    "title": "名称", "category": "品类", "scenes": "场景", "styles": "风格",
    "colors": "颜色", "materials": "材质", "shapes": "形态", "finishes": "表面质感",
    "description": "作品说明", "artist": "作者", "categories": "品类",
}
TERMS = {
    "room": "空间陈设", "outfit": "穿搭配饰", "earring": "耳饰",
    "necklace": "项链", "ring": "戒指", "vessel": "器皿",
    "ornament": "摆件", "print": "版画",
}


class EmbeddingError(ValueError):
    pass


def _text(fields: dict[str, Any]) -> str:
    lines = []
    for key, value in fields.items():
        values = value if isinstance(value, (list, tuple)) else [value]
        words = [TERMS.get(v, v) for v in values if isinstance(v, str) and v.strip()]
        if words:
            lines.append(f"{LABELS[key]}：{'、'.join(words)}")
    return "\n".join(lines)


def product_text(product: dict[str, Any], artist_name: str = "") -> str:
    fields = {key: product.get(key) for key in ("title", "category", "scenes", *FACETS, "description")}
    return _text(fields | {"artist": artist_name})


def query_text(profile: Profile, raw_query: str = "") -> str:
    fields = {key: getattr(profile, key) for key in ("categories", *FACETS)}
    base = _text({"scenes": profile.scene} | fields)
    cleaned = raw_query.strip()
    if cleaned:
        return f"{base}\n需求描述：{cleaned}" if base else f"需求描述：{cleaned}"
    return base


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unit_vector(raw: Any, dim: int | None = None) -> tuple[float, ...]:
    if not isinstance(raw, list) or not raw or (dim is not None and len(raw) != dim):
        raise EmbeddingError("invalid_vector_dimension")
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in raw):
        raise EmbeddingError("invalid_vector_values")
    magnitude = math.hypot(*raw)
    if not magnitude or not math.isfinite(magnitude):
        raise EmbeddingError("invalid_vector_norm")
    return tuple(value / magnitude for value in raw)


class OllamaEncoder:
    def __init__(self, url: str, model: str = "bge-m3", timeout: float = 4.0):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = httpx.request(
                method, self.url + path, timeout=self.timeout,
                trust_env=ollama_trust_env(self.url), **kwargs,
            )
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            raise EmbeddingError("embedding_timeout") from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError("embedding_unavailable") from exc
        except ValueError as exc:
            raise EmbeddingError("invalid_embedding_response") from exc

    def digest(self) -> str:
        models = self._json("GET", "/api/tags")
        name = self.model if ":" in self.model.rsplit("/", 1)[-1] else f"{self.model}:latest"
        for row in models.get("models", []) if isinstance(models, dict) else []:
            if isinstance(row, dict) and (row.get("name") or row.get("model")) in (name, self.model):
                if isinstance(row.get("digest"), str) and row["digest"]:
                    return row["digest"]
        raise EmbeddingError("encoder_not_installed")

    def embed(self, texts: list[str]) -> list[list[float]]:
        result = self._json("POST", "/api/embed", json={"model": self.model, "input": texts})
        rows = result.get("embeddings") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise EmbeddingError("invalid_embedding_count")
        return rows


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            stream.flush()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def catalog_texts(catalog: Any) -> dict[str, str]:
    artists = {artist["artist_id"]: artist["name"] for artist in catalog.artists()}
    return {row["product_id"]: product_text(row, artists[row["artist_id"]])
            for row in catalog.products()}
