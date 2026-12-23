"""Deterministic catalogue filtering and replaceable rule baseline."""
from collections.abc import Mapping
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StrictInt

ALIASES = {
    "银白色": "银色", "白银色": "银色", "银白": "银色",
    "黑": "黑色", "白": "白色", "简约风": "简约", "自然风": "自然",
    "哑光": "哑光", "亚光": "哑光", "雾面": "哑光",
    "耳针": "耳钉", "耳饰": "earring", "项链": "necklace", "戒指": "ring",
}
WEIGHTS = {"styles": 3, "scenes": 2, "colors": 1, "materials": 1, "shapes": 1, "finishes": 1}


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    scene: str | None = None
    budget_max_fen: StrictInt | None = Field(default=None, ge=0)
    categories: list[str] = Field(default_factory=list)
    excluded_categories: list[str] = Field(default_factory=list)
    excluded_wearing_types: list[str] = Field(default_factory=list)
    excluded_materials: list[str] = Field(default_factory=list)
    required_wearing_types: list[str] = Field(default_factory=list)
    max_width_cm: float | None = Field(default=None, gt=0)
    max_dimensions_cm: dict[str, float] = Field(default_factory=dict)
    required_colors: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    colors: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    shapes: list[str] = Field(default_factory=list)
    finishes: list[str] = Field(default_factory=list)


def tokens(values):
    cleaned = (unicodedata.normalize("NFKC", v).strip().casefold() for v in values)
    return {ALIASES.get(v, v) for v in cleaned if v}


def as_profile(profile):
    return Profile.model_validate(profile) if isinstance(profile, Mapping) else profile


def eligible_products(profile, catalog):
    """Return eligible records from a Catalog or an iterable of catalogue dictionaries."""
    p = as_profile(profile)
    if p.scene not in (None, "room", "outfit"):
        raise ValueError("scene must be room or outfit")
    limits = dict(p.max_dimensions_cm)
    from math import isfinite
    if any(not key.strip() or not isfinite(value) or value <= 0 for key, value in limits.items()):
        raise ValueError("dimension limits must be positive and finite")
    if p.max_width_cm is not None:
        limits["width"] = min(limits.get("width", p.max_width_cm), p.max_width_cm)
    items = catalog.products() if hasattr(catalog, "products") else catalog
    categories, excluded = tokens(p.categories), tokens(p.excluded_categories)
    prohibited, required = tokens(p.excluded_wearing_types), tokens(p.required_wearing_types)
    materials = tokens(p.excluded_materials)
    required_colors = tokens(p.required_colors)
    result = []
    for item in items:
        price = item["price_fen"]
        if item["availability"] != "available" or type(price) is not int or price <= 0:
            continue
        if p.budget_max_fen is not None and price > p.budget_max_fen:
            continue
        if p.scene and p.scene not in item["scenes"]:
            continue
        kind = tokens([item["category"]])
        if (categories and not categories & kind) or excluded & kind:
            continue
        wearing = tokens([item["wearing_type"]]) if item.get("wearing_type") else set()
        if (required and not required & wearing) or prohibited & wearing:
            continue
        if prohibited and not wearing and kind & {"earring", "ear_cuff"}:
            continue
        known_materials = tokens(item.get("materials", []))
        if materials and (not known_materials or materials & known_materials):
            continue
        if required_colors and not required_colors & tokens(item.get("colors", [])):
            continue
        dimensions = item["dimensions_cm"]
        if any(dimensions.get(key) is None or dimensions[key] > limit for key, limit in limits.items()):
            continue
        result.append(item)
    return result


def rank_products(profile, eligible_products):
    """Return product_id, normalized score and actual matching labels."""
    p = as_profile(profile)
    requested = {key: tokens([p.scene] if p.scene else []) if key == "scenes" else tokens(getattr(p, key))
                 for key in WEIGHTS}
    active_weight = sum(WEIGHTS[key] for key, wanted in requested.items() if wanted)
    ranked = []
    for item in eligible_products:
        matches = {key: sorted(v for v in item.get(key, []) if tokens([v]) & wanted)
                   for key, wanted in requested.items() if wanted}
        matches = {key: labels for key, labels in matches.items() if labels}
        score = sum(WEIGHTS[key] for key in matches) / active_weight if active_weight else 0.0
        ranked.append({"product_id": item["product_id"], "score": score, "matched_features": matches})
    return sorted(ranked, key=lambda row: (-row["score"], row["product_id"]))

