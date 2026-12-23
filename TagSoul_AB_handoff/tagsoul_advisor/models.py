"""Pydantic models shared by the HTTP layer, the LLM extraction and the tests."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Scene = Literal["room", "outfit"]
Group = Literal["human_only", "free_ai", "constrained_ai"]
Action = Literal["message", "switch_mode", "select", "remove", "explore", "reset"]

PROFILE_LIST_FIELDS = (
    "categories",
    "excluded_categories",
    "excluded_wearing_types",
    "required_wearing_types",
    "excluded_materials",
    "styles",
    "colors",
    "materials",
    "shapes",
    "finishes",
)


class TurnPayload(BaseModel):
    """The JSON document carried by the multipart ``payload`` field."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    request_id: str = Field(min_length=1, max_length=128)
    action: Action = "message"
    message: str | None = Field(default=None, max_length=4000)
    mode: Scene | None = None
    product_id: str | None = Field(default=None, min_length=1, max_length=64)
    case_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _check_action(self) -> "TurnPayload":
        if self.action == "switch_mode" and self.mode is None:
            raise ValueError("action=switch_mode requires mode")
        if self.action in ("select", "remove") and not self.product_id and not (self.message or "").strip():
            raise ValueError(f"action={self.action} requires product_id or an ordinal message")
        if self.action == "message" and not (self.message or "").strip():
            raise ValueError("action=message requires a non-empty message")
        return self


class ExtractedFields(BaseModel):
    """Only the preference fields the LLM may set. Unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")

    budget_max_yuan: float | None = Field(default=None, ge=0, le=1_000_000)
    categories: list[str] | None = None
    excluded_categories: list[str] | None = None
    excluded_wearing_types: list[str] | None = None
    required_wearing_types: list[str] | None = None
    excluded_materials: list[str] | None = None
    max_width_cm: float | None = Field(default=None, gt=0, le=1000)
    max_dimensions_cm: dict[str, float] | None = None
    styles: list[str] | None = None
    colors: list[str] | None = None
    materials: list[str] | None = None
    shapes: list[str] | None = None
    finishes: list[str] | None = None

    @field_validator("max_dimensions_cm")
    @classmethod
    def _dimensions(cls, value: dict[str, float] | None) -> dict[str, float] | None:
        if value is None:
            return None
        cleaned: dict[str, float] = {}
        for key, number in value.items():
            if key not in {"width", "height", "depth", "diameter"}:
                raise ValueError(f"unsupported dimension key: {key}")
            if not isinstance(number, (int, float)) or isinstance(number, bool):
                raise ValueError(f"dimension {key} must be numeric")
            if number <= 0 or number > 1000:
                raise ValueError(f"dimension {key} out of range")
            cleaned[key] = float(number)
        return cleaned


class ImageClues(BaseModel):
    """Visible clues read from one image before the customer confirms them."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(default="", max_length=400)
    colors: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    shapes: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    """Structured output of the extraction model."""

    model_config = ConfigDict(extra="forbid")

    scene_hint: Scene | None = Field(
        default=None,
        description=(
            "First-turn scene only when the text clearly says it: outfit for worn "
            "accessories, room for room/desk decoration. Null when uncertain."
        ),
    )
    set_fields: ExtractedFields = Field(default_factory=ExtractedFields)
    clear_fields: list[str] = Field(default_factory=list)
    wants_explore: bool = False
    need_clarification: bool = False
    clarification: str | None = Field(default=None, max_length=300)

    @field_validator("clear_fields")
    @classmethod
    def _clearable(cls, value: list[str]) -> list[str]:
        allowed = set(PROFILE_LIST_FIELDS) | {
            "budget_max_fen",
            "budget_max_yuan",
            "max_width_cm",
            "max_dimensions_cm",
        }
        unknown = [item for item in value if item not in allowed]
        if unknown:
            raise ValueError(f"fields are not clearable: {unknown}")
        return list(dict.fromkeys(value))


class Profile(BaseModel):
    """Catalog query profile. ``scene`` is filled from the session when filtering."""

    model_config = ConfigDict(extra="forbid")

    scene: Scene | None = None
    budget_max_fen: int | None = Field(default=None, ge=0)
    categories: list[str] = Field(default_factory=list)
    excluded_categories: list[str] = Field(default_factory=list)
    excluded_wearing_types: list[str] = Field(default_factory=list)
    required_wearing_types: list[str] = Field(default_factory=list)
    excluded_materials: list[str] = Field(default_factory=list)
    max_width_cm: float | None = Field(default=None, gt=0)
    max_dimensions_cm: dict[str, float] = Field(default_factory=dict)
    required_colors: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    colors: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    preferred_artist_id: str | None = None
    shapes: list[str] = Field(default_factory=list)
    finishes: list[str] = Field(default_factory=list)


class StaffReply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)
    staff_alias: str | None = Field(default=None, min_length=1, max_length=80)


def extraction_schema() -> dict[str, Any]:
    """JSON schema handed to Ollama's structured-output ``format`` field.

    ``set_fields`` must be present even when empty: small models otherwise
    omit the whole object and return a valid but useless empty extraction.
    """
    schema = Extraction.model_json_schema()
    schema["required"] = [
        "set_fields",
        "clear_fields",
        "wants_explore",
        "need_clarification",
    ]
    return schema
