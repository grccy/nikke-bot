"""
DeepSeek Vision API 兜底识别模块
仅在 PaddleOCR 本地识别结果不可靠时调用
"""
import json
import re
import base64
from pathlib import Path
from openai import AsyncOpenAI

from .paddle_ocr import is_result_reliable

# ------------------------------------------------------------
# 兜底提示词（精简版，节省 tokens）
# ------------------------------------------------------------
FALLBACK_PROMPT = """你是 NIKKE T10 装备词条识别器。提取截图中的随机属性词条，返回纯 JSON。

字段:
- equip_name: 部位(攻击头/防御衣/体力手/攻击脚)
- manufacturer: 制造商(朝圣者/极乐净土/米西利斯/泰特拉)
- equip_level: 强化等级(0-5的数字)
- affix1_name/affix1_value/affix1_quality: 第一条词条
- affix2_name/affix2_value/affix2_quality: 第二条词条
- affix3_name/affix3_value/affix3_quality: 第三条词条

词条属性名只能是: 攻击力/防御力/体力/暴击率/暴击伤害/蓄力速度/蓄力伤害/装弹速度/最大装弹数/命中率/元素伤害加成
value 是纯数字(去掉%)。quality 是 金/紫/蓝。
只有随机属性词条，不要固定属性。看不清的填 null。

示例:
{"equip_name":"攻击头","manufacturer":"朝圣者","equip_level":5,"affix1_name":"攻击力","affix1_value":15.6,"affix1_quality":"金","affix2_name":"暴击伤害","affix2_value":24.3,"affix2_quality":"紫","affix3_name":"蓄力速度","affix3_value":8.1,"affix3_quality":"蓝"}"""


def _encode_image(image_path: str) -> str:
    """读取图片并转为 base64"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def _parse_deepseek_response(raw: str) -> dict:
    """解析 DeepSeek 返回的 JSON"""
    # 尝试直接解析
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # 尝试提取 JSON 块
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return {}


def _to_standard_format(parsed: dict) -> dict:
    """将 DeepSeek 返回转为统一格式"""
    affixes = []
    for i in range(1, 4):
        name = parsed.get(f"affix{i}_name")
        value = parsed.get(f"affix{i}_value")
        quality = parsed.get(f"affix{i}_quality")
        if name and value:
            affixes.append({
                "name": name,
                "value": float(value),
                "quality": quality or "蓝",
            })

    return {
        "equip_name": parsed.get("equip_name", "未知"),
        "manufacturer": parsed.get("manufacturer", "未知"),
        "equip_level": parsed.get("equip_level", 5),
        "affixes": affixes[:3],
        "raw_texts": [json.dumps(parsed, ensure_ascii=False)],
        "confidence": 0.85,  # DeepSeek 结果默认较高置信度
        "ocr_method": "deepseek",
    }


async def deepseek_ocr(image_path: str, api_key: str, base_url: str, model: str) -> dict:
    """
    调用 DeepSeek Vision 做 OCR（兜底方案）

    返回统一格式的解析结果
    """
    client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    image_b64 = _encode_image(image_path)

    response = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": FALLBACK_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                    },
                    {"type": "text", "text": "提取这件T10装备的词条"},
                ],
            },
        ],
        temperature=0.1,
        max_tokens=500,
    )

    raw = response.choices[0].message.content or "{}"
    parsed = _parse_deepseek_response(raw)
    return _to_standard_format(parsed)
