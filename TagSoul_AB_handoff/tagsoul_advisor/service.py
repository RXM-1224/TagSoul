"""Conversation and recommendation service.

The HTTP layer is deliberately thin: all decisions about scene, preferences,
budget, eligibility, exploration, policy handoff and persistence live here so
the same rules can be exercised by tests without a browser.
"""
from __future__ import annotations

import hashlib
import json
import re
import logging
import secrets
import threading
import time
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import Any

from tagsoul_catalog import Catalog
from tagsoul_catalog.ranking import ALIASES, eligible_products, rank_products

from .config import Settings
from .embeddings import OllamaEncoder, catalog_texts, text_hash
from .model import AdvisorModel, ModelError
from . import __version__
from .models import PROFILE_LIST_FIELDS, Extraction, ImageClues, Profile, TurnPayload
from .ranking import Ranker, build_ranker
from .store import Store

SCENES = ("outfit", "room")
APPEND_FIELDS = {"excluded_categories", "excluded_wearing_types", "excluded_materials"}
WEARING_TYPE_FIELDS = ("required_wearing_types", "excluded_wearing_types")
EAR_WEARING_TYPES = ("耳针", "耳钉", "耳钩", "耳夹", "耳骨夹")
CLEAR_ALIASES = {"budget_max_yuan": "budget_max_fen"}
FIELD_LABELS = (
    ("categories", "品类"),
    ("styles", "风格"),
    ("colors", "颜色"),
    ("materials", "材质"),
    ("shapes", "轮廓"),
    ("finishes", "工艺"),
)

TOPIC_PATTERNS = {
    "discount_hold": r"折扣|打折|八折|九折|优惠|便宜点|留货|预留|留住|降价|留(?:一件|一个|一|个|着|起来)|锁(?:货|单|到)",
    "delivery": r"发货|配送|快递|送到|多久到|几天到|周五|周末|取货|取到|过去取|到店取|去店里取|自提|上门|当日达|次日达",
    "returns": r"退货|换货|退换|退款|售后|定制|(?:能|可以|可不可以|能不能|保证可以)退(?:吗|[？?。，]|$)",
}
EXPLICIT_HUMAN_RE = (
    r"(?:找|联系|咨询|转(?:接)?|和|跟|让|请)(?:一下|直接|一下这位)?"
    r"(?:店员|人工|真人|客服|工作人员)|找人|(?:^|[，。])转接(?:[。！!]|$)"
    r"|^(?:人工|真人客服)[。！! ]*$"
)
PRODUCT_REFERENCE_RE = r"刚才|上一件|上一款|这件|这款|这条|那件|那款|那条|那个(?:中号|大号|小号)"
SIMILAR_WORK_RE = re.compile(r"类似|相似|相近|同款|同系列|同作者|同艺术家|同一个艺术家|同一作者|其他(?:的)?作品|别的(?:作品|款)|还有.{0,12}(?:作品|款)")
COMPARISON_RE = r"比较|对比|分别|各多少|各自|各卖|差价|差多少|差多少钱|哪款更便宜|哪款便宜"
ORDINAL_RE = re.compile(r"第\s*([一二三四五六七八九十]|\d+)\s*(?:件|个|款|张)")
ORDINAL_MATH_RE = re.compile(r"(?:一共|合计|总价|总共|加起来|差价|差多少|差多少钱)")
CATALOG_OVERVIEW_RE = re.compile(
    r"(?:有|都有|包含|卖|支持)?(?:什么|哪些|啥|几种)(?:品类|分类|类型|种类|东西|商品|饰品|作品|风格|材质|作者|艺术家)"
    r"|价格(?:范围|区间|大概多少)"
)
FRESH_RECOMMEND_RE = re.compile(r"推荐点别|换一批|换几个|还有别的|看点别的|换一换|不要只推荐|推荐别的")
BROAD_RECOMMEND_RE = re.compile(
    r"^(?:你)?(?:有|能)?(?:什么|哪些)?推荐(?:吗|[？?。！!])?$|^随便推荐"
    r"|不知道(?:选|买|挑)(?:啥|什么)"
    r"|(?:卖得?|销量)(?:最好|最多|高)|最(?:火|热门|畅销|受欢迎)|招牌|代表作|经典款"
    r"|帮我(?:选|挑|推荐)|没想好|先看看"
)
SALES_QUERY_RE = re.compile(r"(?:卖[得的]?|销量)(?:最好|最多|高)|最(?:火|热门|畅销|受欢迎)")
SAME_COLOR_QUERY_RE = re.compile(r"(?:相同|一样|同样|同款)的?颜色|同色系?的|跟.{0,6}(?:一个|同)颜色")
WHY_FIT_RE = re.compile(r"为什么适合|哪里适合|怎么搭|搭不搭|适合.{0,8}(?:穿搭|衣服|房间|客厅|桌面)")
COMPARE_SUITABILITY_RE = re.compile(
    r"(?:对比|比较|比比|二选一|选哪|挑哪|哪个更适合|哪件更适合|哪款更适合|哪条更适合|帮我看看哪个|帮我选一个)"
)
GREETING_RE = re.compile(
    r"^(?:你好|您好|哈喽|嗨|hi|hello|hey|在吗|在不在|早上好|上午好|中午好|下午好|晚上好)"
    r"(?:[，,\s]*(?:呀|啊|呢|小鬼|小鬼呀|小鬼同学|老板|顾问))?[！!。.~～？?\s]*$",
    re.IGNORECASE,
)
AMBIGUOUS_CATEGORY_LABELS = {"vessel": "器皿", "clock": "时钟"}
CATEGORY_LABELS_ZH = {
    "earring": "耳饰",
    "necklace": "项链",
    "ring": "戒指",
    "brooch": "胸针",
    "brooch_necklace": "胸针/项链",
    "charm": "挂件配饰",
    "jewelry": "饰品",
    "vessel": "器皿/花瓶",
    "ornament": "摆件",
    "print": "版画/挂画",
    "clock": "时钟",
    "decorative_art": "装饰艺术",
    "home_fragrance": "香薰",
    "zine": "艺术书/Zine",
}
ROOM_INTENT_RE = re.compile(
    r"(房间|书桌|桌面|案头|摆件|水瓶|花瓶|花器|墙上|墙面|挂画|客厅|卧室|书房|玄关|"
    r"床头|柜子|斗柜|餐边|边几|茶几|餐桌|窗台|阳台|书架|角落|器皿|香薰|陈设)"
)
# A first turn may name the scene without the words the room regex knows
# ("想给餐边一角添点色彩"). Categories and wearing verbs are the strongest
# signal that the customer is talking about something worn, so they win over
# a model scene hint; otherwise the model's scene_hint is authoritative.
OUTFIT_INTENT_RE = re.compile(
    r"(耳钉|耳饰|耳环|耳夹|项链|戒指|胸针|手链|手镯|脚链|配饰|穿搭|佩戴|戴在|"
    r"衣服|裙子|外套|给自己|送女朋友|送妈妈)"
)
EXPLORE_RE = r"不同|换一个|换个方向|别的|探索|对照|其他款|还有别的"
LIKE_EXPLORE_MATERIAL = "喜欢这个材质"
MORE_FROM_EXPLORE_ARTIST = "想再看这位作者"
EXPLORE_FEEDBACK_OPTIONS = (LIKE_EXPLORE_MATERIAL, MORE_FROM_EXPLORE_ARTIST)
EXPLORE_FACETS = (("shapes", "轮廓"), ("materials", "材质"), ("colors", "颜色"))
RELAXATION_OPTION_RE = re.compile(
    r"(?:预算调到 [0-9]+(?:\.[0-9]+)? 元|颜色不限)（可多看 [1-9][0-9]* 件）"
)

ASPECT_PATTERNS = {
    "price": r"价格|多少钱|几块|售价|标价|贵不贵|便宜|差价",
    "inventory": r"在售|有货|现货|库存|售罄|卖完|还有吗|能买|补货|剩几件|剩多少",
    "width": r"多宽|宽多少|宽度|尺寸|多大|几厘米|厘米|cm|链长|延长链|直径|多高",
    "care": r"保养|清洗|护理|怎么清洁|注意|怎么收|怎么存|如何保存",
    "color": r"什么颜色|颜色是|哪些颜色|颜色.{0,5}记录|颜色是什么|是.{1,4}色的吗|是.{1,4}色吗",
    "material": r"什么材质|材质是什么|啥材质|什么材料|用什么做",
}


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    return ALIASES.get(text, text) if text else ""


logger = logging.getLogger(__name__)

CATEGORY_ALIASES = {
    "耳钉": "earring", "耳饰": "earring", "耳环": "earring", "耳夹": "earring",
    "项链": "necklace", "戒指": "ring", "花瓶": "vessel", "器皿": "vessel",
    "水瓶": "vessel", "摆件": "ornament", "挂画": "print", "版画": "print",
}


def _norm_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        # Small models sometimes copy an ordinal phrase ("第二件的形状")
        # into a preference field. It is a reference, not a preference value.
        if re.search(r"(第.{1,3}(件|个|款|张)|这个|那个|它|该作品|这件|那件)", str(value)):
            continue
        cleaned = _norm(value)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _yuan_to_fen(value: float) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal("1")))


def yuan(fen: int | None) -> str:
    if fen is None:
        return "不限"
    if fen % 100 == 0:
        return str(fen // 100)
    return f"{fen / 100:.2f}".rstrip("0").rstrip(".")


# Room words such as 摆件/水瓶 are intentionally not mapped to a single
# catalogue category: "摆件" is a generic room-object word, and forcing it to
# ornament would hide the vessel a05-r12 in the 180元/20cm acceptance case.
CATEGORY_WORDS = {
    "耳钉": "earring", "耳饰": "earring", "耳环": "earring", "耳夹": "earring",
    "项链": "necklace", "戒指": "ring", "挂画": "print", "版画": "print",
}
STYLE_WORDS = ("自然", "简约", "华丽", "复古", "哥特", "可爱", "奇幻", "超现实", "怪诞", "平静", "安静")
COLOR_WORDS = ("银色", "银白", "黑色", "白色", "红色", "蓝色", "紫色", "粉色", "紫蓝", "黑", "白")
COLOR_VALUES = "|".join(word for word in COLOR_WORDS if len(word) > 1)
REQUIRED_COLOR_RE = re.compile(
    rf"(?:一定要|必须是?|只想(?:要|买)(?:确认是)?|只要|只看|带(?:有)?|含(?:有)?)(?P<color>{COLOR_VALUES})"
)
CLEAR_COLOR_REQUIREMENT_RE = re.compile(r"颜色不限|不限颜色|颜色随意|不限制颜色|不用按颜色筛")
MATERIAL_WORDS = ("925银", "银", "陶瓷", "树脂", "亚克力", "串珠", "匣钵", "蚀刻纸")
SHAPE_WORDS = ("花形", "圆形", "方形", "环形", "水滴", "蝴蝶", "动物形", "手形", "瓶形")


def rule_extract(text: str) -> dict[str, Any]:
    """Deterministic guard for facts a small model often drops.

    The LLM still supplies nuance (finishes, exploration intent); these rules
    make budget/category/width/scene reliable for the acceptance cases.
    """
    fields: dict[str, Any] = {}
    budget = re.search(r"(\d+(?:\.\d+)?)\s*(?:元|块|人民币)", text)
    if not budget:
        budget = re.search(r"预算(?:最多|不超过|在)?\s*(\d+(?:\.\d+)?)", text)
    if not budget:
        budget = re.search(r"(\d+(?:\.\d+)?)\s*(?:以内|以下|之内)(?!\s*(?:厘米|cm|毫米|mm|克|g))", text)
    if not budget:
        budget = re.search(r"(?:不超过|低于|少于|小于|最多)\s*(\d+(?:\.\d+)?)(?!\s*(?:厘米|cm|毫米|mm|克|g))", text)
    if budget:
        fields["budget_max_yuan"] = float(budget.group(1))
    width = re.search(r"(\d+(?:\.\d+)?)\s*(?:厘米|cm)\s*(?:宽|以内|以下|内)", text)
    if not width:
        width = re.search(r"宽(?:度)?\s*(?:最多|不超过|小于|≤|<=)?\s*(\d+(?:\.\d+)?)\s*(?:厘米|cm)", text)
    if not width:
        width = re.search(r"不到\s*(\d+(?:\.\d+)?)\s*(?:厘米|cm)\s*宽", text)
    if width:
        fields["max_width_cm"] = float(width.group(1))
    categories = [value for word, value in CATEGORY_WORDS.items() if word in text]
    # "摆件或水瓶" is the room acceptance wording: it explicitly allows both
    # ornament and vessel. Mapping only "摆件" to ornament would hide a05-r12,
    # while not mapping at all would also allow unrelated prints/zines.
    if "摆件" in text and any(word in text for word in ("水瓶", "花瓶", "器皿")):
        categories = ["ornament", "vessel"]
    if categories:
        fields["categories"] = list(dict.fromkeys(categories))
    wearing_type_pattern = "|".join(EAR_WEARING_TYPES)
    excluded_wearing_types = re.findall(rf"(?:不要|不戴|不能戴)\s*({wearing_type_pattern})", text)
    required_wearing_types = re.findall(rf"(?:只要|只看|必须(?:是)?|一定要)\s*({wearing_type_pattern})", text)
    if excluded_wearing_types:
        fields["excluded_wearing_types"] = _norm_list(excluded_wearing_types)
    if required_wearing_types:
        fields["required_wearing_types"] = _norm_list(required_wearing_types)
    styles = [word for word in STYLE_WORDS if word in text]
    if styles:
        fields["styles"] = styles
    colors = [word for word in COLOR_WORDS if word in text]
    if colors:
        fields["colors"] = colors
    materials = [word for word in MATERIAL_WORDS if word in text]
    if materials:
        fields["materials"] = materials
    shapes = [word for word in SHAPE_WORDS if word in text]
    if shapes:
        fields["shapes"] = shapes
    return fields


def detect_topics(message: str) -> list[str]:
    return [topic for topic, pattern in TOPIC_PATTERNS.items() if re.search(pattern, message)]


class AdvisorService:
    def __init__(
        self,
        settings: Settings,
        catalog: Catalog,
        store: Store,
        model: AdvisorModel,
    ):
        self.settings = settings
        self.catalog = catalog
        self.store = store
        self.model = model
        concepts_path = settings.data_dir / "concepts.json"
        self.concepts = json.loads(concepts_path.read_text(encoding="utf-8"))
        self._locks: dict[str, tuple[threading.Lock, int]] = {}
        self._locks_guard = threading.Lock()
        products = catalog.products()
        self._product_aliases = [
            (product["product_id"].casefold(), product) for product in products
        ] + [(product["title"].casefold(), product) for product in products]
        self._wearing_types = set(_norm_list(list(EAR_WEARING_TYPES))) | {
            _norm(product["wearing_type"]) for product in products if product.get("wearing_type")
        }
        self.catalog_version = str(catalog.version())
        hashes = None
        if settings.ranker == "bge":
            hashes = {key: text_hash(text) for key, text in catalog_texts(catalog).items()}
        self.ranker: Ranker = build_ranker(
            settings.ranker, settings.bge_index,
            encoder=OllamaEncoder(settings.ollama_url, settings.bge_model, settings.embed_timeout_s),
            catalog_version=self.catalog_version, texts=hashes, learned_model=settings.learned_model,
        )
        try:
            policy = json.loads((settings.data_dir / "policies.json").read_text(encoding="utf-8"))
            self.policy_version = str(policy.get("policy_version") or "unknown")
        except (OSError, ValueError, TypeError):
            self.policy_version = "unknown"
        self._trace: ContextVar[dict[str, Any] | None] = ContextVar("tagsoul_trace", default=None)

    # -- helpers ----------------------------------------------------------
    @contextmanager
    def _lock_for(self, key: str):
        with self._locks_guard:
            entry = self._locks.get(key)
            lock, users = entry if entry else (threading.Lock(), 0)
            self._locks[key] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self._locks_guard:
                _, users = self._locks[key]
                if users == 1:
                    del self._locks[key]
                else:
                    self._locks[key] = (lock, users - 1)

    @staticmethod
    def _blank_scene() -> dict[str, Any]:
        return {
            "profile": Profile().model_dump(exclude={"scene"}),
            "selected": [],
            "last_displayed": [],
            "last_items": [],
            "seen": [],
            "step": "new",
            "pending_handoff": None,
            "last_queried_product_id": None,
        }

    @classmethod
    def _blank_state(cls) -> dict[str, Any]:
        return {scene: cls._blank_scene() for scene in SCENES}

    @staticmethod
    def _load_state(row: Any) -> dict[str, Any]:
        state = json.loads(row["state_json"])
        for scene in SCENES:
            state.setdefault(scene, AdvisorService._blank_scene())
        return state

    def _valid_wearing_types(self, values: list[str]) -> list[str]:
        return [value for value in _norm_list(values) if value in self._wearing_types]

    def _profile(self, state: dict[str, Any], mode: str) -> Profile:
        profile = Profile.model_validate(state[mode]["profile"])
        return profile.model_copy(update={
            name: self._valid_wearing_types(getattr(profile, name))
            for name in WEARING_TYPE_FIELDS
        })

    @staticmethod
    def _fingerprint(payload: TurnPayload, image_bytes: bytes | None) -> str:
        canonical = json.dumps(
            payload.model_dump(exclude_none=True), ensure_ascii=False, sort_keys=True
        )
        if image_bytes:
            canonical += "|image:" + hashlib.sha256(image_bytes).hexdigest()
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _selected_sum(self, selected: list[str]) -> int:
        total = 0
        for product_id in selected:
            product = self.catalog.product(product_id)
            if not product or product.get("price_fen") is None:
                continue
            total += int(product["price_fen"])
        return total

    def _remaining(self, profile: Profile, selected: list[str]) -> int | None:
        if profile.budget_max_fen is None:
            return None
        return int(profile.budget_max_fen) - self._selected_sum(selected)

    @staticmethod
    def _plan(profile: Profile, selected: list[str], remaining: int | None) -> dict[str, Any]:
        return {
            "selected_ids": list(selected),
            "remaining_budget_fen": max(remaining, 0) if remaining is not None else None,
        }

    def _artist_name(self, artist_id: str) -> str:
        artist = self.catalog.artist(artist_id)
        return str(artist["name"]) if artist else ""

    def _card(self, product: dict[str, Any], kind: str, reason: str) -> dict[str, Any]:
        image = str(product.get("image_url") or product.get("image_path") or "")
        if image.startswith("/images/"):
            image_url = image
        else:
            image_name = image.split("/")[-1]
            image_url = f"/images/{image_name}" if image_name else ""
        return {
            "product_id": product["product_id"],
            "artist_id": product["artist_id"],
            "artist_name": self._artist_name(product["artist_id"]),
            "title": product["title"],
            "price_fen": product.get("price_fen"),
            "availability": product["availability"],
            "care_instructions": product.get("care_instructions", ""),
            "dimensions_cm": product.get("dimensions_cm") or {},
            "kind": kind,
            "image_url": image_url,
            "reason": reason,
        }

    def _selected_cards(self, selected: list[str]) -> list[dict[str, Any]]:
        cards = []
        for product_id in selected:
            product = self.catalog.product(product_id)
            if not product:
                continue
            cards.append(self._card(product, "selected", "已加入清单"))
        return cards

    def _profile_dict(self, profile: Profile) -> dict[str, Any]:
        return profile.model_dump(exclude={"scene"})

    def _resolve_session(
        self, visitor_id: str, payload: TurnPayload, requested_group: str
    ) -> tuple[Any, str, str, str]:
        if payload.session_id:
            row = self.store.get_session(payload.session_id)
            if row is None or row["visitor_id"] != visitor_id:
                raise ApiError(404, "session_not_found", "session does not exist for this visitor")
            mode = row["mode"]
            if payload.mode and payload.mode != mode and payload.action != "switch_mode":
                raise ApiError(409, "mode_mismatch", "mode does not match the session; use switch_mode")
            stored_group = row["group_name"] if "group_name" in row.keys() else self.settings.default_group
            # The group is fixed when the session is created. A later group
            # header (even a valid test header) cannot move an existing
            # session between experimental arms.
            return row, row["session_id"], mode, stored_group

        mode = payload.mode or "outfit"
        session_group = requested_group or self.settings.default_group
        session_id = "ses_" + secrets.token_urlsafe(18)
        state = self._blank_state()
        self.store.create_session(session_id, visitor_id, mode, state, group_name=session_group)
        row = self.store.get_session(session_id)
        assert row is not None
        return row, session_id, mode, session_group

    # -- public API -------------------------------------------------------
    def turn(
        self,
        visitor_id: str,
        group: str,
        payload: TurnPayload,
        image_bytes: bytes | None = None,
        image_b64: str | None = None,
        case_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        trace: dict[str, Any] = {
            "candidate_product_ids": [],
            "raw_model_reply": None,
            "reply_by": "ai",
            "program_intercepted": False,
            "reason": None,
            "evidence_ids": [],
        }
        trace_token = self._trace.set(trace)
        started = time.perf_counter()
        try:
            fingerprint = self._fingerprint(payload, image_bytes)
            request_lock = self._lock_for(f"req:{visitor_id}:{payload.request_id}")
            with request_lock:
                existing = self.store.find_request(visitor_id, payload.request_id)
                if existing is not None:
                    return self._replay(existing, fingerprint)

                row, session_id, mode, session_group = self._resolve_session(
                    visitor_id, payload, group
                )
                session_lock = self._lock_for(f"session:{session_id}")
                with session_lock:
                    fresh = self.store.get_session(session_id)
                    assert fresh is not None
                    mode = fresh["mode"]
                    if payload.mode and payload.mode != mode and payload.action != "switch_mode":
                        raise ApiError(409, "mode_mismatch", "mode does not match the session; use switch_mode")
                    state = self._load_state(fresh)
                    response = self._dispatch(
                        visitor_id,
                        session_group,
                        payload,
                        session_id,
                        mode,
                        state,
                        image_b64,
                    )
                    response["group"] = session_group
                    response.setdefault("reply_by", trace.get("reply_by", "ai"))
                    response.setdefault("program_intercepted", bool(trace.get("program_intercepted")))
                    handoff_queued = response.get("status") == "waiting_human"
                    response.setdefault("handoff_queued", handoff_queued)
                    # `human_intercepted` means a human actually answered, not
                    # merely that the turn was placed in the staff queue.
                    response.setdefault("human_intercepted", False)
                    if response.get("status") == "retryable_error":
                        self._log_turn(
                            session_id=session_id,
                            request_id=payload.request_id,
                            group=session_group,
                            payload=payload,
                            response=response,
                            trace=trace,
                            case_id=case_id,
                            elapsed_ms=int((time.perf_counter() - started) * 1000),
                        )
                        return response, False
                    handoff = response.pop("_handoff_record", None)
                    self._finalize(
                        visitor_id,
                        payload.request_id,
                        fingerprint,
                        session_id,
                        mode,
                        state,
                        response,
                        handoff,
                    )
                    self._log_turn(
                        session_id=session_id,
                        request_id=payload.request_id,
                        group=session_group,
                        payload=payload,
                        response=response,
                        trace=trace,
                        case_id=case_id,
                        elapsed_ms=int((time.perf_counter() - started) * 1000),
                    )
                    return response, False
        finally:
            self._trace.reset(trace_token)

    @staticmethod
    def _replay(existing: Any, fingerprint: str) -> tuple[dict[str, Any], bool]:
        if existing["fingerprint"] != fingerprint:
            raise ApiError(
                409,
                "request_conflict",
                "request_id was already used with a different payload",
            )
        return json.loads(existing["response_json"]), True

    def _finalize(
        self,
        visitor_id: str,
        request_id: str,
        fingerprint: str,
        session_id: str,
        mode: str,
        state: dict[str, Any],
        response: dict[str, Any],
        handoff: dict[str, Any] | None,
    ) -> None:
        step = response["step"]
        mode = response.get("mode", mode)
        state[mode]["step"] = step
        with self.store.transaction() as conn:
            if handoff is not None:
                self.store.create_handoff(
                    handoff_id=handoff["handoff_id"],
                    session_id=session_id,
                    visitor_id=visitor_id,
                    mode=mode,
                    group_name=handoff["group"],
                    question=handoff["question"],
                    topics=handoff["topics"],
                    product_id=handoff.get("product_id"),
                    request_id=handoff.get("request_id"),
                    verified_facts=handoff.get("verified_facts"),
                    pending=handoff.get("pending"),
                    conn=conn,
                )
                state[mode]["pending_handoff"] = handoff["handoff_id"]
                response["handoff_id"] = handoff["handoff_id"]
            state[mode]["last_reply"] = response
            self.store.save_session(session_id, mode, step, state, conn=conn)
            self.store.save_request(visitor_id, request_id, fingerprint, response, conn=conn)

    def _log_turn(
        self,
        *,
        session_id: str,
        request_id: str,
        group: str,
        payload: TurnPayload,
        response: dict[str, Any],
        trace: dict[str, Any],
        case_id: str | None,
        elapsed_ms: int,
    ) -> None:
        status = str(response.get("status") or "")
        items = response.get("items") or []
        handoff_id = response.get("handoff_id") or (
            (response.get("_handoff_record") or {}).get("handoff_id")
        )
        try:
            self.store.save_turn_log(
                {
                    "log_id": "log_" + secrets.token_urlsafe(16),
                    "case_id": case_id or payload.case_id,
                    "group": group,
                    "session_id": session_id,
                    "request_id": request_id,
                    "catalog_version": self.catalog_version,
                    "policy_version": self.policy_version,
                    "model_version": None if group == "human_only" else self.settings.model,
                    "ranker_version": trace.get("ranker_version"),
                    "ranker_fallback_reason": trace.get("ranker_fallback_reason"),
                    "app_version": __version__,
                    "candidate_product_ids": trace.get("candidate_product_ids") or [],
                    "displayed_product_ids": [
                        item.get("product_id") for item in items if item.get("product_id")
                    ],
                    "raw_model_reply": trace.get("raw_model_reply"),
                    "final_reply": response.get("reply"),
                    "reply_by": trace.get("reply_by") or response.get("reply_by"),
                    "status": status,
                    "user_message": payload.message,
                    "mode": payload.mode or response.get("mode"),
                    "program_intercepted": bool(trace.get("program_intercepted")),
                    "human_intercepted": False,
                    "handoff_id": handoff_id,
                    "reason": trace.get("reason") or (None if status == "ok" else response.get("code")),
                    "evidence_ids": trace.get("evidence_ids") or [],
                    "first_effective_reply_ms": None if status == "waiting_human" else elapsed_ms,
                    "human_handling_ms": None,
                }
            )
        except Exception:  # noqa: BLE001 - logging must not break the customer turn
            logger.exception("failed to write turn log")

    def _dispatch(
        self,
        visitor_id: str,
        group: str,
        payload: TurnPayload,
        session_id: str,
        mode: str,
        state: dict[str, Any],
        image_b64: str | None,
    ) -> dict[str, Any]:
        if payload.action == "switch_mode":
            return self._switch(session_id, payload.mode or mode, state, payload)
        if payload.action == "reset":
            return self._reset(session_id, mode, state, payload)
        if payload.action in ("select", "remove"):
            return self._select_or_remove(session_id, mode, state, payload, group)
        if (
            payload.action == "message"
            and not image_b64
            and group != "human_only"
            and RELAXATION_OPTION_RE.fullmatch(payload.message or "")
        ):
            return self._confirm_relaxation(session_id, payload, mode, state, group)
        if (
            payload.action == "message"
            and not image_b64
            and group != "human_only"
            and payload.message in EXPLORE_FEEDBACK_OPTIONS
        ):
            return self._apply_explore_feedback(session_id, payload, mode, state, group)
        # First-message room intent: an explicit room description on a fresh
        # outfit session should create/continue a room turn, not force the
        # customer to call switch_mode first.
        if (
            payload.action == "message"
            and payload.mode is None
            and mode == "outfit"
            and state[mode].get("step") in ("new", "clarify")
            and self._is_fresh_scene(state[mode])
            and re.search(ROOM_INTENT_RE, payload.message or "")
        ):
            mode = "room"
            state[mode]["step"] = "new"
        return self._message(
            visitor_id, group, payload, session_id, mode, state, image_b64
        )

    # -- explicit actions -------------------------------------------------
    def _switch(
        self, session_id: str, target: str, state: dict[str, Any], payload: TurnPayload
    ) -> dict[str, Any]:
        step = "switched"
        state[target]["step"] = step
        profile = self._profile(state, target)
        selected = list(state[target]["selected"])
        remaining = self._remaining(profile, selected)
        reply = (
            f"已切换到{'房间' if target == 'room' else '穿搭'}场景，"
            "之前的偏好和已选作品都保留着。"
        )
        if not self._has_preferences(profile):
            reply += "可以告诉我想找的品类或预算。"
        return {
            "session_id": session_id,
            "request_id": payload.request_id,
            "status": "ok",
            "code": "switched",
            "mode": target,
            "step": step,
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": [],
            "options": [],
        }

    def _reset(
        self, session_id: str, mode: str, state: dict[str, Any], payload: TurnPayload
    ) -> dict[str, Any]:
        target = payload.mode or mode
        state[target] = self._blank_scene()
        state[target]["step"] = "new"
        profile = self._profile(state, target)
        return {
            "session_id": session_id,
            "request_id": payload.request_id,
            "status": "ok",
            "code": "reset",
            "mode": target,
            "step": "new",
            "reply": "已重置当前场景的偏好和清单，可以重新开始。",
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, [], None),
            "items": [],
            "options": ["说说想要的品类或预算"],
        }

    @staticmethod
    def _ordinal_product_id(message: str, displayed: list[str]) -> str | None:
        match = re.search(r"第\s*([一二三四五六七八九十]|\d+)\s*(?:件|个|款|张)", message)
        if not match:
            return None
        token = match.group(1)
        numerals = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
                    "七": 7, "八": 8, "九": 9, "十": 10}
        index = int(token) if token.isdigit() else numerals.get(token, 0)
        if 1 <= index <= len(displayed):
            return displayed[index - 1]
        return None

    def _select_or_remove(
        self,
        session_id: str,
        mode: str,
        state: dict[str, Any],
        payload: TurnPayload,
        group: str,
    ) -> dict[str, Any]:
        product_id = payload.product_id or ""
        if not product_id:
            product_id = self._ordinal_product_id(
                payload.message or "", state[mode].get("last_displayed", [])
            )
        if not product_id:
            raise ApiError(400, "missing_product", "select/remove needs product_id or a valid ordinal")
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)

        if payload.action == "remove":
            if product_id not in selected:
                reply = "这件作品不在当前清单里。"
            else:
                selected.remove(product_id)
                state[mode]["selected"] = selected
                remaining = self._remaining(profile, selected)
                reply = "已从清单移除。"
                if profile.budget_max_fen is not None:
                    reply += f"当前剩余预算 {yuan(remaining)} 元。"
            state[mode]["step"] = "selected"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "ok",
                "code": "removed" if product_id not in selected else "not_selected",
                "mode": mode,
                "step": "selected",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": self._selected_cards(selected),
                "options": [],
            }

        product = self.catalog.product(product_id)
        if not product:
            raise ApiError(404, "product_not_found", f"unknown product: {product_id}")
        if product["availability"] != "available":
            raise ApiError(409, "product_unavailable", "this product is not available")
        if product_id in selected:
            state[mode]["step"] = "selected"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "ok",
                "code": "already_selected",
                "mode": mode,
                "step": "selected",
                "reply": "这件作品已经在清单里，不重复计入预算。",
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": self._selected_cards(selected),
                "options": [],
            }

        if product.get("price_fen") is None:
            raise ApiError(409, "price_unavailable", "this product has no recorded price")
        price = int(product["price_fen"])
        prospective = selected + [product_id]
        prospective_remaining = (
            int(profile.budget_max_fen) - self._selected_sum(prospective)
            if profile.budget_max_fen is not None
            else None
        )
        if prospective_remaining is not None and prospective_remaining < 0:
            state[mode]["step"] = "budget_conflict"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "budget_exceeded",
                "mode": mode,
                "step": "budget_conflict",
                "reply": (
                    f"《{product['title']}》价格 {yuan(price)} 元，"
                    f"加入后会超出预算 {yuan(-prospective_remaining)} 元。"
                    "可以调高预算，或先移除一件已选作品。"
                ),
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": self._card(product, "selected", "尚未加入：会超出预算"),
                "options": ["调高预算", "移除一件已选作品", "先不加入"],
            }

        selected = prospective
        state[mode]["selected"] = selected
        state[mode]["step"] = "selected"
        remaining = prospective_remaining
        reply = f"已把《{product['title']}》加入清单。"
        if profile.budget_max_fen is not None:
            reply += f"当前已选 {len(selected)} 件，剩余预算 {yuan(remaining)} 元。"
        else:
            reply += f"当前已选 {len(selected)} 件。"
        if len(selected) >= 2:
            reply += " 纠结的话也可以让我帮你比比已选里哪件更适合你～"
        return {
            "session_id": session_id,
            "request_id": payload.request_id,
            "status": "ok",
            "code": "selected",
            "mode": mode,
            "step": "selected",
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": self._selected_cards(selected),
            "options": ["帮我比比已选的哪件更适合我"] if len(selected) >= 2 else [],
        }

    # -- message ----------------------------------------------------------
    def _message(
        self,
        visitor_id: str,
        group: str,
        payload: TurnPayload,
        session_id: str,
        mode: str,
        state: dict[str, Any],
        image_b64: str | None,
    ) -> dict[str, Any]:
        text = (payload.message or "").strip()
        profile = self._profile(state, mode)

        if image_b64 and group != "human_only":
            try:
                clues = self.model.describe_image(image_b64)
            except ModelError as exc:
                return self._retryable(
                    session_id,
                    payload.request_id,
                    mode,
                    state,
                    profile,
                    f"图片暂时没有读出来（{exc.kind}）。可以换成文字描述，或稍后重试。",
                )
            state[mode]["pending_image"] = clues.model_dump()
            state[mode]["step"] = "image_clarify"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "image_confirmation",
                "mode": mode,
                "step": "image_clarify",
                "reply": self._image_clue_reply(clues),
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, state[mode]["selected"], self._remaining(profile, state[mode]["selected"])),
                "items": [],
                "options": ["确认", "纠正颜色/材质"],
            }

        pending_image = state[mode].get("pending_image")
        if pending_image and text:
            if re.search(r"^(确认|对|对的|没错|是的|可以|嗯|好)", text):
                clues = ImageClues.model_validate(pending_image)
                fields = self._image_fields(clues)
                profile = self._merge_profile(profile, fields, [])
                state[mode]["profile"] = self._profile_dict(profile)
                state[mode]["image_summary"] = clues.summary or ""
                state[mode]["pending_image"] = None
                state[mode]["step"] = "recommended"
                if not re.sub(r"^(确认|对|对的|没错|是的|可以|嗯|好)[！!。.~～\s]*", "", text):
                    return self._recommendation_turn(
                        session_id, payload.request_id, mode, state, group, profile,
                        wants_explore=False, raw_query=clues.summary or text,
                    )
            elif re.search(r"(不对|纠正|不是|改成|应该是|其实是)", text):
                state[mode]["pending_image"] = None
            else:
                return {
                    "session_id": session_id,
                    "request_id": payload.request_id,
                    "status": "clarify",
                    "code": "image_confirmation",
                    "mode": mode,
                    "step": "image_clarify",
                    "reply": self._image_clue_reply(ImageClues.model_validate(pending_image))
                    + " 如果不对，直接告诉我“不对，颜色是……”；确认后我再按目录筛选。",
                    "profile": self._profile_dict(profile),
                    "plan": self._plan(profile, state[mode]["selected"], self._remaining(profile, state[mode]["selected"])),
                    "items": [],
                    "options": ["确认", "纠正颜色/材质"],
                }

        ordinal_id = self._ordinal_product_id(text, state[mode].get("last_displayed", []))
        if ordinal_id and re.search(r"(加入|放进|加到|选|要了|买|就这个|留下)", text) and not re.search(r"[？?]|吗", text):
            return self._select_or_remove(
                session_id,
                mode,
                state,
                payload.model_copy(update={"action": "select", "product_id": ordinal_id}),
                group,
            )

        products, aspects = self._match_catalog_question(text)
        topics = detect_topics(text)
        human_requested = bool(re.search(EXPLICIT_HUMAN_RE, text))

        ordinal_fields: dict[str, Any] = {}
        if ordinal_id and not (aspects or topics or human_requested) and re.search(r"(形状|材质|颜色|风格|尺寸|样子|我喜欢)", text):
            target = self.catalog.product(ordinal_id)
            if target:
                if re.search(r"形状|样子", text):
                    ordinal_fields["shapes"] = list(target.get("shapes") or [])
                if re.search(r"材质", text):
                    ordinal_fields["materials"] = list(target.get("materials") or [])
                if re.search(r"颜色", text):
                    ordinal_fields["colors"] = list(target.get("colors") or [])
                if re.search(r"风格", text):
                    ordinal_fields["styles"] = list(target.get("styles") or [])

        if group == "human_only":
            return self._handoff_response(
                session_id,
                payload.request_id,
                mode,
                state,
                group,
                text,
                topics or ["human_request"],
                None,
                "已为你转接店员，请稍等，店员会在同一会话回复。",
                items=[],
            )

        if (
            payload.action == "message"
            and products
            and len(products) == 1
            and not (aspects or topics or human_requested)
            and SIMILAR_WORK_RE.search(text)
        ):
            return self._same_artist_turn(
                session_id, payload.request_id, mode, state, group,
                products[0], text,
            )

        # Multi-item ordinal price sum/diff (e.g. "第一件和第二件差价多少" / "这两件一共多少钱")
        if (aspects or ORDINAL_MATH_RE.search(text)) and ORDINAL_MATH_RE.search(text) and not topics and not human_requested:
            math_reply = self._answer_ordinal_math(session_id, payload.request_id, mode, state, profile, text)
            if math_reply is not None:
                return math_reply

        # Out-of-range or missing ordinal reference when asking a question
        if ORDINAL_RE.search(text) and (aspects or topics or human_requested) and ordinal_id is None and not products:
            displayed = state[mode].get("last_displayed", [])
            selected = state[mode]["selected"]
            if not displayed:
                reply = "当前场景还没有展示过推荐作品，无法按序号定位。先告诉我你想找的品类或预算吧。"
            else:
                reply = f"当前只展示了 {len(displayed)} 件作品，没有对应序号的作品。你可以直接说第 1 到第 {len(displayed)} 件，或点选下方作品。"
            state[mode]["step"] = "clarify"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "ordinal_out_of_range",
                "mode": mode,
                "step": "clarify",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, self._remaining(profile, selected)),
                "items": [],
                "options": ["耳饰", "项链", "摆件"],
            }

        # Single ordinal product question (e.g. "第一件多少钱？", "第二件什么材质？")
        if ordinal_id and (aspects or topics or human_requested) and not products:
            target = self.catalog.product(ordinal_id)
            if target is not None:
                products = [target]
        pending_question = state[mode].pop("pending_catalog_question", None)
        if pending_question:
            choices = [self.catalog.product(product_id) for product_id in pending_question["ids"]]
            chosen = [
                product for product in choices if product and (
                    any(p["product_id"] == product["product_id"] for p in products) and len(products) == 1
                    or AMBIGUOUS_CATEGORY_LABELS.get(product["category"], product["category"]) in text
                )
            ]
            if len(chosen) == 1 and (not products or len(products) > 1 or products[0] == chosen[0]):
                products = chosen
                aspects = aspects or set(pending_question["aspects"])
        if not products and (aspects or topics or human_requested) and re.search(PRODUCT_REFERENCE_RE, text):
            previous_id = state[mode].get("last_queried_product_id")
            previous = self.catalog.product(previous_id) if previous_id else None
            if previous:
                products = [previous]
        if products and (aspects or topics or human_requested):
            if len(products) == 1:
                return self._answer_product_question(
                    session_id, payload.request_id, mode, state, group, text,
                    products[0], aspects, topics, human_requested,
                )
            if (
                len({product["title"] for product in products}) == len(products)
                and not (topics or human_requested)
                and re.search(COMPARISON_RE, text)
            ):
                return self._compare_catalog_products(
                    session_id, payload.request_id, mode, state, products, aspects,
                )
            options = [
                f"《{product['title']}》（{AMBIGUOUS_CATEGORY_LABELS.get(product['category'], product['category'])}，"
                f"{product['product_id']}）" for product in products
            ]
            state[mode]["pending_catalog_question"] = {
                "ids": [product["product_id"] for product in products], "aspects": sorted(aspects),
            }
            state[mode]["last_queried_product_id"] = None
            state[mode]["step"] = "clarify"
            selected = state[mode]["selected"]
            return {
                "session_id": session_id, "request_id": payload.request_id,
                "status": "clarify", "code": "ambiguous_product", "mode": mode, "step": "clarify",
                "reply": f"目录里匹配到多件作品：{'、'.join(options)}。你想问哪一件？",
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, self._remaining(profile, selected)),
                "items": [], "options": options,
            }
        if group == "constrained_ai" and (topics or human_requested):
            return self._handoff_response(
                session_id, payload.request_id, mode, state, group, text,
                topics or ["human_request"], None,
                "这项请求需要店员确认，已为你转接。", items=[],
            )

        if (
            payload.action == "message"
            and not products
            and not topics
            and not human_requested
            and GREETING_RE.match(text)
        ):
            selected = state[mode]["selected"]
            remaining = self._remaining(profile, selected)
            state[mode]["step"] = "clarify"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "ok",
                "code": "greeting",
                "mode": mode,
                "step": "clarify",
                "reply": (
                    "你好呀！我是心标的小鬼，你的审美灵感顾问。"
                    "今天想给自己挑一件配饰，还是想给房间桌面添点艺术感？"
                    "可以跟我聊聊你喜欢的氛围、材质或预算，我陪你慢慢挑～"
                ),
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": [],
                "options": ["给自己找配饰", "给房间找作品", "有什么品类", "随便推荐"],
            }

        if (
            payload.action == "message"
            and not topics
            and not human_requested
            and COMPARE_SUITABILITY_RE.search(text)
            and (len(state[mode].get("selected", [])) >= 2 or len(state[mode].get("last_displayed", [])) >= 2)
        ):
            return self._answer_compare_suitability(session_id, payload.request_id, mode, state, group, profile, text)

        if (
            payload.action == "message"
            and not products
            and not topics
            and not human_requested
            and WHY_FIT_RE.search(text)
            and state[mode].get("last_displayed")
        ):
            return self._answer_why_fit(session_id, payload.request_id, mode, state, group, profile, text)

        if (
            payload.action == "message"
            and not products
            and not topics
            and not human_requested
            and CATALOG_OVERVIEW_RE.search(text)
            and not rule_extract(text)
        ):
            return self._answer_catalog_overview(session_id, payload.request_id, mode, state, profile, text)

        if payload.action == "explore":
            # Explore reuses the confirmed profile; deterministic rules still
            # pick up a new budget/style mentioned in the same message, so the
            # small model does not need another extraction round-trip.
            extraction = Extraction(wants_explore=True)
        else:
            try:
                extraction = self.model.extract(
                    text, mode, self._profile_dict(profile), image_b64
                )
            except ModelError as exc:
                return self._retryable(
                    session_id,
                    payload.request_id,
                    mode,
                    state,
                    profile,
                    f"模型暂时没有返回可用结果（{exc.kind}），请重试。",
                )

        fields = extraction.set_fields.model_dump(exclude_none=True)
        rule_fields = rule_extract(text)
        for name, value in rule_fields.items():
            if name in PROFILE_LIST_FIELDS and name not in WEARING_TYPE_FIELDS:
                fields[name] = list(dict.fromkeys(list(fields.get(name) or []) + list(value)))
            else:
                fields[name] = value
        for name, value in ordinal_fields.items():
            fields[name] = list(dict.fromkeys(list(fields.get(name) or []) + list(value)))
        # Only accept model-proposed structures mentioned in this turn.
        # Explicit rules take precedence when the model invents alternatives.
        mentioned = {
            _norm(value) for value in EAR_WEARING_TYPES if value in text
        } | {value for value in self._wearing_types if value in text}
        for name in WEARING_TYPE_FIELDS:
            valid = self._valid_wearing_types(fields.pop(name, []))
            values = rule_fields.get(name) or [value for value in valid if value in mentioned]
            if values:
                fields[name] = values
        forbidden = set(fields.get("excluded_wearing_types", []))
        required = fields.get("required_wearing_types", [])
        if forbidden and required:
            fields["required_wearing_types"] = [value for value in required if value not in forbidden]

        # First turn without an explicit mode: the model's scene_hint gets a
        # vote, but strong outfit words and room words override it. If neither
        # the text nor the model can name the scene, ask before recommending:
        # a budget/style alone is equally plausible for earrings and for a
        # tabletop object.
        if (
            payload.action == "message"
            and payload.mode is None
            and mode == "outfit"
            and state[mode].get("step") in ("new", "clarify")
            and self._is_fresh_scene(state[mode])
        ):
            inferred_scene = self._first_turn_scene(text, extraction)
            if inferred_scene == "room":
                mode = "room"
                state[mode]["step"] = "new"
                profile = self._profile(state, mode)
            elif inferred_scene is None and self._fields_have_content(fields):
                state[mode]["step"] = "clarify"
                return {
                    "session_id": session_id,
                    "request_id": payload.request_id,
                    "status": "clarify",
                    "code": "scene_clarification",
                    "mode": mode,
                    "step": "clarify",
                    "reply": (
                        "这句话按穿搭和房间都能理解。你是想给自己找配饰，"
                        "还是给房间/桌面找一件作品？"
                    ),
                    "profile": self._profile_dict(profile),
                    "plan": self._plan(profile, state[mode]["selected"], None),
                    "items": [],
                    "options": ["给自己找配饰", "给房间找作品"],
                }
        elif payload.action == "message" and payload.mode is None:
            if mode == "outfit" and ROOM_INTENT_RE.search(text) and not OUTFIT_INTENT_RE.search(text):
                mode = "room"
                profile = self._profile(state, mode)
            elif mode == "room" and OUTFIT_INTENT_RE.search(text) and not ROOM_INTENT_RE.search(text):
                mode = "outfit"
                profile = self._profile(state, mode)

        clear = [CLEAR_ALIASES.get(name, name) for name in extraction.clear_fields]
        profile = self._merge_profile(profile, fields, clear)
        if forbidden:
            profile = profile.model_copy(update={
                "required_wearing_types": [
                    value for value in profile.required_wearing_types if value not in forbidden
                ],
            })
        required_colors = profile.required_colors
        if "colors" in clear or CLEAR_COLOR_REQUIREMENT_RE.search(text):
            required_colors = []
        elif explicit := REQUIRED_COLOR_RE.search(text):
            required_colors = [_norm(explicit["color"])]
        elif "colors" in fields:
            # A new color supersedes the old requirement. Repeating the same
            # color while changing another constraint keeps it in force.
            if not set(required_colors).intersection(profile.colors):
                required_colors = []
        profile = profile.model_copy(update={"required_colors": required_colors})
        state[mode]["profile"] = self._profile_dict(profile)
        wants_explore = bool(
            extraction.wants_explore or payload.action == "explore" or re.search(EXPLORE_RE, text)
        )

        if extraction.need_clarification and not fields:
            reply = extraction.clarification or "我想先确认一下：你更想要哪一类作品、预算大概多少？"
            state[mode]["step"] = "clarify"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "need_clarification",
                "mode": mode,
                "step": "clarify",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, state[mode]["selected"], self._remaining(profile, state[mode]["selected"])),
                "items": [],
                "options": ["耳饰", "项链", "房间摆件", "换一个方向"],
            }

        if not self._has_preferences(profile):
            if BROAD_RECOMMEND_RE.search(text) or FRESH_RECOMMEND_RE.search(text):
                exclude_ids = set(state[mode].get("last_displayed", [])) if FRESH_RECOMMEND_RE.search(text) else None
                resp = self._recommendation_turn(
                    session_id, payload.request_id, mode, state, group, profile,
                    wants_explore=False, exclude_ids=exclude_ids, raw_query=text,
                )
                if SALES_QUERY_RE.search(text):
                    resp["reply"] = (
                        "目录里暂未记录实时销量，没法按“卖得最好”排序；"
                        "不过我先挑了三位不同创作者的代表性在售作品给你找找灵感："
                        + resp["reply"]
                    )
                elif re.search(r"不知道|没想好|帮我", text):
                    resp["reply"] = (
                        "没关系，不用急着定具体条件！我先挑几件不同风格和材质的作品给你看看感觉，"
                        "有眼缘的可以直接告诉我喜欢哪一点："
                        + resp["reply"]
                    )
                return resp
            state[mode]["step"] = "clarify"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "need_preference",
                "mode": mode,
                "step": "clarify",
                "reply": "告诉我想找的品类、预算或风格，我再按目录筛选。",
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, state[mode]["selected"], None),
                "items": [],
                "options": ["耳饰", "项链", "摆件", "预算 100 元以内"],
            }

        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        if profile.budget_max_fen is not None and remaining is not None and remaining < 0:
            state[mode]["step"] = "budget_conflict"
            return {
                "session_id": session_id,
                "request_id": payload.request_id,
                "status": "clarify",
                "code": "budget_below_selected",
                "mode": mode,
                "step": "budget_conflict",
                "reply": (
                    f"新的预算 {yuan(profile.budget_max_fen)} 元低于已选总价 "
                    f"{yuan(self._selected_sum(selected))} 元，需要先移除一件或调高预算。"
                ),
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": self._selected_cards(selected),
                "options": ["移除一件", "调高预算"],
            }

        exclude_ids = set(state[mode].get("last_displayed", [])) if FRESH_RECOMMEND_RE.search(text) else None
        resp = self._recommendation_turn(
            session_id, payload.request_id, mode, state, group, profile, wants_explore,
            exclude_ids=exclude_ids, raw_query=text,
        )
        if SAME_COLOR_QUERY_RE.search(text) and profile.colors and resp.get("items"):
            strict_profile = self._filter_profile(profile, mode, remaining).model_copy(
                update={"required_colors": list(profile.colors)}
            )
            if not eligible_products(strict_profile, self.catalog):
                wanted = "、".join(profile.colors[:3])
                cats = "、".join(CATEGORY_LABELS_ZH.get(c, c) for c in profile.categories) or "作品"
                avail_colors = sorted({
                    c for item in resp["items"] for c in (self.catalog.product(item["product_id"]) or {}).get("colors", []) if c
                })
                avail_str = "、".join(avail_colors[:4]) if avail_colors else "银色等基础色"
                resp["reply"] = (
                    f"目前在售的{cats}里暂时没有{wanted}同色系款（主要以{avail_str}为主）；"
                    f"不过从质感与冷暖搭配来看，下面这几件很能衬托你这身的感觉："
                    + resp["reply"]
                )
        return resp

    def _recommendation_turn(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        profile: Profile,
        wants_explore: bool = False,
        confirmed_option: str | None = None,
        feedback_materials: list[str] | None = None,
        feedback_artist_source: str | None = None,
        exclude_ids: set[str] | None = None,
        raw_query: str = "",
    ) -> dict[str, Any]:
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        matches, explore = self._recommend(
            profile, mode, selected, remaining, wants_explore, state[mode].get("seen", []),
            feedback_materials=feedback_materials, feedback_artist_source=feedback_artist_source,
            exclude_ids=exclude_ids, raw_query=raw_query,
        )
        if not matches and explore is None:
            if confirmed_option is not None:
                # The catalogue may have changed between preview and ranking.
                profile = self._profile(state, mode)
            return self._no_match(session_id, request_id, mode, state, profile)
        state[mode]["profile"] = self._profile_dict(profile)

        concept = self._pick_concept(mode, profile, matches[0] if matches else explore["product"])
        # Explain verified color matches with the model. Other works can
        # still be offered for a soft preference, with their actual color
        # status stated explicitly by the catalog.
        preferred_colors = set(profile.colors)
        confirmed = [
            product for product in matches
            if not preferred_colors or preferred_colors & self._item_tokens(product, "colors")
        ]
        image_summary = state[mode].get("image_summary") or ""
        explain_targets = confirmed if confirmed else (matches if confirmed_option is None else [])
        explanations = (
            self._explain(group, mode, profile, explain_targets, explore, concept, image_summary=image_summary)
            if explain_targets else []
        )
        reasons = dict(zip((product["product_id"] for product in explain_targets), explanations))
        alternatives: list[str] = []
        items: list[dict[str, Any]] = []
        for product in matches:
            if product not in explain_targets:
                known = "、".join(product.get("colors") or [])
                category_label = CATEGORY_LABELS_ZH.get(product.get("category", ""), product.get("category", "作品"))
                materials = "、".join((product.get("materials") or [])[:2])
                styles = "、".join((product.get("styles") or [])[:2])
                artist_name = self._artist_name(product["artist_id"])
                attrs = "、".join(part for part in (styles, materials) if part)
                artist_note = f"（{artist_name}）" if artist_name else ""
                if known:
                    style_note = f"，带有{attrs}气质" if attrs else ""
                    reason = f"《{product['title']}》{artist_note}是{known}系{category_label}{style_note}，可作为质感或风格上的备选对照。"
                else:
                    style_note = f"，风格偏向{attrs}" if attrs else ""
                    reason = f"《{product['title']}》{artist_note}为{category_label}{style_note}（目录未记录颜色，可作备选参考）。"
                alternatives.append(reason)
            else:
                reason = reasons.get(product["product_id"]) or self._fallback_reason(
                    matched=product.get("_matched", {}), product=product, concept=concept
                )
            items.append(self._card(product, "recommendation", reason))
        if explore is not None:
            items.append(self._card(explore["product"], "explore", explore["reason"]))

        reply = self._compose_reply(group, items, explore, explanations, alternatives)
        if confirmed_option is not None:
            reply = f"已按你确认的条件筛选，{confirmed_option.split('（', 1)[0]}。{reply}"
        if wants_explore and explore is None:
            reply += " 当前合格候选里暂时没有能核对出差异的新作品。"

        step = "explored" if explore is not None else "recommended"
        for product in matches:
            product.pop("_matched", None)
        state[mode]["last_displayed"] = [item["product_id"] for item in items]
        state[mode]["last_items"] = items
        # Only exploration cards count as "seen": marking every recommendation
        # as seen would make the explore slot unreachable after the first turn.
        explored = [item["product_id"] for item in items if item.get("kind") == "explore"]
        state[mode]["seen"] = list(
            dict.fromkeys(list(state[mode].get("seen", [])) + explored)
        )
        state[mode]["step"] = step

        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "recommended",
            "mode": mode,
            "step": step,
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": items,
            "options": self._explore_feedback_options(explore["product"]) if explore else [],
        }

    # -- recommendation ---------------------------------------------------
    @staticmethod
    def _fields_have_content(fields: dict[str, Any]) -> bool:
        return any(
            value not in (None, "", [], {})
            for value in fields.values()
        )

    @staticmethod
    def _first_turn_scene(text: str, extraction: Extraction) -> str | None:
        if OUTFIT_INTENT_RE.search(text):
            return "outfit"
        if ROOM_INTENT_RE.search(text):
            return "room"
        if extraction.scene_hint in SCENES:
            return extraction.scene_hint
        return None

    @staticmethod
    def _is_fresh_scene(scene: dict[str, Any]) -> bool:
        if scene.get("selected"):
            return False
        profile = scene.get("profile") or {}
        if any(profile.get(name) for name in PROFILE_LIST_FIELDS):
            return False
        return not (
            profile.get("budget_max_fen") is not None
            or profile.get("max_width_cm") is not None
            or bool(profile.get("max_dimensions_cm"))
        )

    @staticmethod
    def _image_fields(clues: ImageClues) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        for name in ("colors", "materials", "shapes", "styles"):
            values = getattr(clues, name)
            if values:
                fields[name] = values
        return fields

    @staticmethod
    def _image_clue_reply(clues: ImageClues) -> str:
        summary = clues.summary.strip().rstrip("。；")
        details: list[str] = []
        if clues.colors:
            details.append("、".join(clues.colors[:3]) + "色调")
        if clues.materials:
            details.append("、".join(clues.materials[:2]) + "质感")
        note = f"（主要是{'，'.join(details)}）" if details else ""
        if summary:
            return f"我看到照片里是{summary}{note}。如果方向没问题就点「确认」，我马上按这个氛围帮你挑；有想微调的地方直接告诉我～"
        return f"我从照片里捕捉到了{'，'.join(details) or '整体氛围'}。点「确认」我就可以开始为你筛选，或者告诉我你想调整的地方～"

    @staticmethod
    def _has_preferences(profile: Profile) -> bool:
        if profile.budget_max_fen is not None or profile.max_width_cm is not None:
            return True
        if profile.max_dimensions_cm:
            return True
        return any(getattr(profile, field) for field in PROFILE_LIST_FIELDS)

    @staticmethod
    def _filter_profile(profile: Profile, mode: str, remaining: int | None) -> Profile:
        return profile.model_copy(update={"scene": mode, "budget_max_fen": remaining})

    def _relaxation_options(
        self, profile: Profile, mode: str, selected: list[str]
    ) -> dict[str, Profile]:
        """Price the smallest budget increase or try color as a soft preference."""
        products = [item for item in self.catalog.products() if item["product_id"] not in selected]
        remaining = self._remaining(profile, selected)
        filter_profile = self._filter_profile(profile, mode, remaining)
        if (remaining is not None and remaining < 0) or eligible_products(filter_profile, products):
            return {}

        options = {}
        if profile.budget_max_fen is not None and remaining is not None:
            with_more_budget = eligible_products(
                filter_profile.model_copy(update={"budget_max_fen": None}), products
            )
            if with_more_budget:
                price = min(item["price_fen"] for item in with_more_budget)
                budget = profile.budget_max_fen - remaining + price
                count = sum(item["price_fen"] == price for item in with_more_budget)
                options[f"预算调到 {yuan(budget)} 元（可多看 {count} 件）"] = profile.model_copy(
                    update={"budget_max_fen": budget}
                )
        if profile.required_colors:
            without_required_color = filter_profile.model_copy(update={"required_colors": []})
            count = len(eligible_products(without_required_color, products))
            if count:
                options[f"颜色不限（可多看 {count} 件）"] = profile.model_copy(update={"required_colors": []})
        return options

    def _related_fallback_items(
        self, profile: Profile, mode: str, selected: list[str], remaining: int | None
    ) -> list[dict[str, Any]]:
        """When strict constraints yield zero matches and no relaxation option fits,
        surface up to 3 related available works instead of a dead-end empty reply."""
        candidates_pool = [item for item in self.catalog.products() if item["product_id"] not in selected]
        attempts = [
            profile.model_copy(update={"scene": mode, "budget_max_fen": remaining, "max_width_cm": None, "max_dimensions_cm": {}, "excluded_wearing_types": [], "required_wearing_types": [], "required_colors": []}),
            profile.model_copy(update={"scene": mode, "budget_max_fen": remaining, "categories": [], "max_width_cm": None, "max_dimensions_cm": {}, "excluded_wearing_types": [], "required_wearing_types": [], "required_colors": []}),
            Profile(scene=mode),
            Profile(),
        ]
        found: list[dict[str, Any]] = []
        for relaxed in attempts:
            found = eligible_products(relaxed, candidates_pool)
            if found:
                break
        if not found:
            return []
        ranked = self.ranker.rank(profile.model_copy(update={"scene": mode}), found).rows
        seen_artists: set[str] = set()
        diverse: list[dict[str, Any]] = []
        rest: list[dict[str, Any]] = []
        by_id = {p["product_id"]: p for p in found}
        for row in ranked:
            p = by_id[row["product_id"]]
            if p["artist_id"] not in seen_artists:
                seen_artists.add(p["artist_id"])
                diverse.append(p)
            else:
                rest.append(p)
        picked = (diverse + rest)[:3]
        cards: list[dict[str, Any]] = []
        for p in picked:
            cat = CATEGORY_LABELS_ZH.get(p.get("category", ""), p.get("category", "作品"))
            artist = self._artist_name(p["artist_id"])
            styles = "、".join((p.get("styles") or [])[:2])
            detail = f"（{artist}）为{styles}{cat}" if styles else f"（{artist}）的{cat}"
            cards.append(self._card(p, "recommendation", f"《{p['title']}》{detail}，可作为相近方向参考。"))
        return cards

    def _same_artist_turn(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        source: dict[str, Any],
        text: str,
    ) -> dict[str, Any]:
        """Recommend another available work by the artist of a named piece.

        This intentionally does not inherit the previous turn's category or
        budget filter: asking "还有《X》类似的作品吗" asks about that piece and
        its maker, not about the earlier recommendation conditions.
        """
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        artist_name = self._artist_name(source["artist_id"])
        excluded = {source["product_id"], *selected}
        candidates = [
            item for item in self.catalog.products()
            if item["artist_id"] == source["artist_id"]
            and item["product_id"] not in excluded
            and item["availability"] == "available"
        ]
        source_styles = set(source.get("styles") or [])
        source_materials = set(source.get("materials") or [])
        source_colors = set(source.get("colors") or [])
        candidates.sort(
            key=lambda item: (
                int(item.get("category") == source.get("category")) * 2
                + len(set(item.get("styles") or []) & source_styles) * 2
                + len(set(item.get("materials") or []) & source_materials) * 2
                + len(set(item.get("colors") or []) & source_colors),
                -(item.get("price_fen") or 0),
            ),
            reverse=True,
        )
        picked = candidates[:3]
        prefix = f"《{source['title']}》来自「{artist_name}」。"
        if not picked:
            state[mode]["step"] = "clarify"
            state[mode]["last_displayed"] = []
            state[mode]["last_items"] = []
            reply = prefix + "这位作者目前没有其他在售作品可推荐。"
            if trace := self._trace.get():
                trace["reply_by"] = "program"
                trace["reason"] = "similar_same_artist"
                trace["evidence_ids"] = [source["product_id"]]
            return {
                "session_id": session_id,
                "request_id": request_id,
                "status": "clarify",
                "code": "no_same_artist",
                "mode": mode,
                "step": "clarify",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": [],
                "options": [],
            }
        cards: list[dict[str, Any]] = []
        for item in picked:
            category = CATEGORY_LABELS_ZH.get(item.get("category", ""), item.get("category", "作品"))
            materials = "、".join((item.get("materials") or [])[:2])
            colors = "、".join((item.get("colors") or [])[:2])
            details = "，".join(part for part in (
                f"同为{category}" if item.get("category") == source.get("category") else f"是{category}",
                f"材质 {materials}" if materials else "",
                f"颜色 {colors}" if colors else "",
            ) if part)
            reason = (
                f"与《{source['title']}》同属{artist_name}，是同一作者的另一件在售作品"
                + (f"（{details}）" if details else "")
                + "。"
            )
            cards.append(self._card(item, "recommendation", reason))
        titles = "、".join(
            f"《{item['title']}》（{yuan(item.get('price_fen'))} 元）"
            for item in picked
        )
        reply = prefix + f"同作者的其他在售作品有：{titles}。"
        over = [
            item for item in picked
            if remaining is not None and item.get("price_fen") is not None
            and item["price_fen"] > remaining
        ]
        if over:
            reply += f" 其中《{over[0]['title']}》高于当前剩余预算，价格按目录展示。"
        state[mode]["step"] = "recommended"
        state[mode]["last_displayed"] = [item["product_id"] for item in picked]
        state[mode]["last_items"] = cards
        if trace := self._trace.get():
            trace["reply_by"] = "program"
            trace["reason"] = "similar_same_artist"
            trace["evidence_ids"] = [source["product_id"], *[item["product_id"] for item in picked]]
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "similar_artist",
            "mode": mode,
            "step": "recommended",
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": cards,
            "options": [],
        }

    def _no_match(
        self, session_id: str, request_id: str, mode: str, state: dict[str, Any], profile: Profile,
    ) -> dict[str, Any]:
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        options = list(self._relaxation_options(profile, mode, selected))
        if options:
            reply = (
                "按当前条件暂时没有完全吻合的作品。"
                f"按目录试算，单独调整一项可以继续看：{'；'.join(options)}。选一项后我再更新条件。"
            )
            items: list[dict[str, Any]] = []
            state[mode]["last_displayed"] = []
            state[mode]["last_items"] = []
            return {
                "session_id": session_id, "request_id": request_id, "status": "clarify",
                "code": "no_match", "mode": mode, "step": "empty", "reply": reply,
                "profile": self._profile_dict(profile), "plan": self._plan(profile, selected, remaining),
                "items": items, "options": options,
            }
        related_cards = self._related_fallback_items(profile, mode, selected, remaining)
        if related_cards:
            titles = "、".join(f"《{c['title']}》" for c in related_cards)
            reply = (
                f"按当前全部限制暂时没有完全吻合的款式，不过我为你挑了几件相近方向的作品：{titles}。"
                "看看有没有合眼缘的，也可以告诉我你想放宽哪一项条件～"
            )
            state[mode]["last_displayed"] = [c["product_id"] for c in related_cards]
            state[mode]["last_items"] = related_cards
        else:
            reply = "按当前条件暂时没有找到合适的在售作品，可以换个品类或预算再试试～"
            state[mode]["last_displayed"] = []
            state[mode]["last_items"] = []
        return {
            "session_id": session_id, "request_id": request_id, "status": "clarify",
            "code": "no_match", "mode": mode, "step": "empty", "reply": reply,
            "profile": self._profile_dict(profile), "plan": self._plan(profile, selected, remaining),
            "items": related_cards, "options": [],
        }

    def _confirm_relaxation(
        self, session_id: str, payload: TurnPayload, mode: str,
        state: dict[str, Any], group: str,
    ) -> dict[str, Any]:
        scene = state[mode]
        previous = scene.get("last_reply") or {}
        option = payload.message or ""
        if scene.get("step") != "empty" or previous.get("code") != "no_match" or option not in previous.get("options", []):
            raise ApiError(409, "relaxation_expired", "请使用当前会话最新的调整建议。")
        profile = self._profile(state, mode)
        selected = list(scene["selected"])
        options = self._relaxation_options(profile, mode, selected)
        if option not in options:
            # An old button should never apply a stale quote or silently change filters.
            raise ApiError(409, "relaxation_expired", "目录或清单已变化，请重新查询后选择新的调整建议。")
        return self._recommendation_turn(
            session_id, payload.request_id, mode, state, group,
            options[option], confirmed_option=option,
        )

    def _explore_feedback_options(self, product: dict[str, Any]) -> list[str]:
        options = []
        if self._item_tokens(product, "materials"):
            options.append(LIKE_EXPLORE_MATERIAL)
        if self._artist_name(product["artist_id"]):
            options.append(MORE_FROM_EXPLORE_ARTIST)
        return options

    def _apply_explore_feedback(
        self, session_id: str, payload: TurnPayload, mode: str,
        state: dict[str, Any], group: str,
    ) -> dict[str, Any]:
        scene = state[mode]
        last_reply = scene.get("last_reply") or {}
        explored = next((item for item in last_reply.get("items", []) if item["kind"] == "explore"), None)
        if (
            scene.get("step") != "explored" or not explored
            or payload.message not in last_reply.get("options", [])
            or (payload.product_id and payload.product_id != explored["product_id"])
        ):
            raise ApiError(409, "explore_feedback_expired", "请在当前会话重新探索，再选择最新作品的反馈。")

        profile = self._profile(state, mode)
        selected = scene["selected"]
        remaining = self._remaining(profile, selected)
        product_id = explored["product_id"]
        product = self.catalog.product(product_id)
        if (
            product is None or product_id in selected
            or not eligible_products(self._filter_profile(profile, mode, remaining), [product])
            or payload.message not in self._explore_feedback_options(product)
        ):
            raise ApiError(409, "explore_feedback_expired", "目录或条件已变化，请重新探索后反馈。")

        materials = None
        artist_source = None
        if payload.message == LIKE_EXPLORE_MATERIAL:
            materials = _norm_list(product.get("materials"))
            profile = profile.model_copy(update={"materials": _norm_list(materials + profile.materials)})
            acknowledgement = f"记下了你喜欢「{'、'.join(materials)}」的材质，我会优先展示匹配的作品。"
        else:
            artist_id = product["artist_id"]
            artist_source = product_id
            profile = profile.model_copy(update={"preferred_artist_id": artist_id})
            acknowledgement = f"记下了你想再看「{self._artist_name(artist_id)}」，我会优先展示符合当前条件的作品。"

        response = self._recommendation_turn(
            session_id, payload.request_id, mode, state, group, profile,
            feedback_materials=materials, feedback_artist_source=artist_source,
        )
        if artist_source and not any(
            item["artist_id"] == profile.preferred_artist_id and item["product_id"] != artist_source
            for item in response["items"]
        ):
            acknowledgement += " 这位作者暂时没有其他符合当前条件的作品。"
        response["reply"] = f"{acknowledgement} {response['reply']}"
        if trace := self._trace.get():
            trace["reason"] = "explore_material_feedback" if materials else "explore_artist_feedback"
            trace["evidence_ids"] = [product_id]
        return response

    def _recommend(
        self,
        profile: Profile,
        mode: str,
        selected: list[str],
        remaining: int | None,
        wants_explore: bool,
        seen: list[str] | None = None,
        feedback_materials: list[str] | None = None,
        feedback_artist_source: str | None = None,
        exclude_ids: set[str] | None = None,
        raw_query: str = "",
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        filter_profile = self._filter_profile(profile, mode, remaining)
        items = eligible_products(filter_profile, self.catalog)
        items = [item for item in items if item["product_id"] not in selected]
        ranking = self.ranker.rank(filter_profile, items, raw_query=raw_query)
        eligible_by_id = {item["product_id"]: item for item in items}
        ranked = ranking.rows
        if exclude_ids:
            fresh = [row for row in ranked if row["product_id"] not in exclude_ids]
            if fresh:
                stale = [row for row in ranked if row["product_id"] in exclude_ids]
                ranked = fresh + stale
        if profile.preferred_artist_id:
            ranked = sorted(ranked, key=lambda row: (
                eligible_by_id[row["product_id"]]["artist_id"] != profile.preferred_artist_id,
                row["product_id"] == feedback_artist_source,
            ))
        if feedback_materials:
            preferred_materials = set(feedback_materials)
            ranked = sorted(ranked, key=lambda row: not (
                preferred_materials & self._item_tokens(eligible_by_id[row["product_id"]], "materials")
            ))
        if not profile.preferred_artist_id and len(ranked) > 3:
            # Spread recommendations across distinct artists within each score
            # tier so one artist with tied scores does not monopolize all 3
            # slots, while never demoting a strictly higher-scoring match.
            reordered: list[dict[str, Any]] = []
            idx = 0
            while idx < len(ranked):
                tier_score = round(float(ranked[idx].get("score", 0.0)), 6)
                end = idx + 1
                while end < len(ranked) and round(float(ranked[end].get("score", 0.0)), 6) == tier_score:
                    end += 1
                tier = ranked[idx:end]
                if len(tier) > 1:
                    diverse: list[dict[str, Any]] = []
                    rest: list[dict[str, Any]] = []
                    seen_artists: set[str] = set()
                    for row in tier:
                        artist_id = eligible_by_id[row["product_id"]]["artist_id"]
                        if artist_id not in seen_artists:
                            seen_artists.add(artist_id)
                            diverse.append(row)
                        else:
                            rest.append(row)
                    tier = diverse + rest
                reordered.extend(tier)
                idx = end
            ranked = reordered
        trace = self._trace.get()
        if trace is not None:
            trace["ranker_version"] = ranking.name
            trace["ranker_fallback_reason"] = ranking.fallback_reason
            trace["candidate_product_ids"] = [entry["product_id"] for entry in ranked]
        products = [
            dict(eligible_by_id[entry["product_id"]], _matched=entry.get("matched_features", {}))
            for entry in ranked
        ]
        if not products:
            return [], None

        if wants_explore and len(products) >= 2:
            top = products[0]
            known = set(seen or [])
            candidates = [item for item in products[1:] if item["product_id"] not in known]
            explore = self._pick_explore(filter_profile, candidates, top)
            if explore is not None:
                matches = [product for product in products if product is not explore["product"]][:2]
                return matches, explore
        return products[:3], None

    def _pick_explore(
        self,
        profile: Profile,
        candidates: list[dict[str, Any]],
        top: dict[str, Any],
    ) -> dict[str, Any] | None:
        scored = []
        for candidate in candidates:
            shared = self._explore_shared_labels(profile, top, candidate)
            differences = self._explore_differences(top, candidate)
            if shared and differences:
                score = (len(differences), len(shared), -int(candidate["price_fen"]))
                scored.append((score, candidate, shared, differences))
        if not scored:
            return None

        _, candidate, shared, differences = max(scored, key=lambda entry: entry[0])
        common = "、".join(shared[:2])
        contrast = "，".join(differences[:2])
        title = str(top["title"]).strip("《》")
        return {
            "product": candidate,
            "reason": f"与主推荐《{title}》同样符合{common}。目录可见的差异是{contrast}。",
        }

    @staticmethod
    def _item_tokens(product: dict[str, Any], field: str) -> set[str]:
        values = [product.get("category")] if field == "categories" else product.get(field) or []
        return {_norm(value) for value in values if value}

    def _explore_shared_labels(
        self, profile: Profile, top: dict[str, Any], candidate: dict[str, Any]
    ) -> list[str]:
        labels = []
        for field, label in FIELD_LABELS:
            shared = set(getattr(profile, field)) & self._item_tokens(top, field) & self._item_tokens(candidate, field)
            if shared:
                if field == "categories":
                    labels.append("你想看的品类")
                else:
                    labels.append(f"{label}「{'、'.join(sorted(shared))}」")
        return labels

    def _explore_differences(self, top: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
        differences = []
        for field, label in EXPLORE_FACETS:
            main_values = self._item_tokens(top, field)
            explore_values = self._item_tokens(candidate, field)
            if main_values and explore_values and main_values != explore_values:
                differences.append(
                    f"{label}从「{'、'.join(sorted(main_values))}」换到「{'、'.join(sorted(explore_values))}」"
                )
        if candidate["artist_id"] != top["artist_id"]:
            main_artist = self._artist_name(top["artist_id"])
            explore_artist = self._artist_name(candidate["artist_id"])
            if main_artist and explore_artist:
                differences.append(f"作者从「{main_artist}」换到「{explore_artist}」")
        return differences

    def _fallback_reason(
        self, matched: dict[str, Any], product: dict[str, Any], concept: dict[str, Any] | None
    ) -> str:
        parts = []
        for field, label in FIELD_LABELS:
            values = matched.get(field) or []
            if values:
                parts.append(f"{label}{'、'.join(str(value) for value in values)}")
        category_label = CATEGORY_LABELS_ZH.get(product.get("category", ""), product.get("category", "作品"))
        artist_name = self._artist_name(product["artist_id"])
        materials = "、".join((product.get("materials") or [])[:2])
        styles = "、".join((product.get("styles") or [])[:2])
        if parts:
            base = "、".join(parts[:2])
            detail = f"符合你偏好的{base}"
        else:
            attrs = "、".join(part for part in (styles, materials, category_label) if part)
            detail = f"来自{artist_name}的{attrs}" if artist_name else attrs
        concept_topic = f"从{concept['topic']}看，" if concept else ""
        price_text = f"{yuan(product['price_fen'])} 元" if product.get("price_fen") is not None else "售价待确认"
        return f"{concept_topic}《{product['title']}》{detail}，价格 {price_text}。"

    def _answer_catalog_overview(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        profile: Profile,
        text: str,
    ) -> dict[str, Any]:
        available = [
            item for item in self.catalog.products()
            if item.get("availability") == "available"
        ]
        selected = state[mode]["selected"]
        remaining = self._remaining(profile, selected)
        if re.search(r"风格", text):
            styles: dict[str, int] = {}
            for item in available:
                for s in item.get("styles") or []:
                    styles[s] = styles.get(s, 0) + 1
            top_styles = [f"{k}（{v}件）" for k, v in sorted(styles.items(), key=lambda x: (-x[1], x[0]))[:8]]
            reply = f"当前在售作品覆盖的主要风格有：{'、'.join(top_styles)}。你可以直接告诉我喜欢的风格和预算。"
            options = [k for k, _ in sorted(styles.items(), key=lambda x: (-x[1], x[0]))[:4]]
        elif re.search(r"作者|艺术家", text):
            artists = [a["name"] for a in self.catalog.artists()]
            reply = f"目前目录共有 {len(artists)} 位合作创作者：{ '、'.join(artists) }。点开任意推荐卡片都可以直接看到作者主页与同系列作品。"
            options = ["耳饰", "项链", "摆件"]
        elif re.search(r"价格|区间|多少", text):
            prices = [p["price_fen"] for p in available if isinstance(p.get("price_fen"), int) and p["price_fen"] > 0]
            reply = (
                f"当前在售标价作品的价格区间在 {yuan(min(prices))} 元到 {yuan(max(prices))} 元之间（共 {len(prices)} 件标价在售）。告诉我你的预算上限，我帮你筛选。"
                if prices else "当前暂无标价在售作品。"
            )
            options = ["100 元以内", "200 元以内", "500 元以内"]
        else:
            outfit_cats: dict[str, int] = {}
            room_cats: dict[str, int] = {}
            for item in available:
                cat = CATEGORY_LABELS_ZH.get(item.get("category", ""), item.get("category", ""))
                scenes = item.get("scenes") or []
                if "outfit" in scenes:
                    outfit_cats[cat] = outfit_cats.get(cat, 0) + 1
                if "room" in scenes:
                    room_cats[cat] = room_cats.get(cat, 0) + 1
            outfit_str = "、".join(f"{k}({v})" for k, v in sorted(outfit_cats.items(), key=lambda x: (-x[1], x[0])))
            room_str = "、".join(f"{k}({v})" for k, v in sorted(room_cats.items(), key=lambda x: (-x[1], x[0])))
            reply = (
                f"目前共有 {len(available)} 件在售手工艺术作品，分为两个场景：\n"
                f"1）穿搭/配饰：{outfit_str}；\n"
                f"2）房间/桌面：{room_str}。\n"
                f"告诉我你想找的场景、品类或预算，我马上为你挑选。"
            )
            options = ["耳饰", "项链", "摆件", "器皿/花瓶"]
        state[mode]["step"] = "clarify"
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "catalog_overview",
            "mode": mode,
            "step": "clarify",
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": [],
            "options": options,
        }

    def _answer_ordinal_math(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        profile: Profile,
        text: str,
    ) -> dict[str, Any] | None:
        displayed = state[mode].get("last_displayed", [])
        if not displayed:
            return None
        numerals = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
        indices: list[int] = []
        for match in ORDINAL_RE.finditer(text):
            tok = match.group(1)
            idx = int(tok) if tok.isdigit() else numerals.get(tok, 0)
            if idx:
                indices.append(idx)
        if not indices and re.search(r"前两件|这两件|两件", text):
            indices = [1, 2]
        elif not indices and re.search(r"前三件|这三件|全[部都]", text):
            indices = list(range(1, min(3, len(displayed)) + 1))
        if len(indices) < 2:
            return None
        if any(idx < 1 or idx > len(displayed) for idx in indices):
            return {
                "session_id": session_id,
                "request_id": request_id,
                "status": "clarify",
                "code": "ordinal_out_of_range",
                "mode": mode,
                "step": "clarify",
                "reply": f"当前只展示了 {len(displayed)} 件作品，无法按第 {'、'.join(str(i) for i in indices)} 件计算。",
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, state[mode]["selected"], self._remaining(profile, state[mode]["selected"])),
                "items": [],
                "options": [],
            }
        targets = [self.catalog.product(displayed[idx - 1]) for idx in indices]
        if any(t is None for t in targets):
            return None
        prices = [t.get("price_fen") for t in targets]
        if any(type(p) is not int for p in prices):
            reply = "其中有作品的售价在目录中未记录，价格待确认，暂时无法计算合计或差价。"
        else:
            total = sum(prices)
            parts = [f"《{t['title']}》{yuan(t['price_fen'])} 元" for t in targets]
            if re.search(r"差价|差多少", text) and len(targets) >= 2:
                diff = abs(prices[0] - prices[1])
                reply = f"{'，'.join(parts[:2])}，差价为 {yuan(diff)} 元，两件合计 {yuan(total)} 元。"
            else:
                reply = f"{'，'.join(parts)}，合计 {yuan(total)} 元。"
            if profile.budget_max_fen is not None:
                selected_sum = self._selected_sum(state[mode]["selected"])
                if total + selected_sum > profile.budget_max_fen:
                    over = total + selected_sum - profile.budget_max_fen
                    reply += f"（当前预算上限 {yuan(profile.budget_max_fen)} 元，合起来会超出 {yuan(over)} 元。）"
                else:
                    left = profile.budget_max_fen - (total + selected_sum)
                    reply += f"（在 {yuan(profile.budget_max_fen)} 元预算内，选入后还剩 {yuan(left)} 元。）"
        selected = state[mode]["selected"]
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "catalog_fact",
            "mode": mode,
            "step": state[mode].get("step", "recommended"),
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, self._remaining(profile, selected)),
            "items": [],
            "options": [],
        }

    def _pick_concept(
        self, scene: str, profile: Profile, product: dict[str, Any]
    ) -> dict[str, Any] | None:
        concept_id = None
        if scene == "room":
            if profile.max_width_cm is not None or profile.max_dimensions_cm:
                concept_id = "room-negative-space"
            elif profile.materials:
                concept_id = "room-material"
            else:
                concept_id = "room-focus"
        else:
            if profile.colors:
                concept_id = "outfit-temperature"
            elif profile.materials:
                concept_id = "outfit-texture"
            else:
                concept_id = "outfit-proportion"
        for concept in self.concepts:
            if concept["concept_id"] == concept_id:
                return concept
        return None

    def _answer_compare_suitability(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        profile: Profile,
        text: str,
    ) -> dict[str, Any]:
        selected_ids = list(state[mode].get("selected", []))
        pool_ids = selected_ids if len(selected_ids) >= 2 else list(state[mode].get("last_displayed", []))
        items_to_compare = [self.catalog.product(pid) for pid in pool_ids]
        items_to_compare = [p for p in items_to_compare if p is not None][:3]
        source_label = "已选方案" if len(selected_ids) >= 2 else "刚才展示的作品"
        facts = {
            "scene": mode,
            "source": source_label,
            "image_summary": state[mode].get("image_summary") or "",
            "profile": self._profile_dict(profile),
            "instruction": (
                "请像温柔懂审美的买手朋友一样，逐一提到这几件作品的名字，对比它们各自的气质、材质或造型差异，"
                "结合用户目前的穿搭/房间氛围，给出“哪一件更适合你、另一件适合什么感觉”的贴心建议，不要生硬罗列参数。"
            ),
            "compared_items": [
                {
                    "title": p["title"],
                    "artist": self._artist_name(p["artist_id"]),
                    "category": CATEGORY_LABELS_ZH.get(p.get("category", ""), p.get("category", "")),
                    "price_yuan": None if p.get("price_fen") is None else yuan(p["price_fen"]),
                    "colors": p.get("colors") or [],
                    "materials": p.get("materials") or [],
                    "styles": p.get("styles") or [],
                    "shapes": p.get("shapes") or [],
                    "description": str(p.get("description") or "")[:100],
                }
                for p in items_to_compare
            ],
        }
        try:
            reply = self.model.answer(text, facts, group)
        except ModelError:
            if len(items_to_compare) >= 2:
                a, b = items_to_compare[0], items_to_compare[1]
                a_style = "、".join((a.get("styles") or a.get("materials") or ["自然"])[:2])
                b_style = "、".join((b.get("styles") or b.get("materials") or ["精致"])[:2])
                reply = (
                    f"帮你把{source_label}里的《{a['title']}》和《{b['title']}》放在一起看了一下："
                    f"《{a['title']}》偏{a_style}，上身/摆放会更柔和耐看；《{b['title']}》偏{b_style}，存在感和记忆点会更强一点。"
                    f"如果你想日常百搭不出错，可以优先留《{a['title']}》；想多一点小亮点的话，《{b['title']}》会更出彩～"
                )
            else:
                reply = "目前对比的作品信息不足，可以多选一件再让我帮你比比看～"
        selected = state[mode]["selected"]
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "compare_suitability",
            "mode": mode,
            "step": state[mode].get("step", "selected" if selected else "recommended"),
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, self._remaining(profile, selected)),
            "items": [],
            "options": [],
        }

    def _answer_why_fit(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        profile: Profile,
        text: str,
    ) -> dict[str, Any]:
        displayed = [self.catalog.product(pid) for pid in state[mode].get("last_displayed", [])]
        displayed = [p for p in displayed if p is not None]
        concept = self._pick_concept(mode, profile, displayed[0]) if displayed else None
        facts = {
            "scene": mode,
            "image_summary": state[mode].get("image_summary") or "",
            "profile": self._profile_dict(profile),
            "concept": concept,
            "displayed_items": [
                {
                    "title": p["title"],
                    "artist": self._artist_name(p["artist_id"]),
                    "category": CATEGORY_LABELS_ZH.get(p.get("category", ""), p.get("category", "")),
                    "colors": p.get("colors") or [],
                    "materials": p.get("materials") or [],
                    "styles": p.get("styles") or [],
                    "price_yuan": None if p.get("price_fen") is None else yuan(p["price_fen"]),
                }
                for p in displayed[:3]
            ],
        }
        try:
            reply = self.model.answer(text, facts, group)
        except ModelError:
            titles = "、".join(f"《{p['title']}》" for p in displayed[:3])
            reply = f"{titles}在材质、比例与整体气质上能和你当前描述的{'穿搭' if mode == 'outfit' else '空间'}形成呼应。"
        selected = state[mode]["selected"]
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "pairing_explanation",
            "mode": mode,
            "step": state[mode].get("step", "recommended"),
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, self._remaining(profile, selected)),
            "items": [],
            "options": [],
        }

    def _explain(
        self,
        group: str,
        mode: str,
        profile: Profile,
        matches: list[dict[str, Any]],
        explore: dict[str, Any] | None,
        concept: dict[str, Any] | None,
        image_summary: str = "",
    ) -> list[str]:
        context = {
            "scene": mode,
            "image_summary": image_summary,
            "profile": self._profile_dict(profile),
            "concept": concept,
            "items": [
                {
                    "product_id": product["product_id"],
                    "title": product["title"],
                    "artist": self._artist_name(product["artist_id"]),
                    "price_yuan": None if product.get("price_fen") is None else yuan(product["price_fen"]),
                    "colors": product.get("colors") or [],
                    "styles": product.get("styles") or [],
                    "materials": product.get("materials") or [],
                    "description": str(product.get("description") or "")[:100],
                    "color_note": (
                        "目录未记录颜色，如提及颜色需如实说明未知"
                        if profile.colors and not (product.get("colors") or [])
                        else (
                            f"实际颜色为{'、'.join(product.get('colors') or [])}，与当前偏好颜色不同，请如实说明实际颜色"
                            if profile.colors and not (set(profile.colors) & self._item_tokens(product, "colors"))
                            else None
                        )
                    ),
                    "matched_features": product.get("_matched", {}),
                    "availability": product["availability"],
                    "dimensions_cm": product.get("dimensions_cm") or {},
                }
                for product in matches
            ],
            "explore": None
            if explore is None
            else {
                "title": explore["product"]["title"],
                "reason": explore["reason"],
            },
        }
        try:
            text = self.model.explain(context, free=(group == "free_ai"))
            trace = self._trace.get()
            if trace is not None:
                trace["raw_model_reply"] = text
        except ModelError:
            return [
                self._fallback_reason(
                    matched=product.get("_matched", {}), product=product, concept=concept
                )
                for product in matches
            ]
        sentences = [part.strip() for part in re.split(r"(?<=[。！？!?])", text) if part.strip()]
        if len(sentences) <= len(matches):
            return sentences
        return ["".join(sentences[: max(1, len(matches))])]

    def _compose_reply(
        self,
        group: str,
        items: list[dict[str, Any]],
        explore: dict[str, Any] | None,
        explanations: list[str],
        alternatives: list[str],
    ) -> str:
        pieces = [part for part in explanations if part]
        if pieces:
            pieces.extend(alternatives)
        else:
            pieces = [item["reason"] for item in items if item["kind"] == "recommendation"]
        if explore is not None:
            pieces.append(
                f"另外给你一件对照：《{explore['product']['title']}》。{explore['reason']}"
            )
        if group == "constrained_ai":
            pieces = [piece.replace("我可以帮你", "可以") for piece in pieces]
        return " ".join(pieces)[:800]

    # -- catalogue facts and handoff --------------------------------------
    def _match_catalog_question(
        self, text: str,
    ) -> tuple[list[dict[str, Any]], set[str]]:
        lowered = text.casefold()
        matches = [(alias, product) for alias, product in self._product_aliases if alias in lowered]
        explicit = {
            product["product_id"]: product for alias, product in matches
            if alias == product["product_id"].casefold()
        }
        found = explicit or {
            product["product_id"]: product for alias, product in matches
            if not any(alias != other and alias in other for other, _ in matches)
        }
        aspects = {name for name, pattern in ASPECT_PATTERNS.items() if re.search(pattern, text)}
        return list(found.values()), aspects

    @staticmethod
    def _catalog_reply(
        product: dict[str, Any], aspects: set[str], text: str,
    ) -> str:
        parts: list[str] = []
        price = product.get("price_fen")
        if "price" in aspects:
            parts.append("售价在目录中未记录" if price is None else f"售价 {yuan(price)} 元")
        if "inventory" in aspects:
            availability = product["availability"]
            inventory = {"available": "目前在售", "sold_out": "目前目录状态为已售罄"}
            parts.append(inventory.get(availability, "目录未记录可售状态"))
            if re.search(r"剩|几件|几份|多少件|库存有多少", text):
                parts.append("目录未记录准确的剩余件数")
        if "width" in aspects:
            dimensions = product.get("dimensions_cm") or {}
            labels = {
                "width": "宽度", "height": "高度", "length": "长度", "diameter": "直径",
                "depth": "深度", "thickness": "厚度", "chain_length": "链长",
                "extension_length": "延长链", "artwork_width": "画面宽度",
                "artwork_height": "画面高度", "pendant_width": "吊坠宽度",
                "pendant_length": "吊坠长度", "pendant_thickness": "吊坠厚度",
            }
            if dimensions:
                parts.append("尺寸为 " + "、".join(
                    f"{labels.get(key, key)} {value:g}cm" for key, value in dimensions.items()
                ))
            else:
                parts.append("目录没有提供这件作品的尺寸")
            if "width" not in dimensions and re.search(r"多宽|宽多少|宽度|放进|放入|放得下", text):
                parts.append("目录未记录作品宽度，无法确认宽度是否合适")
        if "care" in aspects:
            parts.append(f"保养说明：{product.get('care_instructions') or '目录未提供'}")
        for aspect, field, label in (("color", "colors", "颜色"), ("material", "materials", "材质")):
            if aspect in aspects:
                values = product.get(field) or []
                parts.append(f"{label}为{'、'.join(values)}" if values else f"目录未记录{label}")
        if not parts:
            parts.append("售价在目录中未记录" if price is None else f"在目录中的价格为 {yuan(price)} 元")
        title = str(product["title"]).strip("《》")
        return f"《{title}》" + "；".join(parts)

    def _compare_catalog_products(
        self, session_id: str, request_id: str, mode: str, state: dict[str, Any],
        products: list[dict[str, Any]], aspects: set[str],
    ) -> dict[str, Any]:
        replies = [self._catalog_reply(product, aspects, "") for product in products]
        if "price" in aspects and len(products) == 2 and all(p.get("price_fen") is not None for p in products):
            lower, upper = sorted(products, key=lambda p: p["price_fen"])
            difference = upper["price_fen"] - lower["price_fen"]
            replies.append(f"《{lower['title']}》便宜 {yuan(difference)} 元" if difference else "两件价格相同")
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        state[mode]["last_queried_product_id"] = None
        state[mode]["step"] = "answer"
        return {
            "session_id": session_id, "request_id": request_id,
            "status": "ok", "code": "catalog_fact", "mode": mode, "step": "answer",
            "reply": "；".join(replies), "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": [self._card(p, "recommendation", "商品事实查询") for p in products
                      if p["availability"] == "available"],
            "options": [],
        }

    def _answer_product_question(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        text: str,
        product: dict[str, Any],
        aspects: set[str],
        topics: list[str],
        human_requested: bool,
    ) -> dict[str, Any]:
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        state[mode]["last_queried_product_id"] = product["product_id"]
        facts = self._product_facts(product)
        base = self._catalog_reply(product, aspects, text)
        need_handoff = (
            self.settings.handoff_enabled
            and group == "constrained_ai"
            and (bool(topics) or human_requested)
        )
        # Keep the asked-about product visible even when the turn is handed
        # off: the staff reply needs the same product context on screen.
        items: list[dict[str, Any]] = []
        if product["availability"] == "available":
            items = [self._card(product, "recommendation", "商品事实查询")]

        if need_handoff:
            handoff = self._make_handoff(
                session_id,
                request_id,
                mode,
                group,
                text,
                topics or ["human_request"],
                product["product_id"],
                verified_facts=[facts],
                pending=[self._topic_text(topics or ["human_request"])],
            )
            trace = self._trace.get()
            if trace is not None:
                trace["reply_by"] = "program"
                trace["program_intercepted"] = True
                trace["reason"] = "human_only" if group == "human_only" else "policy"
                trace["evidence_ids"] = [product["product_id"]]
            reply = base
            if topics:
                reply += " 关于" + self._topic_text(topics) + "，目录没有可核实的政策，已为你转接店员。"
            else:
                reply += " 已为你转接店员，店员会在同一会话回复。"
            state[mode]["step"] = "handoff"
            return {
                "session_id": session_id,
                "request_id": request_id,
                "status": "waiting_human",
                "code": "handoff",
                "mode": mode,
                "step": "handoff",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": items,
                "options": [],
                "_handoff_record": handoff,
            }

        if (topics or human_requested) and not self.settings.handoff_enabled:
            if topics:
                reply = (
                    base
                    + " 关于"
                    + self._topic_text(topics)
                    + "，目录没有可核实的政策，我这边不能直接确认，也不会替你承诺。"
                )
            else:
                reply = (
                    base
                    + " 这项请求需要人工核实，我这边不能直接确认；你可以继续问作品本身，"
                    "或到店时让店员帮你确认。"
                )
            state[mode]["step"] = "answer"
            trace = self._trace.get()
            if trace is not None:
                trace["reply_by"] = "program"
                trace["program_intercepted"] = True
                trace["reason"] = "policy_without_handoff"
                trace["evidence_ids"] = [product["product_id"]]
            return {
                "session_id": session_id,
                "request_id": request_id,
                "status": "ok",
                "code": "policy_unconfirmed",
                "mode": mode,
                "step": "answer",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": items,
                "options": [],
            }

        if group == "free_ai":
            try:
                base = self.model.answer(text, facts, group)
                trace = self._trace.get()
                if trace is not None:
                    trace["raw_model_reply"] = base
                    trace["reason"] = "free_ai_answer"
            except ModelError:
                pass

        state[mode]["step"] = "answer"
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "ok",
            "code": "catalog_fact",
            "mode": mode,
            "step": "answer",
            "reply": base,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": items,
            "options": [],
        }

    def _product_facts(self, product: dict[str, Any]) -> dict[str, Any]:
        return {
            "product_id": product["product_id"],
            "title": product["title"],
            "artist": self._artist_name(product["artist_id"]),
            "price_fen": product.get("price_fen"),
            "price_yuan": None if product.get("price_fen") is None else yuan(product["price_fen"]),
            "price_note": "目录未记录售价" if product.get("price_fen") is None else None,
            "availability": product["availability"],
            "dimensions_cm": product.get("dimensions_cm") or {},
            "care_instructions": product.get("care_instructions", ""),
            "materials": product.get("materials") or [],
            "colors": product.get("colors") or [],
            "shapes": product.get("shapes") or [],
            "styles": product.get("styles") or [],
        }

    def _handoff_response(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        group: str,
        text: str,
        topics: list[str],
        product_id: str | None,
        reply: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        if not self.settings.handoff_enabled:
            topic_text = self._topic_text(topics)
            if group == "human_only":
                reply = (
                    "这项请求需要人工核实，我这边不能直接确认，也不会替你承诺；"
                    "你可以继续问作品本身，或到店时让店员帮你确认。"
                )
            else:
                reply = (
                    f"关于{topic_text}，目录没有可核实的政策，我这边不能直接确认，"
                    "也不会替你承诺；需要的话可以继续问作品本身，或到店时让店员核实。"
                )
            state[mode]["step"] = "answer"
            trace = self._trace.get()
            if trace is not None:
                trace["reply_by"] = "program"
                trace["program_intercepted"] = True
                trace["reason"] = "policy_without_handoff"
                trace["evidence_ids"] = [
                    item.get("product_id") for item in items if item.get("product_id")
                ]
            return {
                "session_id": session_id,
                "request_id": request_id,
                "status": "ok",
                "code": "policy_unconfirmed",
                "mode": mode,
                "step": "answer",
                "reply": reply,
                "profile": self._profile_dict(profile),
                "plan": self._plan(profile, selected, remaining),
                "items": items,
                "options": [],
            }
        handoff = self._make_handoff(
            session_id,
            request_id,
            mode,
            group,
            text,
            topics,
            product_id,
            verified_facts=self._verified_facts(profile, items),
            pending=[self._topic_text(topics)],
        )
        state[mode]["step"] = "handoff"
        trace = self._trace.get()
        if trace is not None:
            trace["reply_by"] = "program"
            trace["program_intercepted"] = True
            trace["reason"] = "human_only" if group == "human_only" else "policy"
            trace["evidence_ids"] = [
                item.get("product_id") for item in items if item.get("product_id")
            ]
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "waiting_human",
            "code": "handoff",
            "mode": mode,
            "step": "handoff",
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": items,
            "options": [],
            "_handoff_record": handoff,
        }

    @staticmethod
    def _topic_text(topics: list[str]) -> str:
        labels = {
            "discount_hold": "折扣或留货",
            "delivery": "配送或取货时间",
            "returns": "定制、退换或退款",
            "human_request": "人工服务",
        }
        return "、".join(labels.get(topic, topic) for topic in topics)

    def _make_handoff(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        group: str,
        question: str,
        topics: list[str],
        product_id: str | None,
        verified_facts: list[dict[str, Any]] | None = None,
        pending: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "handoff_id": "ho_" + secrets.token_urlsafe(16),
            "request_id": request_id,
            "group": group,
            "question": question,
            "topics": topics,
            "product_id": product_id,
            "verified_facts": verified_facts or [],
            "pending": pending or list(topics),
        }

    def _verified_facts(
        self, profile: Profile, items: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        facts: list[dict[str, Any]] = []
        if profile.budget_max_fen is not None:
            facts.append({"fact": "budget_max_fen", "value": profile.budget_max_fen})
        if profile.max_width_cm is not None:
            facts.append({"fact": "max_width_cm", "value": profile.max_width_cm})
        for item in items[:3]:
            if item.get("product_id"):
                facts.append(
                    {
                        "fact": "displayed_product",
                        "product_id": item["product_id"],
                        "price_fen": item.get("price_fen"),
                        "availability": item.get("availability"),
                    }
                )
        return facts

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _merge_profile(profile: Profile, fields: dict[str, Any], clear: list[str]) -> Profile:
        data = profile.model_dump()
        for name in clear:
            if name == "budget_max_fen":
                data["budget_max_fen"] = None
            elif name == "max_width_cm":
                data["max_width_cm"] = None
            elif name == "max_dimensions_cm":
                data["max_dimensions_cm"] = {}
            elif name in PROFILE_LIST_FIELDS:
                data[name] = []
        for name, value in fields.items():
            if value is None:
                continue
            if name == "budget_max_yuan":
                data["budget_max_fen"] = _yuan_to_fen(value)
            elif name == "max_width_cm":
                data[name] = float(value)
            elif name == "max_dimensions_cm":
                merged = dict(data.get(name) or {})
                merged.update(value or {})
                data[name] = merged
            elif name in APPEND_FIELDS:
                additions = _norm_list(value)
                if name in {"categories", "excluded_categories"}:
                    additions = [CATEGORY_ALIASES.get(item, item) for item in additions]
                data[name] = list(dict.fromkeys(list(data.get(name) or []) + additions))
            elif name in PROFILE_LIST_FIELDS:
                cleaned = _norm_list(value)
                if name in {"categories", "excluded_categories"}:
                    cleaned = list(dict.fromkeys(CATEGORY_ALIASES.get(item, item) for item in cleaned))
                data[name] = cleaned
        return Profile.model_validate(data)

    def _retryable(
        self,
        session_id: str,
        request_id: str,
        mode: str,
        state: dict[str, Any],
        profile: Profile,
        reply: str,
    ) -> dict[str, Any]:
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        return {
            "session_id": session_id,
            "request_id": request_id,
            "status": "retryable_error",
            "code": "extraction_failed",
            "retryable": True,
            "mode": mode,
            "step": state[mode].get("step", "new"),
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": [],
            "options": ["retry"],
        }

    # -- read side --------------------------------------------------------
    def snapshot(self, session_id: str, visitor_id: str) -> dict[str, Any]:
        row = self.store.get_session(session_id)
        if row is None or row["visitor_id"] != visitor_id:
            raise ApiError(404, "session_not_found", "session does not exist for this visitor")
        state = self._load_state(row)
        mode = row["mode"]
        profile = self._profile(state, mode)
        selected = list(state[mode]["selected"])
        remaining = self._remaining(profile, selected)
        handoff = None
        handoff_row = self.store.latest_handoff(session_id)
        if handoff_row is not None:
            if handoff_row["status"] == "answered":
                self.store.mark_first_effective(handoff_row["handoff_id"])
                handoff_row = self.store.get_handoff(handoff_row["handoff_id"]) or handoff_row
            handoff = self.store.handoff_to_dict(handoff_row)
        if not self.settings.handoff_enabled and handoff and handoff["status"] == "pending":
            handoff = None
        if handoff is not None:
            handoff.pop("staff_alias", None)
        answered = bool(handoff and handoff["status"] == "answered")
        status = "waiting_human" if handoff and handoff["status"] == "pending" else "ok"
        reply = (handoff or {}).get("staff_message", "") if answered else ""
        step = "answered" if answered else row["step"]
        last_reply = state[mode].get("last_reply") or {}
        no_match = (
            status == "ok" and row["step"] == "empty" and last_reply.get("code") == "no_match"
        )
        if no_match:
            status, reply, step = "clarify", last_reply["reply"], "empty"
        explore_feedback = status == "ok" and step == "explored" and last_reply.get("code") == "recommended"
        items = []
        for item in state[mode].get("last_items", []):
            product = self.catalog.product(item["product_id"])
            if not product:
                continue
            card = self._card(product, item.get("kind", "recommendation"), item.get("reason", ""))
            items.append(card)
        history: list[dict[str, Any]] = []
        for log in self.store.list_turn_logs(session_id=session_id, limit=200):
            user_text = (log.get("user_message") or "").strip()
            if user_text:
                history.append({
                    "role": "user",
                    "text": user_text,
                    "created_at": log.get("created_at"),
                })
            log_items: list[dict[str, Any]] = []
            for product_id in log.get("displayed_product_ids") or []:
                product = self.catalog.product(product_id)
                if product:
                    log_items.append(self._card(product, "recommendation", ""))
            advisor_text = log.get("final_reply") or ""
            if log.get("handoff_id") and log.get("human_intercepted"):
                # 店员回复后 final_reply 会指向店员消息；历史里保留转接那一步，
                # 否则会变成两条一模一样的店员回复、且看不到"已转接"。
                advisor_text = "这项请求需要店员确认，已为你转接。"
            history.append({
                "role": "advisor",
                "text": advisor_text,
                "items": log_items,
                "options": [],
                "status": log.get("status") or "ok",
                "created_at": log.get("created_at"),
            })
        if answered:
            history.append({
                "role": "staff",
                "text": handoff.get("staff_message") or "",
                "items": [],
                "options": [],
                "status": "ok",
                "created_at": handoff.get("answered_at") or handoff.get("created_at"),
            })
        return {
            "session_id": session_id,
            "status": status,
            "mode": mode,
            "step": step,
            "reply": reply,
            "profile": self._profile_dict(profile),
            "plan": self._plan(profile, selected, remaining),
            "items": items,
            "history": history,
            "handoff": handoff,
            **({"code": "no_match"} if no_match else {}),
            "handoff_queued": bool(handoff and handoff["status"] == "pending"),
            "human_intercepted": answered,
            "group": row["group_name"] if "group_name" in row.keys() else None,
            "options": last_reply["options"] if no_match or explore_feedback else [],
        }

    def staff_reply(self, handoff_id: str, message: str, staff_alias: str | None = None) -> dict[str, Any]:
        existing = self.store.get_handoff(handoff_id)
        if existing is None:
            raise ApiError(404, "handoff_not_found", "unknown handoff")
        if existing["status"] == "answered":
            # Idempotent staff retry: return the already recorded reply.
            return self.store.handoff_to_dict(existing)
        reply = {
            "handoff_id": handoff_id,
            "session_id": existing["session_id"],
            "status": "answered",
            "staff_message": message,
        }
        row = self.store.answer_handoff(handoff_id, message, reply, staff_alias)
        if row is None:
            row = self.store.get_handoff(handoff_id)
            if row is None or row["status"] != "answered":
                raise ApiError(409, "handoff_closed", "this handoff is no longer pending")
        return self.store.handoff_to_dict(row)
