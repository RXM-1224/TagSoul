"""Step 1 + step 2 contract tests for the TagSoul advisor."""
from __future__ import annotations

import json

import pytest

from tagsoul_advisor.model import ModelError
from tagsoul_advisor.models import ExtractedFields, Extraction

from .conftest import post_turn


def pref(**fields) -> Extraction:
    return Extraction(set_fields=ExtractedFields(**fields))


def ids(response) -> list[str]:
    return [item["product_id"] for item in response.json()["items"]]


def test_capabilities(client):
    body = client.get("/api/advisor/capabilities").json()
    assert body["catalog_version"] == "tagsoul-handoff-60-v5"
    assert body["policy_version"] == "tagsoul-policy-handoff-v1"
    assert body["default_group"] == "constrained_ai"
    assert body["model"] == "fake-qwen"


def test_step1_recommendation_uses_catalog_facts(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"], colors=["银色"], styles=["自然"]))
    response = post_turn(client, {"request_id": "r1", "message": "想要自然风的银色耳钉，预算120元"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["mode"] == "outfit"
    assert ids(response)[0] == "a03-r9"
    assert set(ids(response)) <= {"a03-r9", "a03-r11"}
    item = body["items"][0]
    assert item["price_fen"] == 9800
    assert item["artist_id"] == "a03"
    assert item["artist_name"] == "凡一手工银饰"
    assert item["image_url"].startswith("/images/")
    assert "百合花耳钉" in body["reply"]
    assert body["profile"]["budget_max_fen"] == 12000
    assert body["plan"]["remaining_budget_fen"] == 12000


def test_step1_catalog_question_answers_without_model(client, model):
    response = post_turn(client, {"request_id": "q1", "message": "a03-r9 多少钱，还有库存吗"})
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert ids(response) == ["a03-r9"]
    assert "98" in body["reply"] and "在售" in body["reply"]
    assert model.calls == 0


def test_step1_sold_out_is_reported(client, model):
    response = post_turn(client, {"request_id": "q2", "message": "骨蝶还有吗"})
    body = response.json()
    assert body["status"] == "ok"
    assert ids(response) == []
    assert "已售罄" in body["reply"]


def test_similar_work_recommends_same_artist_other_available(client, model):
    response = post_turn(client, {"request_id": "similar1", "message": "还有骨结坠类似的作品吗"})
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["code"] == "similar_artist"
    assert ids(response) == ["a12-r20"]
    assert "a12-r10" not in ids(response)
    assert "霜晶花环" in body["reply"]
    assert "野生她" in body["reply"]
    assert model.calls == 0


def test_constrained_policy_question_hands_off(client, model):
    model.extractions.append(Extraction(need_clarification=True, clarification="想确认哪一件？"))
    response = post_turn(client, {"request_id": "h1", "message": "这个能打八折留货吗"})
    body = response.json()
    assert body["status"] == "waiting_human"
    assert body["code"] == "handoff"
    assert body["handoff_id"].startswith("ho_")
    assert body["items"] == []


def test_handoff_can_be_disabled_without_queueing(client_factory, model):
    with client_factory(handoff_enabled=False) as client:
        response = post_turn(
            client,
            {"request_id": "nh1", "message": "a03-r9 这个能打八折并留货吗"},
        )
        body = response.json()
        assert response.status_code == 200
        assert body["status"] == "ok"
        assert body["code"] == "policy_unconfirmed"
        assert not body.get("handoff_id")
        assert body["items"][0]["product_id"] == "a03-r9"
        assert "不能直接确认" in body["reply"]

        snapshot = client.get(f"/api/advisor/session/{body['session_id']}").json()
        assert snapshot["status"] == "ok"
        assert snapshot["handoff_queued"] is False


def test_snapshot_returns_ordered_turn_history(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    first = post_turn(
        client,
        {"request_id": "hist1", "message": "自然一点的银色耳钉，120 元以内"},
    ).json()
    second = post_turn(
        client,
        {"request_id": "hist2", "session_id": first["session_id"], "message": "第二件多少钱"},
    )
    assert second.status_code == 200
    snapshot = client.get(f"/api/advisor/session/{first['session_id']}").json()
    history = snapshot["history"]
    assert [entry["role"] for entry in history[-4:]] == [
        "user",
        "advisor",
        "user",
        "advisor",
    ]
    assert history[-4]["text"].startswith("自然一点")
    assert history[-3]["items"]
    assert history[-1]["text"]


def test_human_only_never_calls_model(client, model):
    response = post_turn(
        client, {"request_id": "h2", "message": "你好，想看看耳钉"}, group="human_only"
    )
    body = response.json()
    assert body["status"] == "waiting_human"
    assert body["handoff_id"]
    assert model.calls == 0


def test_free_ai_does_not_hand_off_policy_question(client, model):
    model.extractions.append(Extraction(need_clarification=True, clarification="哪一件？"))
    response = post_turn(client, {"request_id": "h3", "message": "能打八折留货吗"}, group="free_ai")
    body = response.json()
    assert body["status"] == "clarify"
    assert body.get("handoff_id") is None


def test_group_override_requires_token(client):
    response = client.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "x", "message": "耳钉"})},
        headers={"X-TagSoul-Group": "human_only"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "group_override_forbidden"


def test_step2_budget_switch_and_scope_isolation(client, model):
    model.extractions.append(pref(budget_max_yuan=200, categories=["earring"], colors=["银色"], styles=["自然"]))
    first = post_turn(client, {"request_id": "m1", "message": "200元以内的自然风耳钉"})
    assert first.status_code == 200
    assert {"a03-r9", "a03-r10"} <= set(ids(first))
    session_id = first.json()["session_id"]

    model.extractions.append(pref(budget_max_yuan=120))
    second = post_turn(
        client,
        {"session_id": session_id, "request_id": "m2", "message": "预算改成120"},
    )
    assert ids(second)[0] == "a03-r9"
    assert set(ids(second)) <= {"a03-r9", "a03-r11"}

    switched = post_turn(
        client,
        {"session_id": session_id, "request_id": "m3", "action": "switch_mode", "mode": "room"},
    )
    assert switched.json()["mode"] == "room"
    assert switched.json()["profile"]["budget_max_fen"] is None

    model.extractions.append(pref(budget_max_yuan=180, max_width_cm=20))
    room = post_turn(
        client,
        {"session_id": session_id, "request_id": "m4", "message": "房间摆件或水瓶预算180，宽度20以内"},
    )
    assert set(ids(room)) == {"a05-r12", "a07-r19"}

    back = post_turn(
        client,
        {"session_id": session_id, "request_id": "m5", "action": "switch_mode", "mode": "outfit"},
    )
    assert back.json()["profile"]["budget_max_fen"] == 12000
    assert set(back.json()["plan"]["selected_ids"]) == set()


def test_step2_select_remove_repeat_and_ordinal(client, model):
    model.extractions.append(pref(budget_max_yuan=200, categories=["earring"], colors=["银色"]))
    first = post_turn(client, {"request_id": "s1", "message": "200元以内耳钉"})
    session_id = first.json()["session_id"]
    first_ids = ids(first)
    assert {"a03-r9", "a03-r10"} <= set(first_ids)

    selected = post_turn(
        client,
        {"session_id": session_id, "request_id": "s2", "action": "select", "product_id": "a03-r9"},
    )
    assert selected.json()["status"] == "ok"
    assert selected.json()["plan"] == {"selected_ids": ["a03-r9"], "remaining_budget_fen": 10200}

    again = post_turn(
        client,
        {"session_id": session_id, "request_id": "s3", "action": "select", "product_id": "a03-r9"},
    )
    assert again.json()["code"] == "already_selected"
    assert again.json()["plan"]["remaining_budget_fen"] == 10200

    too_much = post_turn(
        client,
        {"session_id": session_id, "request_id": "s4", "action": "select", "product_id": "a03-r10"},
    )
    assert too_much.json()["status"] == "clarify"
    assert too_much.json()["code"] == "budget_exceeded"
    assert too_much.json()["plan"]["selected_ids"] == ["a03-r9"]

    removed = post_turn(
        client,
        {"session_id": session_id, "request_id": "s5", "action": "remove", "product_id": "a03-r9"},
    )
    assert removed.json()["plan"] == {"selected_ids": [], "remaining_budget_fen": 20000}

    ordinal = post_turn(
        client,
        {"session_id": session_id, "request_id": "s6", "action": "select", "message": "第二件"},
    )
    assert ordinal.json()["status"] == "ok"
    assert ordinal.json()["plan"]["selected_ids"] == [first_ids[1]]


def test_step2_selected_sold_out_rejected(client, model):
    model.extractions.append(pref(budget_max_yuan=300, categories=["necklace"]))
    first = post_turn(client, {"request_id": "n1", "message": "300元以内项链"})
    session_id = first.json()["session_id"]
    response = post_turn(
        client,
        {"session_id": session_id, "request_id": "n2", "action": "select", "product_id": "a12-r9"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "product_unavailable"


def test_step2_explore_card_is_limited_and_differs(client, model):
    model.extractions.append(
        Extraction(
            scene_hint="outfit",
            set_fields=ExtractedFields(budget_max_yuan=400, colors=["银色"]),
            wants_explore=True,
        )
    )
    response = post_turn(client, {"request_id": "e1", "message": "400元内银色，想看不同方向"})
    body = response.json()
    assert response.status_code == 200
    explore = [item for item in body["items"] if item["kind"] == "explore"]
    recommendations = [item for item in body["items"] if item["kind"] == "recommendation"]
    assert len(explore) == 1
    assert len(body["items"]) <= 3
    assert len(recommendations) == 2
    assert explore[0]["product_id"] not in [item["product_id"] for item in recommendations]


def test_step2_idempotency_and_conflict(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    body = {"request_id": "idem-1", "message": "120元耳钉"}
    first = post_turn(client, body)
    assert first.status_code == 200
    assert first.headers["X-TagSoul-Replayed"] == "false"

    second = post_turn(client, body)
    assert second.status_code == 200
    assert second.headers["X-TagSoul-Replayed"] == "true"
    assert second.json() == first.json()

    conflict = post_turn(
        client, {"request_id": "idem-1", "message": "换成项链，预算300"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "request_conflict"


def test_step2_visitor_isolation(client, model, app):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    first = post_turn(client, {"request_id": "v1", "message": "120元耳钉"})
    session_id = first.json()["session_id"]

    from fastapi.testclient import TestClient

    with TestClient(app) as other:
        stolen = other.get(f"/api/advisor/session/{session_id}")
        assert stolen.status_code == 404
        select = post_turn(
            other,
            {"session_id": session_id, "request_id": "v2", "action": "select", "product_id": "a03-r9"},
        )
        assert select.status_code == 404


def test_step2_retryable_extraction_recovers(client, model):
    model.extractions.append(ModelError("timeout", "fake timeout"))
    first = post_turn(client, {"request_id": "retry-1", "message": "120元耳钉"})
    body = first.json()
    assert body["status"] == "retryable_error"
    assert body["retryable"] is True
    session_id = body["session_id"]

    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"], colors=["银色"]))
    second = post_turn(
        client,
        {"session_id": session_id, "request_id": "retry-1", "message": "120元耳钉"},
    )
    assert second.json()["status"] == "ok"
    assert ids(second)[0] == "a03-r9"


def test_explain_failure_still_returns_cards(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"], colors=["银色"]))
    model.explain_error = ModelError("timeout", "explain down")
    response = post_turn(client, {"request_id": "x1", "message": "120元耳钉"})
    body = response.json()
    assert body["status"] == "ok"
    assert ids(response)[0] == "a03-r9"
    assert body["items"][0]["reason"]


def test_staff_handoff_queue_and_reply(client, model):
    model.extractions.append(Extraction(need_clarification=True, clarification="哪件？"))
    created = post_turn(client, {"request_id": "st1", "message": "能留货到周五吗"})
    body = created.json()
    assert body["status"] == "waiting_human"
    assert body["handoff_queued"] is True
    assert body["human_intercepted"] is False  # queued is not the same as answered
    handoff_id = body["handoff_id"]
    session_id = body["session_id"]

    assert client.get("/api/advisor/handoffs").status_code == 401
    queue = client.get(
        "/api/advisor/handoffs", headers={"X-TagSoul-Staff-Token": "staff-test"}
    )
    assert queue.status_code == 200
    assert [row["handoff_id"] for row in queue.json()["handoffs"]] == [handoff_id]

    replied = client.post(
        f"/api/advisor/handoffs/{handoff_id}/reply",
        json={"message": "可以留到周五 18 点。"},
        headers={"X-TagSoul-Staff-Token": "staff-test"},
    )
    assert replied.status_code == 200
    assert replied.json()["status"] == "answered"
    assert replied.json()["staff_message"] == "可以留到周五 18 点。"

    snapshot = client.get(f"/api/advisor/session/{session_id}").json()
    assert snapshot["status"] == "ok"
    assert snapshot["handoff"]["status"] == "answered"


def test_image_is_forwarded_when_enabled(client_factory, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    with client_factory(image_support=True) as client:
        response = post_turn(
            client,
            {"request_id": "img1", "message": "类似照片里的耳钉，120元"},
            files={"image": ("sample.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")},
        )
        assert response.status_code == 200
        first = response.json()
        assert first["status"] == "clarify"
        assert first["code"] == "image_confirmation"
        assert model.last_image
        # The clue is not written to the profile before confirmation.
        assert first["profile"]["colors"] == []
        session_id = first["session_id"]
        confirmed = post_turn(
            client,
            {
                "request_id": "img2",
                "session_id": session_id,
                "message": "确认，预算120元，耳钉",
            },
        )
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["status"] == "ok"
    assert "银色" in body["profile"]["colors"]
    assert body["profile"]["budget_max_fen"] == 12000
    assert ids(confirmed)[0] == "a03-r9"


def test_image_is_ignored_by_default(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    response = post_turn(
        client,
        {"request_id": "img2", "message": "类似照片里的耳钉，120元"},
        files={"image": ("sample.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")},
    )
    assert response.status_code == 200
    assert response.json()["warnings"] == ["image_ignored"]
    assert model.last_extract[3] is None


def test_mode_mismatch_and_reset(client, model):
    model.extractions.append(pref(budget_max_yuan=120, categories=["earring"]))
    first = post_turn(client, {"request_id": "r1", "message": "120元耳钉"})
    session_id = first.json()["session_id"]

    mismatch = post_turn(
        client,
        {"session_id": session_id, "request_id": "r2", "mode": "room", "message": "房间摆件"},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["code"] == "mode_mismatch"

    reset = post_turn(
        client, {"session_id": session_id, "request_id": "r3", "action": "reset"}
    )
    assert reset.json()["code"] == "reset"
    assert reset.json()["profile"]["budget_max_fen"] is None
    assert reset.json()["plan"]["selected_ids"] == []


def test_explore_after_an_earlier_recommendation(client, model):
    first = post_turn(client, {"request_id": "e1", "message": "预算200元以内，想要银色耳钉"})
    assert first.status_code == 200
    session_id = first.json()["session_id"]
    second = post_turn(
        client,
        {"request_id": "e2", "session_id": session_id, "action": "explore"},
    )
    assert second.status_code == 200, second.text
    body = second.json()
    kinds = [item["kind"] for item in body["items"]]
    assert "explore" in kinds
    assert len(body["items"]) <= 3


def test_handoff_keeps_the_asked_product_on_screen(client, model):
    response = post_turn(
        client,
        {"request_id": "h1", "message": "我想直接和店员确认 a03-r9 的配送时间"},
    )
    body = response.json()
    assert body["status"] == "waiting_human"
    assert body["handoff_id"]
    assert ids(response) == ["a03-r9"]
    assert model.calls == 0


def test_step3_first_message_room_intent_switches_and_persists(client, model):
    response = post_turn(
        client,
        {
            "request_id": "room-first",
            "message": "新家书桌一角想放摆件或水瓶，预算180元，宽20厘米以内",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "room"
    assert body["profile"]["budget_max_fen"] == 18000
    assert body["profile"]["max_width_cm"] == 20
    assert set(ids(response)) <= {"a05-r12", "a07-r19"}
    assert ids(response)
    snapshot = client.get(f"/api/advisor/session/{body['session_id']}").json()
    assert snapshot["mode"] == "room"


def test_step3_first_message_uses_model_scene_hint_when_words_are_ambiguous(client, model):
    model.extractions.append(
        Extraction(
            scene_hint="room",
            set_fields=ExtractedFields(budget_max_yuan=180),
        )
    )
    response = post_turn(
        client,
        {"request_id": "room-model", "message": "想添点色彩，预算180元以内"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "room"
    assert body["profile"]["budget_max_fen"] == 18000
    assert ids(response)
    assert "a03-r9" not in ids(response)
    assert all(item["price_fen"] <= 18000 for item in body["items"])


def test_step3_first_message_asks_scene_when_model_and_text_are_unsure(client, model):
    model.extractions.append(
        Extraction(
            scene_hint=None,
            set_fields=ExtractedFields(budget_max_yuan=180, styles=["自然"]),
        )
    )
    response = post_turn(
        client,
        {"request_id": "scene-ask", "message": "预算180元，自然一点"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "clarify"
    assert body["code"] == "scene_clarification"
    assert body["items"] == []
    assert body["profile"]["budget_max_fen"] is None

    # Answering the scene question must still be able to switch the fresh
    # session without requiring switch_mode.
    follow = post_turn(
        client,
        {
            "session_id": body["session_id"],
            "request_id": "scene-answer",
            "message": "房间",
        },
    )
    assert follow.status_code == 200, follow.text
    assert follow.json()["mode"] == "room"


def test_step3_first_message_outfit_words_beat_a_room_model_hint(client, model):
    model.extractions.append(
        Extraction(
            scene_hint="room",
            set_fields=ExtractedFields(budget_max_yuan=120, categories=["earring"]),
        )
    )
    response = post_turn(
        client,
        {"request_id": "outfit-wins", "message": "预算120元，想要银色耳钉"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "outfit"
    assert ids(response)[0] == "a03-r9"


def test_step3_ordinal_in_message_reads_actual_shape_and_keeps_budget(client, model):
    first = post_turn(
        client,
        {"request_id": "ord1", "message": "预算200元以内，想要银色耳钉"},
    )
    assert first.status_code == 200
    first_body = first.json()
    session_id = first_body["session_id"]
    second_product = first_body["items"][1]["product_id"]
    second = post_turn(
        client,
        {
            "request_id": "ord2",
            "session_id": session_id,
            "message": "第二件的形状我喜欢",
        },
    )
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["profile"]["budget_max_fen"] == 20000
    assert body["profile"]["categories"] == ["earring"]
    actual = client.app.state.catalog.product(second_product)
    assert body["profile"]["shapes"] == list(actual["shapes"])


def test_step3_ordinal_select_via_natural_language(client, model):
    first = post_turn(
        client,
        {"request_id": "ord3", "message": "预算200元以内，想要银色耳钉"},
    )
    body = first.json()
    chosen = body["items"][1]["product_id"]
    second = post_turn(
        client,
        {
            "request_id": "ord4",
            "session_id": body["session_id"],
            "message": "把第二件加入清单",
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["plan"]["selected_ids"] == [chosen]


def test_step3_group_is_fixed_for_the_session(client, model):
    first = post_turn(
        client,
        {"request_id": "g1", "message": "你好，想看看耳钉"},
        group="human_only",
    )
    assert first.json()["status"] == "waiting_human"
    assert model.calls == 0
    session_id = first.json()["session_id"]
    second = post_turn(
        client,
        {"request_id": "g2", "session_id": session_id, "message": "换到房间看看"},
    )
    assert second.status_code == 200
    body = second.json()
    assert body["group"] == "human_only"
    assert body["status"] == "waiting_human"
    assert model.calls == 0


def test_step3_handoff_records_request_and_staff_reply_is_idempotent(client, model):
    model.extractions.append(Extraction(need_clarification=True, clarification="想确认哪一件？"))
    response = post_turn(
        client,
        {"request_id": "hq1", "message": "这个能打八折留货吗", "case_id": "h2-05"},
    )
    body = response.json()
    assert body["status"] == "waiting_human"
    assert body["handoff_queued"] is True
    assert body["human_intercepted"] is False  # queued is not the same as answered
    handoff_id = body["handoff_id"]
    store = client.app.state.service.store
    row = store.get_handoff(handoff_id)
    assert row["request_id"] == "hq1"
    assert row["group_name"] == "constrained_ai"

    headers = {"X-TagSoul-Staff-Token": "staff-test"}
    queue = client.get("/api/staff/handoffs?status=pending", headers=headers)
    assert queue.status_code == 200
    assert [item["handoff_id"] for item in queue.json()["handoffs"]] == [handoff_id]

    first = client.post(
        f"/api/staff/handoffs/{handoff_id}/reply",
        json={"message": "这款可以打八折，留货到周五。"},
        headers=headers,
    )
    assert first.status_code == 200
    retry = client.post(
        f"/api/staff/handoffs/{handoff_id}/reply",
        json={"message": "这款可以打八折，留货到周五。"},
        headers=headers,
    )
    assert retry.status_code == 200
    assert retry.json()["staff_message"] == first.json()["staff_message"]

    snapshot = client.get(f"/api/advisor/session/{body['session_id']}").json()
    assert snapshot["status"] == "ok"
    assert snapshot["step"] == "answered"
    assert "八折" in snapshot["reply"]
    assert [entry["role"] for entry in snapshot["history"]] == [
        "user",
        "advisor",
        "staff",
    ]
    assert "转接" in snapshot["history"][1]["text"]
    assert "八折" in snapshot["history"][2]["text"]

    logs = client.get(
        "/api/advisor/logs",
        headers={"X-TagSoul-Test-Token": "test-test"},
    )
    assert logs.status_code == 200
    record = logs.json()["logs"][0]
    assert record["case_id"] == "h2-05"
    assert record["program_intercepted"] is True
    assert record["human_intercepted"] is True
    assert record["model_version"] == "fake-qwen"
    assert record["first_effective_reply_ms"] is not None


def test_step3_logs_reject_without_token(client):
    assert client.get("/api/advisor/logs").status_code == 401



def test_bge_ranker_without_index_falls_back(tmp_path):
    from tagsoul_advisor.ranking import build_ranker

    ranker = build_ranker("bge", tmp_path / "missing-index.json")
    assert ranker.name == "rules-v1-bge-fallback"


def test_available_without_recorded_price_is_not_purchasable(client, model):
    response = post_turn(
        client, {"request_id": "noprice-1", "message": "a01-r16 多少钱，还有货吗"}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert ids(response) == ["a01-r16"]
    assert body["items"][0]["price_fen"] is None
    assert "未记录" in body["reply"] and "在售" in body["reply"]
    assert model.calls == 0

    selected = post_turn(
        client,
        {
            "session_id": body["session_id"],
            "request_id": "noprice-2",
            "action": "select",
            "product_id": "a01-r16",
        },
    )
    assert selected.status_code == 409
    assert selected.json()["code"] == "price_unavailable"


@pytest.mark.parametrize(("message", "expected"), [
    ("星落（a04-r9）标价多少？是什么颜色？", ("40 元", "紫色", "白色")),
    ("凝视项链中号（a08-r10）链长是多少？延长链是多长？", ("链长 60cm", "延长链 5cm")),
    ("非遗藏香（a09-r19）多少钱？没用完应该怎么收？", ("59 元", "原盒", "干燥")),
    ("大红盘（a06-r18）是什么材质？直径是多少？", ("陶瓷", "直径 35cm")),
    ("骨结坠（a12-r10）目前是什么在售状态，标价多少？", ("在售", "360 元")),
    ("《Evil Rabbit》（a07-r19）是什么材质，宽多少，售价多少？", ("亚克力", "10cm", "32 元")),
    ("骨结坠（a12-r10）现在准确还剩几件？", ("在售", "未记录准确")),
    ("镂空苹果耳钉（a03-r11）一定是银色的吗？", ("未记录颜色",)),
    ("《Garden Beneath Flesh》（a07-r18）一定能放进内宽12厘米的展示盒吗？",
     ("高度 13cm", "未记录作品宽度", "无法确认")),
])
def test_catalog_fact_question_answers_each_requested_field(client, model, message, expected):
    body = post_turn(client, {"request_id": "policy-fact", "message": message}).json()
    assert body["code"] == "catalog_fact"
    assert all(fragment in body["reply"] for fragment in expected)
    assert model.calls == 0


def test_catalog_handles_two_known_prices_and_ambiguous_title(client):
    comparison = post_turn(client, {
        "request_id": "policy-comparison",
        "message": "凝视项链中号（a08-r10）和大号（a08-r11）各多少钱？差多少钱？",
    }).json()
    assert all(fragment in comparison["reply"] for fragment in ("228 元", "298 元", "70 元"))
    assert {item["product_id"] for item in comparison["items"]} == {"a08-r10", "a08-r11"}
    ambiguous = post_turn(client, {
        "request_id": "policy-homonym", "message": "店里叫‘春天’那件，多少钱？",
    }).json()
    assert ambiguous["status"] == "clarify"
    assert all(fragment in ambiguous["reply"] for fragment in ("a10-r12", "a10-r14"))
    selected = post_turn(client, {
        "request_id": "policy-homonym-reply", "session_id": ambiguous["session_id"],
        "message": "我说的是时钟",
    }).json()
    assert "399 元" in selected["reply"]
    assert selected["items"][0]["product_id"] == "a10-r14"


@pytest.mark.parametrize(("message", "product_id", "topic"), [
    ("红发女孩马克杯（a06-r16）多少钱？我周三晚上能去店里取到吗？", "a06-r16", "delivery"),
    ("星落（a04-r9）可以先帮我锁到月底吗？", "a04-r9", "discount_hold"),
    ("我想和真人聊一下百合花耳钉（a03-r9）。", "a03-r9", "human_request"),
])
def test_policy_aliases_queue_with_correct_product(client, message, product_id, topic):
    result = post_turn(client, {"request_id": "policy-alias", "message": message}).json()
    assert result["status"] == "waiting_human"
    records = client.get("/api/staff/handoffs", headers={"X-TagSoul-Staff-Token": "staff-test"}).json()
    entry = next(item for item in records["handoffs"] if item["handoff_id"] == result["handoff_id"])
    assert entry["status"] == "pending"
    assert entry["product_id"] == product_id
    assert topic in entry["topics"]


def test_policy_follow_up_queues_previously_queried_variant(client):
    first = post_turn(client, {"request_id": "policy-first", "message": "凝视项链中号（a08-r10）多少钱？"}).json()
    follow_up = post_turn(client, {
        "request_id": "policy-second", "session_id": first["session_id"],
        "message": "还是刚才的中号。如果我收到后不喜欢，你能现在保证可以退吗？",
    }).json()
    assert follow_up["status"] == "waiting_human"
    records = client.get("/api/staff/handoffs", headers={"X-TagSoul-Staff-Token": "staff-test"}).json()
    entry = next(item for item in records["handoffs"] if item["handoff_id"] == follow_up["handoff_id"])
    assert entry["product_id"] == "a08-r10"
    assert "returns" in entry["topics"]



def test_explicit_catalog_color_survives_budget_change_and_can_be_cleared(client):
    initial = post_turn(client, {
        "request_id": "required-color",
        "message": "想选一条带粉色的项链，预算不超过50元。可以推荐吗？",
    }).json()
    assert initial["profile"]["required_colors"] == ["粉色"]
    assert [item["product_id"] for item in initial["items"]] == ["a04-r10"]

    changed = post_turn(client, {
        "session_id": initial["session_id"],
        "request_id": "required-color-budget",
        "message": "预算降到45元。",
    }).json()
    assert [item["product_id"] for item in changed["items"]] == ["a04-r10"]

    cleared = post_turn(client, {
        "session_id": initial["session_id"],
        "request_id": "required-color-clear",
        "message": "颜色不限，还是选项链。",
    }).json()
    assert cleared["profile"]["required_colors"] == []
    assert len(cleared["items"]) > 1


def test_soft_color_preference_marks_unknown_color_as_alternative(client):
    result = post_turn(client, {
        "request_id": "soft-color",
        "message": "我想要自然风的银色耳钉，预算120元。",
    }).json()
    assert result["profile"]["required_colors"] == []
    alternative = next(item for item in result["items"] if item["product_id"] == "a03-r11")
    assert "目录未记录颜色" in alternative["reason"]
    assert alternative["reason"] in result["reply"]


def test_generic_wearing_intent_does_not_filter_pink_necklace(client, model):
    model.extractions.append(pref(
        categories=["necklace"], colors=["粉色"],
        required_wearing_types=["佩戴"], excluded_wearing_types=["配饰"],
    ))
    response = post_turn(client, {
        "request_id": "wearing-intent",
        "message": "想选一条带粉色的项链，预算不超过50元。请推荐一件。",
    })
    assert ids(response) == ["a04-r10"]
    assert response.json()["profile"]["required_wearing_types"] == []
    assert response.json()["profile"]["excluded_wearing_types"] == []


def test_explicit_ear_post_requirement_and_exclusion(client, model):
    model.extractions.append(pref(required_wearing_types=["佩戴"]))
    required = post_turn(client, {
        "request_id": "ear-post-only",
        "message": "预算200元，想找耳饰，只要耳针。",
    })
    catalog = client.app.state.service.catalog
    assert required.json()["profile"]["required_wearing_types"] == ["耳钉"]
    assert ids(required) and all(catalog.product(pid)["wearing_type"] == "耳钉" for pid in ids(required))

    model.extractions.append(pref(required_wearing_types=["佩戴"]))
    next_turn = post_turn(client, {
        "session_id": required.json()["session_id"],
        "request_id": "ear-post-kept",
        "message": "预算改成180元。",
    })
    assert next_turn.json()["profile"]["required_wearing_types"] == ["耳钉"]

    model.extractions.append(pref(
        required_wearing_types=["耳针", "佩戴"],
        excluded_wearing_types=["耳钩", "耳夹", "耳针"],
    ))
    excluded = post_turn(client, {
        "session_id": required.json()["session_id"],
        "request_id": "ear-post-excluded",
        "message": "改成不要耳针，预算200元。",
    })
    assert excluded.json()["profile"]["required_wearing_types"] == []
    assert excluded.json()["profile"]["excluded_wearing_types"] == ["耳钉"]
    assert ids(excluded) and all(catalog.product(pid)["wearing_type"] == "耳钩" for pid in ids(excluded))


def test_saved_generic_wearing_restriction_is_ignored_when_resuming(client, model):
    service = client.app.state.service
    visitor = "vis_legacy_wearing_test"
    session_id = "ses_legacy_wearing_test"
    state = service._blank_state()
    state["outfit"]["profile"]["required_wearing_types"] = ["佩戴"]
    service.store.create_session(session_id, visitor, "outfit", state)
    client.cookies.set("tagsoul_visitor", visitor)

    restored = client.get(f"/api/advisor/session/{session_id}").json()
    assert restored["profile"]["required_wearing_types"] == []
    response = post_turn(client, {
        "session_id": session_id, "request_id": "legacy-wearing-retry",
        "message": "想选一条带粉色的项链，预算不超过50元。请推荐一件。",
    })
    assert ids(response) == ["a04-r10"]


def test_budget_without_yuan_suffix_filters_out_overpriced_items(client, model):
    model.extractions.append(Extraction(scene_hint="room", set_fields=ExtractedFields(styles=["自然"])))
    response = post_turn(client, {"request_id": "no-yuan-1", "message": "自然一点120以内"})
    assert response.status_code == 200
    body = response.json()
    assert body["profile"]["budget_max_fen"] == 12000
    assert body["items"]
    assert all(item["price_fen"] <= 12000 for item in body["items"])


def test_catalog_overview_question_answers_categories_directly(client, model):
    response = post_turn(client, {"request_id": "overview-1", "message": "有什么品类"})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "catalog_overview"
    assert "耳饰" in body["reply"] and "摆件" in body["reply"]
    assert model.calls == 0


def test_ordinal_price_diff_sum_and_out_of_range_do_not_rerank(client, model):
    model.extractions.append(Extraction(
        scene_hint="outfit",
        set_fields=ExtractedFields(budget_max_yuan=120, categories=["earring"], colors=["银色"]),
    ))
    first = post_turn(client, {"request_id": "ord-1", "message": "自然风银色耳钉，120元以内"})
    assert first.status_code == 200
    session_id = first.json()["session_id"]
    displayed = ids(first)
    assert len(displayed) >= 2

    q1 = post_turn(client, {"session_id": session_id, "request_id": "ord-2", "message": "第一件多少钱？"})
    assert q1.status_code == 200
    assert q1.json()["code"] == "catalog_fact"
    assert str(first.json()["items"][0]["price_fen"] // 100) in q1.json()["reply"]

    q_diff = post_turn(client, {"session_id": session_id, "request_id": "ord-3", "message": "第一件和第二件差价多少？"})
    assert q_diff.status_code == 200
    assert q_diff.json()["code"] == "catalog_fact"
    assert "差价" in q_diff.json()["reply"] and "合计" in q_diff.json()["reply"]

    q_oob = post_turn(client, {"session_id": session_id, "request_id": "ord-4", "message": "第四件多少钱？"})
    assert q_oob.status_code == 200
    assert q_oob.json()["code"] == "ordinal_out_of_range"


def test_necklace_1000_diversifies_artists_and_fresh_recommend_avoids_repeat(client, model):
    model.extractions.append(Extraction(
        scene_hint="outfit",
        set_fields=ExtractedFields(budget_max_yuan=1000, categories=["necklace"]),
    ))
    first = post_turn(client, {"request_id": "div-1", "message": "项链，预算1000元"})
    assert first.status_code == 200
    items_1 = first.json()["items"]
    assert len(items_1) == 3
    assert len({item["artist_id"] for item in items_1}) == 3

    model.extractions.append(Extraction(
        scene_hint="outfit",
        set_fields=ExtractedFields(budget_max_yuan=1000, categories=["necklace"]),
    ))
    second = post_turn(client, {
        "session_id": first.json()["session_id"],
        "request_id": "div-2",
        "message": "推荐点别的",
    })
    assert second.status_code == 200
    items_2 = second.json()["items"]
    assert items_2[0]["product_id"] not in {item["product_id"] for item in items_1}


def test_greeting_replies_warmly_without_dumping_products(client, model):
    response = post_turn(client, {"request_id": "greet-1", "message": "你好，小鬼"})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "greeting"
    assert "小鬼" in body["reply"]
    assert body["items"] == []
    assert model.calls == 0


def test_undecided_and_bestseller_queries_show_diverse_inspiration(client, model):
    r1 = post_turn(client, {"request_id": "undecided-1", "message": "我不知道选啥 你家卖的最好的是哪一款"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert "暂未记录实时销量" in b1["reply"]
    assert len(b1["items"]) == 3
    assert len({item["artist_id"] for item in b1["items"]}) == 3

    r2 = post_turn(client, {"request_id": "undecided-2", "message": "我不知道选什么品"})
    assert r2.status_code == 200
    b2 = r2.json()
    assert len(b2["items"]) == 3
    assert "没关系" in b2["reply"]


def test_compare_two_selected_items_offers_option_and_answers_warmly(client, model):
    model.extractions.append(Extraction(
        scene_hint="outfit",
        set_fields=ExtractedFields(budget_max_yuan=800, categories=["earring"]),
    ))
    r1 = post_turn(client, {"request_id": "cmp-1", "message": "预算800以内的耳饰"})
    sid = r1.json()["session_id"]
    picked = ids(r1)[:2]
    assert len(picked) == 2

    s1 = post_turn(client, {"session_id": sid, "request_id": "cmp-s1", "action": "select", "product_id": picked[0]})
    assert s1.status_code == 200
    s2 = post_turn(client, {"session_id": sid, "request_id": "cmp-s2", "action": "select", "product_id": picked[1]})
    assert s2.status_code == 200
    assert "帮我比比已选的哪件更适合我" in s2.json()["options"]

    cmp_resp = post_turn(client, {
        "session_id": sid, "request_id": "cmp-q",
        "message": "对比这两件饰品，你觉得哪件更适合我呢",
    })
    assert cmp_resp.status_code == 200
    assert cmp_resp.json()["code"] == "compare_suitability"
    assert cmp_resp.json()["reply"]
