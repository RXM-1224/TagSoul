from dataclasses import replace

import httpx
import pytest

from tagsoul_advisor.app import create_app
from tagsoul_advisor.embeddings import EmbeddingError, catalog_texts, text_hash, write_json
from tagsoul_advisor.models import Profile
from tagsoul_advisor.ranking import RuleRanker, build_ranker
from tagsoul_catalog import Catalog, eligible_products, import_catalog


class Encoder:
    model = "bge-m3"
    identity = "v1"
    vector = [0.0, 1.0]
    timeout = False

    def digest(self):
        return self.identity

    def embed(self, texts):
        if self.timeout:
            raise EmbeddingError("embedding_timeout")
        return [self.vector]


@pytest.fixture
def ranking_data(settings, tmp_path):
    import_catalog(settings.data_dir, settings.catalog_db)
    catalog = Catalog(settings.catalog_db)
    profile = Profile(scene="outfit", budget_max_fen=20000, categories=["earring"])
    candidates = eligible_products(profile, catalog)
    rules = RuleRanker().rank(profile, candidates).rows
    hashes = {key: text_hash(value) for key, value in catalog_texts(catalog).items()}
    index = {
        "catalog_version": catalog.version(), "index_version": "fixture-bge", "encoder": "bge-m3",
        "model_digest": "v1", "dim": 2, "products": {
            key: {"vector": [1.0, 0.0] if key == rules[0]["product_id"] else [0.0, 1.0],
                  "text_hash": digest} for key, digest in hashes.items()
        },
    }
    return profile, candidates, rules, hashes, index, tmp_path / "index.json"


@pytest.mark.parametrize("failure", [
    None, "index_missing", "catalog_version_mismatch", "model_digest_mismatch",
    "index_dimension_mismatch", "embedding_timeout", "invalid_vector_dimension",
])
def test_hybrid_reorders_and_falls_back_as_one_candidate_set(ranking_data, failure):
    profile, candidates, rules, hashes, index, path = ranking_data
    encoder = Encoder()
    version = index["catalog_version"]
    if failure == "catalog_version_mismatch":
        index["catalog_version"] = "old"
    if failure == "index_dimension_mismatch":
        index["dim"] = 3
    if failure != "index_missing":
        write_json(path, index)
    ranker = build_ranker("bge", path, encoder=encoder, catalog_version=version, texts=hashes)
    # Exercise changes after the index was prepared, including a replaced tag.
    if failure == "model_digest_mismatch":
        encoder.identity = "v2"
    if failure == "embedding_timeout":
        encoder.timeout = True
    if failure == "invalid_vector_dimension":
        encoder.vector = [1.0]
    result = ranker.rank(profile, candidates)
    if failure:
        assert result.name == "rules-v1-bge-fallback"
        assert result.fallback_reason == failure
        assert result.rows == rules
    else:
        assert result.name == "fixture-bge"
        assert result.rows[0]["product_id"] != rules[0]["product_id"]
        assert {r["product_id"] for r in result.rows} == {r["product_id"] for r in rules}
        assert "bge_score" in result.rows[0]


def test_ranking_fallback_is_persisted(settings, model, tmp_path):
    from fastapi.testclient import TestClient
    from tests.conftest import post_turn

    import_catalog(settings.data_dir, settings.catalog_db)
    app = create_app(replace(settings, ranker="bge", bge_index=tmp_path / "missing"),
                     model=model, auto_import=False)
    with TestClient(app) as client:
        response = post_turn(client, {"request_id": "rank1", "message": "120元以内自然风银色耳钉"})
        assert response.json()["items"]
        log = app.state.service.store.list_turn_logs()[0]
        assert log["ranker_version"] == "rules-v1-bge-fallback"
        assert log["ranker_fallback_reason"] == "index_missing"
        assert app.state.service._locks == {}


def test_readiness_distinguishes_process_and_model(client, monkeypatch):
    import tagsoul_advisor.app as advisor_app

    response = httpx.Response(200, json={"models": [{"name": "fake-qwen:latest"}]},
                              request=httpx.Request("GET", "http://ollama/api/tags"))
    monkeypatch.setattr(advisor_app.httpx, "get", lambda *a, **kw: response)
    assert client.get("/readyz").json()["status"] == "ready"
    response = httpx.Response(200, json={"models": []},
                              request=httpx.Request("GET", "http://ollama/api/tags"))
    failed = client.get("/readyz")
    assert failed.status_code == 503
    assert failed.json()["checks"]["ollama_model"] is False
    assert client.get("/healthz").status_code == 200


def test_synthetic_model_changes_ranking_and_rejects_stale_artifact(ranking_data):
    from tagsoul_advisor.ranking import FEATURE_NAMES

    profile, candidates, _, _, index, path = ranking_data
    profile = profile.model_copy(update={"shapes": [candidates[-1]["shapes"][0]]})
    artifact = {"catalog_version": index["catalog_version"], "annotation_source": "rule_synthetic",
                "feature_names": list(FEATURE_NAMES), "weights": [0, 0, 0, 0, 1, 0]}
    write_json(path, artifact)
    ranker = build_ranker("learned_synthetic", None, catalog_version=index["catalog_version"],
                          learned_model=path)
    result = ranker.rank(profile, candidates)
    assert result.name == "logreg-synthetic-v1"
    assert result.rows[0]["matched_features"]["shapes"]
    fallback = build_ranker("learned_synthetic", None, catalog_version="different", learned_model=path)
    result = fallback.rank(profile, candidates)
    assert result.fallback_reason == "learned_catalog_version_mismatch"
    assert result.rows == RuleRanker().rank(profile, candidates).rows
