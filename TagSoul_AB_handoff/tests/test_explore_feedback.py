import json
import sqlite3

import pytest

from tests.conftest import post_turn
from tests.test_advisor import pref


def explore(client, text, mode="outfit"):
    first = post_turn(client, {"request_id": "explore-first", "mode": mode, "message": text})
    session_id = first.json()["session_id"]
    result = post_turn(client, {"request_id": "explore-turn", "session_id": session_id, "action": "explore"})
    assert result.status_code == 200
    result = result.json()
    card = next(item for item in result["items"] if item["kind"] == "explore")
    return result, card


@pytest.mark.parametrize("choice", ["喜欢这个材质", "想再看这位作者"])
def test_explore_feedback_changes_next_recommendation(client, model, choice):
    initial, card = explore(client, "预算400元以内，想看项链。")
    assert card["product_id"] == "a06-r9"
    assert "材质从「uv胶」换到「陶瓷」" in card["reason"]
    assert initial["options"] == ["喜欢这个材质", "想再看这位作者"]
    session_id = initial["session_id"]
    snapshot = client.get(f"/api/advisor/session/{session_id}").json()
    assert snapshot["options"] == initial["options"]

    model.extractions.append(pref(categories=["ring"], budget_max_yuan=900))
    request = {"request_id": "explore-feedback", "session_id": session_id,
               "message": choice, "product_id": card["product_id"]}
    result = post_turn(client, request)
    assert result.status_code == 200
    after = result.json()
    assert after["items"][0]["product_id"] == card["product_id"]
    assert after["profile"]["categories"] == ["necklace"]
    assert after["profile"]["budget_max_fen"] == 40000
    assert len(model.extractions) == 1
    if choice == "喜欢这个材质":
        assert after["profile"]["materials"] == ["陶瓷"]
    else:
        assert after["profile"]["preferred_artist_id"] == "a06"
        assert "暂时没有其他" in after["reply"]
    assert post_turn(client, request).headers["X-TagSoul-Replayed"] == "true"
    stale = post_turn(client, dict(request, request_id="explore-feedback-stale"))
    assert stale.status_code == 409 and stale.json()["code"] == "explore_feedback_expired"


def test_author_feedback_keeps_hard_filters_and_prefers_another_work(client):
    initial, card = explore(client, "找耳饰，预算200元，宽度最多3厘米，不要耳针。")
    assert initial["options"] == ["想再看这位作者"]
    request = {"request_id": "explore-staff", "session_id": initial["session_id"],
               "message": "想再看这位作者", "product_id": "a03-r9"}
    assert post_turn(client, request).status_code == 409
    response = post_turn(client, dict(request, request_id="explore-right", product_id=card["product_id"])).json()
    assert response["profile"]["preferred_artist_id"] == card["artist_id"]
    assert response["items"][0]["product_id"] != card["product_id"]
    assert response["items"][0]["artist_id"] == card["artist_id"]
    assert response["profile"]["excluded_wearing_types"] == ["耳钉"]
    assert response["profile"]["max_width_cm"] == 3
    service = client.app.state.service
    for item in response["items"]:
        product = service.catalog.product(item["product_id"])
        assert product["wearing_type"] == "耳钩"
        assert product["dimensions_cm"]["width"] <= 3
        assert product["price_fen"] <= 20000 and product["availability"] == "available"


def test_catalog_missing_field_is_not_a_verified_difference(client, settings):
    with sqlite3.connect(settings.catalog_db) as db:
        full_row = db.execute("SELECT payload FROM products WHERE product_id='a04-r10'").fetchone()
        full = json.loads(full_row[0])
        for product_id in ("a04-r11", "a04-r9"):
            # A missing field on either side does not establish a difference.
            identical_or_unknown = {**full, "product_id": product_id, "colors": []}
            db.execute("UPDATE products SET payload=? WHERE product_id=?", (json.dumps(identical_or_unknown), product_id))

    first = post_turn(client, {"request_id": "no-difference", "mode": "outfit",
                              "message": "预算50元，想看项链。"}).json()
    result = post_turn(client, {"request_id": "only-matches", "session_id": first["session_id"],
                               "action": "explore"}).json()
    assert {item["kind"] for item in result["items"]} == {"recommendation"}
    assert not result["options"]
    assert "没有能核对出差异的新作品" in result["reply"]
