import json
import sqlite3

import pytest

from tests.conftest import post_turn
from tests.test_advisor import ids, pref


@pytest.mark.parametrize(("choice", "changed_field", "products"), [
    ("预算调到 159 元（可多看 1 件）", "budget_max_fen", ["a11-r9"]),
    ("颜色不限（可多看 1 件）", "required_colors", ["a11-r12"]),
])
def test_empty_recommendation_offers_independent_changes(client, model, choice, changed_field, products):
    first = post_turn(client, {
        "request_id": "relax-preview", "mode": "outfit",
        "message": "想找带粉色的耳饰，预算130元，宽度最多3厘米，不要耳针。",
    }).json()
    assert first["code"] == "no_match" and not first["items"]
    assert first["profile"]["budget_max_fen"] == 13000
    assert first["profile"]["required_colors"] == ["粉色"]
    assert first["profile"]["max_width_cm"] == 3
    assert first["profile"]["excluded_wearing_types"] == ["耳钉"]
    assert first["options"] == ["预算调到 159 元（可多看 1 件）", "颜色不限（可多看 1 件）"]

    session_id = first["session_id"]
    restored = client.get(f"/api/advisor/session/{session_id}").json()
    assert restored["status"] == "clarify" and restored["code"] == "no_match"
    assert restored["options"] == first["options"] and restored["profile"] == first["profile"]

    before_confirm = model.calls
    request = {"request_id": "relax-confirm", "session_id": session_id, "message": choice}
    response = post_turn(client, request)
    assert ids(response) == products
    assert model.calls == before_confirm + (changed_field == "budget_max_fen")
    second = response.json()
    assert second["code"] == "recommended" and not second["options"]
    assert [key for key in first["profile"] if first["profile"][key] != second["profile"][key]] == [changed_field]
    assert post_turn(client, request).headers["X-TagSoul-Replayed"] == "true"
    assert post_turn(client, dict(request, request_id="relax-repeat")).status_code == 409


def test_budget_relaxation_preserves_remaining_budget_accounting(client):
    initial = post_turn(client, {
        "request_id": "relax-selected-first",
        "message": "找带粉色的项链，预算70元。",
    }).json()
    session_id = initial["session_id"]
    selected = post_turn(client, {
        "session_id": session_id, "request_id": "relax-selected-add",
        "action": "select", "product_id": "a04-r10",
    }).json()
    assert selected["plan"]["remaining_budget_fen"] == 3000
    preview = post_turn(client, {
        "session_id": session_id, "request_id": "relax-selected-preview",
        "message": "再看看带紫色的项链。",
    }).json()
    assert preview["options"] == ["预算调到 80 元（可多看 1 件）"]
    result = post_turn(client, {
        "session_id": session_id, "request_id": "relax-selected-confirm",
        "message": preview["options"][0],
    }).json()
    assert [item["product_id"] for item in result["items"]] == ["a04-r9"]
    assert result["plan"] == {"selected_ids": ["a04-r10"], "remaining_budget_fen": 4000}


def test_no_relaxation_can_bypass_size_or_stock(client, model):
    model.extractions.append(pref(categories=["vessel"]))
    size = post_turn(client, {
        "request_id": "relax-size", "mode": "room",
        "message": "找水瓶，宽度最多6厘米，预算120元。",
    }).json()
    assert size["code"] == "no_match" and size["options"] == []
    assert size["profile"]["max_width_cm"] == 6

    stock = post_turn(client, {
        "request_id": "relax-stock", "mode": "outfit",
        "message": "找项链，宽度最多8厘米，预算300元。",
    }).json()
    assert stock["code"] == "no_match" and stock["options"] == []
    assert stock["profile"]["max_width_cm"] == 8


def test_relaxation_rechecks_directory_before_confirmation(client, settings):
    preview = post_turn(client, {
        "request_id": "relax-stale-preview", "mode": "outfit",
        "message": "找带粉色的项链，预算35元。",
    }).json()
    assert preview["options"] == ["预算调到 40 元（可多看 1 件）"]

    with sqlite3.connect(settings.catalog_db) as conn:
        row = conn.execute("SELECT payload FROM products WHERE product_id = 'a04-r10'").fetchone()
        product = json.loads(row[0])
        product["availability"] = "sold_out"
        conn.execute("UPDATE products SET payload = ? WHERE product_id = 'a04-r10'", (json.dumps(product),))

    session_id = preview["session_id"]
    confirmed = post_turn(client, {
        "session_id": session_id, "request_id": "relax-stale-confirm",
        "message": preview["options"][0],
    })
    assert confirmed.status_code == 409 and confirmed.json()["code"] == "relaxation_expired"
    assert client.get(f"/api/advisor/session/{session_id}").json()["profile"]["budget_max_fen"] == 3500


def test_color_relaxation_counts_all_individually_eligible_options(client):
    preview = post_turn(client, {
        "request_id": "relax-counts", "mode": "outfit",
        "message": "想找带黑色的项链，预算50元。",
    }).json()
    assert preview["options"] == ["颜色不限（可多看 3 件）"]
    response = post_turn(client, {
        "session_id": preview["session_id"], "request_id": "relax-counts-confirm",
        "message": preview["options"][0],
    })
    assert set(ids(response)) == {"a04-r9", "a04-r10", "a04-r11"}
