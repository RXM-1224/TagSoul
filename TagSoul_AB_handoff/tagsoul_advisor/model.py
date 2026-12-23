"""LLM access for the advisor.

The service only depends on the small ``AdvisorModel`` protocol, so tests can
use a deterministic fake and the 5090 host can use Ollama.
"""
from __future__ import annotations

import json
from typing import Any, Protocol

import httpx

from .config import ollama_trust_env
from .models import Extraction, ImageClues, extraction_schema

EXTRACT_SYSTEM = """你是 TagSoul 手工饰品店的偏好抽取器。只输出一个 JSON 对象，字段严格遵循给定 schema。
输出结构（必须遵守）：
- 顶层必须同时包含 set_fields、clear_fields、wants_explore、need_clarification 四个字段。
- 抽取到的偏好只能放在 set_fields 对象里；没有可抽取的偏好时写 "set_fields": {}，不要省略。
- clear_fields 是数组，没有要清除的字段时写 []。
规则：
- 只抽取用户明确说出的偏好，不要猜测或补全。
- 金额单位为人民币元，写入 budget_max_yuan（例如“120 元”写 120，“一百二”写 120）。
- 用户明确说出的品类必须写入 categories，只能使用这些英文值：earring（耳钉/耳饰/耳环）、necklace（项链）、ring（戒指）、vessel（花瓶/器皿/水瓶）、ornament（摆件）、print（挂画/版画）。
- 只有用户明确给出厘米数时才写 max_width_cm 或 max_dimensions_cm。
- 只有语义明确时才写 scene_hint：耳饰、项链、戒指、穿搭、佩戴类写 outfit；摆件、花瓶、器皿、挂画、房间布置写 room。
- 如果一句话既能理解为穿搭也能理解为房间（例如只说了预算、颜色、风格），scene_hint 写 null，并令 need_clarification=true，clarification 里只问“给自己找配饰还是给房间找作品”。
- 用户明确排除的品类/材质/佩戴方式放入 excluded_categories / excluded_materials / excluded_wearing_types。
- 仅当用户具体指定佩戴结构时填写 required_wearing_types 或 excluded_wearing_types，例如“耳针”“耳钩”“耳夹”。“佩戴”“穿搭”“项链”只表示用法、场景或品类。
- 用户说“不要耳针”时 excluded_wearing_types 填“耳针”，required_wearing_types 不要填。
- 用户想看不同方向、换一个、探索一下时 wants_explore=true。
- 信息不足或存在冲突、需要用户确认时 need_clarification=true，并在 clarification 里只问一个简短问题。
- 没有提到的字段不要输出，或输出 null；不要输出 JSON 以外的任何文字。"""

EXPLAIN_SYSTEM = """你是 TagSoul 的手工饰品导购解释器。根据输入中的商品事实、命中偏好和概念卡，写 1-2 句自然、具体的中文解释。
硬性规则：
- 只能使用输入里给出的事实，不得编造或推测价格、库存、折扣、物流、定制、退换、作者经历。
- 不得新增候选商品，不得修改价格或库存状态。
- 不要逐条罗列参数，要说明这件作品为什么适合当前需求。
- 必须用概念卡里的一个具体观察（比例、冷暖、留白、材质呼应等）解释，但不要照抄概念名。
- 不要编造用户没有提供的衣橱颜色、房间风格或使用场景；搭配建议只能来自概念卡。
- 只输出解释文本，不要标题、JSON 或 Markdown。"""

IMAGE_SYSTEM = """你是 TagSoul 的图片线索读取器。只看图片里可见的内容，不猜测品牌、价格、库存或作者。
只输出一个 JSON 对象，字段为 summary、colors、materials、shapes、styles。
- summary：一句中文描述可见的品类、颜色、材质感、轮廓。
- colors / materials / shapes / styles：只填图片中确实可见的有限线索，每项一个短词；看不清就留空数组。
- 不要输出 JSON 以外的文字。"""

FREE_REPLY_SYSTEM = """你是 TagSoul 的手工饰品导购。可以自由组织中文回答，但涉及价格和库存时必须使用输入 facts 中的事实。
不确定的信息可以说明“需要确认”，不要编造具体承诺。只输出回答文本。"""


class ModelError(RuntimeError):
    """Raised when the LLM is unavailable or returns unusable output."""

    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


class AdvisorModel(Protocol):
    name: str
    calls: int

    def extract(
        self,
        text: str,
        mode: str,
        profile: dict[str, Any],
        image_b64: str | None = None,
    ) -> Extraction: ...

    def describe_image(self, image_b64: str) -> ImageClues: ...

    def explain(self, context: dict[str, Any], free: bool = False) -> str: ...

    def answer(self, message: str, facts: dict[str, Any], group: str) -> str: ...


class OllamaModel:
    """Thin client for Ollama's native ``/api/chat`` endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        extract_timeout_s: float = 60.0,
        explain_timeout_s: float = 40.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.name = model
        self.extract_timeout_s = extract_timeout_s
        self.explain_timeout_s = explain_timeout_s
        self.calls = 0

    # -- low level ---------------------------------------------------------
    def _chat(
        self,
        messages: list[dict[str, Any]],
        *,
        timeout: float,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        num_predict: int = 800,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.name,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": num_predict},
        }
        if json_schema is not None:
            payload["format"] = json_schema
        self.calls += 1
        try:
            with httpx.Client(timeout=timeout, trust_env=ollama_trust_env(self.base_url)) as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise ModelError("timeout", f"Ollama timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise ModelError("http", f"Ollama request failed: {exc}") from exc
        if response.status_code != 200:
            raise ModelError("http", f"Ollama HTTP {response.status_code}: {response.text[:300]}")
        try:
            body = response.json()
            content = body["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ModelError("protocol", f"unexpected Ollama response: {response.text[:300]}") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelError("empty", "Ollama returned empty content")
        return content.strip()

    # -- public API --------------------------------------------------------
    def extract(
        self,
        text: str,
        mode: str,
        profile: dict[str, Any],
        image_b64: str | None = None,
    ) -> Extraction:
        user: dict[str, Any] = {
            "role": "user",
            "content": (
                f"当前场景: {mode}\n"
                f"已确认偏好: {json.dumps(profile, ensure_ascii=False)}\n"
                f"用户消息: {text}"
            ),
        }
        if image_b64:
            user["images"] = [image_b64]
        content = self._chat(
            [{"role": "system", "content": EXTRACT_SYSTEM}, user],
            timeout=self.extract_timeout_s,
            json_schema=extraction_schema(),
            temperature=0.0,
            num_predict=700,
        )
        try:
            return Extraction.model_validate_json(content)
        except ValueError as exc:
            raise ModelError("invalid_json", f"extraction schema mismatch: {exc}") from exc

    def describe_image(self, image_b64: str) -> ImageClues:
        content = self._chat(
            [
                {"role": "system", "content": IMAGE_SYSTEM},
                {
                    "role": "user",
                    "content": "请读取这张图片里可见的线索。",
                    "images": [image_b64],
                },
            ],
            timeout=self.extract_timeout_s,
            json_schema=ImageClues.model_json_schema(),
            temperature=0.0,
            num_predict=300,
        )
        try:
            return ImageClues.model_validate_json(content)
        except ValueError as exc:
            raise ModelError("invalid_json", f"image clue schema mismatch: {exc}") from exc

    def explain(self, context: dict[str, Any], free: bool = False) -> str:
        system = FREE_REPLY_SYSTEM if free else EXPLAIN_SYSTEM
        content = self._chat(
            [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": "请根据以下事实写解释：\n"
                    + json.dumps(context, ensure_ascii=False),
                },
            ],
            timeout=self.explain_timeout_s,
            temperature=0.6 if free else 0.3,
            num_predict=400,
        )
        return _clean_text(content)

    def answer(self, message: str, facts: dict[str, Any], group: str) -> str:
        system = FREE_REPLY_SYSTEM if group == "free_ai" else EXPLAIN_SYSTEM
        content = self._chat(
            [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": "用户问题: "
                    + message
                    + "\n可用事实:\n"
                    + json.dumps(facts, ensure_ascii=False),
                },
            ],
            timeout=self.explain_timeout_s,
            temperature=0.5,
            num_predict=400,
        )
        return _clean_text(content)


def _clean_text(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] in "\"“'" and text[-1] in "\"”'":
        text = text[1:-1].strip()
    return text[:600]
