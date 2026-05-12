"""
LLM 语义提取 + 硬校验层。
"""
import json
from anthropic import Anthropic
from config import (
    AVAILABLE_FONTS, AVAILABLE_ICONS, VALID_POSITIONS,
    LLM_MODEL_DEFAULT, LLM_MODEL_FALLBACK, LLM_TEMPERATURE, LLM_MAX_TOKENS,
)

_client = Anthropic()


def extract(customer_remark: str, product_type: str) -> dict:
    """
    用 LLM 从客户备注中提取结构化排版参数。
    """
    prompt = f"""从客户备注中提取排版需求，仅返回 JSON，不要其他文字。

可用字体: {AVAILABLE_FONTS}
可用素材: {AVAILABLE_ICONS}
产品类型: {product_type}

客户备注: {customer_remark}

JSON 格式:
{{"text":"要刻的文字(没有则空字符串)","font":"字体名","icon":"素材名或null",
 "position":"middle|bottom|top-left|...","size":"small|medium|large","confidence":0.0-1.0}}"""

    resp = _client.messages.create(
        model=LLM_MODEL_DEFAULT,
        max_tokens=LLM_MAX_TOKENS,
        temperature=LLM_TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = resp.content[0].text.strip()
    # 去掉可能的 markdown 包裹
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("\n```", 1)[0]
    return json.loads(raw)


def extract_with_fallback(remark: str, product_type: str) -> dict:
    """默认模型解析，低置信度自动升级到强模型。"""
    result = extract(remark, product_type)
    if result.get("confidence", 1.0) < 0.7:
        result = _retry_with_sonnet(remark, product_type)
    return result


def _retry_with_sonnet(remark: str, product_type: str) -> dict:
    """降级到 Sonnet 重新解析。"""
    prompt = f"""这条客户备注理解难度较高，请仔细分辨。

可用字体: {AVAILABLE_FONTS}
可用素材: {AVAILABLE_ICONS}
产品类型: {product_type}

客户备注: {remark}

JSON: {{"text":"...","font":"...","icon":"...或null","position":"...","size":"...","confidence":0.0-1.0}}"""

    resp = _client.messages.create(
        model=LLM_MODEL_FALLBACK,
        max_tokens=LLM_MAX_TOKENS,
        temperature=0.05,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = resp.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("\n```", 1)[0]
    return json.loads(raw)


def validate(layout: dict, product_config: dict) -> dict:
    """
    硬校验：LLM 输出必须在有限集合内。
    不在 → 用兜底值 + 打压置信度。
    """
    if layout.get("font") not in AVAILABLE_FONTS:
        layout["font"] = AVAILABLE_FONTS[0]
        layout["confidence"] = min(layout.get("confidence", 0.5), 0.3)

    if layout.get("icon") and layout["icon"] not in AVAILABLE_ICONS:
        layout["icon"] = None
        layout["confidence"] = min(layout.get("confidence", 0.5), 0.3)

    if layout.get("position") not in VALID_POSITIONS:
        layout["position"] = "middle"
        layout["confidence"] = min(layout.get("confidence", 0.5), 0.3)

    max_chars = product_config.get("max_text_chars", 20)
    if len(layout.get("text", "")) > max_chars:
        layout["size"] = "small"
        layout["confidence"] = min(layout.get("confidence", 0.5), 0.5)

    return layout
