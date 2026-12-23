"""Shared pytest fixtures: a temporary catalogue, SQLite store and fake model."""
from __future__ import annotations

import json
from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tagsoul_advisor.app import create_app
from tagsoul_advisor.config import Settings
from tagsoul_advisor.model import ModelError
from tagsoul_advisor.models import Extraction, ImageClues
from tagsoul_catalog.catalog import import_catalog

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


class FakeModel:
    """Deterministic stand-in for Ollama. Queue extraction results or exceptions."""

    name = "fake-qwen"

    def __init__(self) -> None:
        self.calls = 0
        self.extractions: deque[Extraction | Exception] = deque()
        self.explain_error: Exception | None = None
        self.answer_error: Exception | None = None
        self.last_extract: tuple[str, str, dict[str, Any], str | None] | None = None
        self.last_explain: dict[str, Any] | None = None
        self.last_answer: tuple[str, dict[str, Any], str] | None = None
        self.image_clues: ImageClues | None = None
        self.image_clues_queue: deque[ImageClues | Exception] = deque()
        self.last_image: str | None = None

    def extract(self, text: str, mode: str, profile: dict[str, Any], image_b64: str | None = None) -> Extraction:
        self.calls += 1
        self.last_extract = (text, mode, profile, image_b64)
        if self.extractions:
            item = self.extractions.popleft()
            if isinstance(item, Exception):
                raise item
            return item
        return Extraction()

    def describe_image(self, image_b64: str) -> ImageClues:
        self.calls += 1
        self.last_image = image_b64
        if self.image_clues_queue:
            item = self.image_clues_queue.popleft()
            if isinstance(item, Exception):
                raise item
            return item
        return self.image_clues or ImageClues(summary="一只银色耳钉", colors=["银色"], materials=["银"], shapes=["花形"])

    def explain(self, context: dict[str, Any], free: bool = False) -> str:
        self.calls += 1
        self.last_explain = context
        if self.explain_error is not None:
            raise self.explain_error
        items = context.get("items") or []
        if not items:
            return ""
        return "".join(f"《{item['title']}》的材质和颜色与你的偏好相符。" for item in items)

    def answer(self, message: str, facts: dict[str, Any], group: str) -> str:
        self.calls += 1
        self.last_answer = (message, facts, group)
        if self.answer_error is not None:
            raise self.answer_error
        return "自由回答：" + message


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        project_root=ROOT,
        data_dir=DATA,
        image_dir=DATA / "images",
        catalog_db=tmp_path / "catalog.sqlite",
        session_db=tmp_path / "sessions.sqlite",
        log_dir=tmp_path / "logs",
        ollama_url="http://127.0.0.1:11434",
        model="fake-qwen",
        extract_timeout_s=1.0,
        explain_timeout_s=1.0,
        default_group="constrained_ai",
        staff_token="staff-test",
        test_token="test-test",
        image_support=False,
        cors_origins=("*",),
        host="127.0.0.1",
        port=8000,
        handoff_enabled=True,
    )


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def app(settings: Settings, model: FakeModel):
    import_catalog(settings.data_dir, settings.catalog_db)
    return create_app(settings, model=model, auto_import=False)


@pytest.fixture
def client(app) -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client_factory(settings: Settings, model: FakeModel):
    def build(
        *,
        image_support: bool = False,
        handoff_enabled: bool = True,
        model_override: FakeModel | None = None,
    ):
        current = replace(
            settings,
            image_support=image_support,
            handoff_enabled=handoff_enabled,
        )
        if not current.catalog_db.exists():
            import_catalog(current.data_dir, current.catalog_db)
        return TestClient(create_app(current, model=model_override or model, auto_import=False))

    return build


def post_turn(
    client: TestClient,
    body: dict[str, Any],
    *,
    group: str | None = None,
    test_token: str = "test-test",
    files: dict[str, Any] | None = None,
):
    headers = {}
    if group is not None:
        headers["X-TagSoul-Group"] = group
        headers["X-TagSoul-Test-Token"] = test_token
    data = {"payload": json.dumps(body, ensure_ascii=False)}
    return client.post("/api/advisor/turn", data=data, headers=headers, files=files)
