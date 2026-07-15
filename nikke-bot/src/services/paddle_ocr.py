"""EasyOCR 本地识别 + 规则解析"""
import re
from pathlib import Path
from typing import Optional

from .tier import calculate_tier
print("加载新的 paddle_ocr")

# ========== 词条关键词 ==========

_AFFIX_RAW = [
    # (标准名, [别名列表]) —— 长别名在前，避免短名误匹配
    ("最大装弹数", ["最大装弹数", "最大装弹", "装弹数", "弹夹", "弹匣"]),
    ("装弹速度",   ["装弹速度", "换弹速度"]),
    ("攻击力",     ["攻击力", "攻击力增加", ]),
    ("防御力",     ["防御力", "防御力增加", ]),
    ("体力",       ["体力", "体力增加", "HP", "生命"]),
    ("暴击伤害",   ["暴击伤害", "暴伤", "暴击伤"]),
    ("暴击率",     ["暴击率", "暴率", "暴击几率"]),
    ("蓄力速度",   ["蓄力速度", "蓄速"]),
    ("蓄力伤害",   ["蓄力伤害", "蓄伤"]),
    ("优越代码伤害加成", ["优越代码伤害增加", "优越代码伤害加成", "优越代码伤害", "优越代码", "优越", "元素伤害加成", "元素伤害", "元素加成"]),
    ("命中率",     ["命中率", "命中"]),
]

MANUFACTURER_KEYWORDS = {
    "朝圣者": ["朝圣者", "Pilgrim", "PILGRIM"],
    "极乐净土": ["极乐净土", "Elysion", "ELYSION"],
    "米西利斯": ["米西利斯", "Missilis", "MISSILIS"],
    "泰特拉": ["泰特拉", "Tetra", "TETRA"],
}

EQUIP_KEYWORDS = {
    "攻击头": ["攻击头", "攻头", "火力型头盔", "头盔"],
    "防御衣": ["防御衣", "防衣", "防御型躯干", "躯干"],
    "体力手": ["体力手", "体手", "体力型手臂", "手臂"],
    "攻击脚": ["攻击脚", "攻脚", "火力型腿部", "腿部"],
}

# 数值正则
PERCENT_PATTERN = re.compile(r"\+?\s*(\d+\.?\d*)\s*%")
# 不带%的裸数值（OCR 把 11.11% 读成了 11.119 之类）
RAW_NUMBER_PATTERN = re.compile(r"^\+?\s*(\d{2,4}\.?\d*)\s*$")
LEVEL_PATTERN = re.compile(r"[Ll][Vv][.]?\s*(\d+)")


def match_affix(text: str) -> Optional[str]:
    """在文本中匹配词条属性名，返回标准化名称。按别名表顺序，长匹配优先"""
    best_len = 0
    best_name = None
    for std_name, aliases in _AFFIX_RAW:
        for alias in aliases:
            if alias in text and len(alias) > best_len:
                best_len = len(alias)
                best_name = std_name
    return best_name


def match_manufacturer(text: str) -> Optional[str]:
    for std, aliases in MANUFACTURER_KEYWORDS.items():
        for alias in aliases:
            if alias.lower() in text.lower():
                return std
    return None


def match_equip(text: str) -> Optional[str]:
    best_len = 0
    best = None
    for std, aliases in EQUIP_KEYWORDS.items():
        for alias in aliases:
            if alias in text and len(alias) > best_len:
                best_len = len(alias)
                best = std
    return best


# ========== 文本清洗 ==========

def clean_text(text: str) -> str:
    """只保留中英文数字和 . % + -"""
    t = re.sub(r"[^a-zA-Z0-9一-鿿.%+\-，。、]", "", text)
    # 修正常见 OCR 错误
    t = re.sub(r"(\d)\.(\d)[Oo]%", r"\1.\2%", t)
    t = re.sub(r"(\d)[Oo]%", r"\1%", t)
    # 修复 OCR 丢失小数点：1463% → 14.63%（NIKKE 词条数值一般 <50%，四位数的%必然是丢了小数点）
    t = re.sub(r"(\d{2})(\d{2})%", r"\1.\2%", t)
    t = t.replace("，", "").replace("。", "").replace("、", "")
    return t.strip()


# ========== 解析 ==========

def _easyocr_to_standard(raw_results: list) -> list:
    lines = []
    for bbox, text, conf in raw_results:
        clean = clean_text(text)
        if not clean or len(clean) < 2:
            continue
        y_center = (bbox[0][1] + bbox[2][1]) / 2
        lines.append({"text": clean, "y": y_center, "conf": conf})
    lines.sort(key=lambda l: l["y"])
    return lines


def parse_ocr_results(raw_results: list, image_path: str | None = None) -> dict:
    lines = _easyocr_to_standard(raw_results)
    all_texts = [l["text"] for l in lines]
    avg_conf = sum(l["conf"] for l in lines) / len(lines) if lines else 0

    # (去掉调试日志)


    # 1. 装备名
    equip_name = None
    for line in lines:
        e = match_equip(line["text"])
        if e:
            equip_name = e
            break
    if not equip_name:
        for line in lines:
            t = line["text"]
            if "靴" in t or "鞋" in t: equip_name="攻击脚"; break
            if "手" in t or "臂" in t: equip_name="体力手"; break
            if "衣" in t or "躯干" in t: equip_name="防御衣"; break
            if "头" in t or "帽" in t: equip_name="攻击头"; break

    # 2. 制造商
    manufacturer = None
    for line in lines:
        m = match_manufacturer(line["text"])
        if m:
            manufacturer = m
            break

    # 3. 等级
    equip_level = 5
    for line in lines:
        m = LEVEL_PATTERN.search(line["text"])
        if m:
            equip_level = int(m.group(1))
            break

    # 4. 词条提取 — 数值可能在属性名的上一行、当前行或下一行
    all_affixes = []
    for i, line in enumerate(lines):
        text = line["text"]
        name = match_affix(line["text"])
        print(
        "[OCR文字]",
        text,
        "=>",
        name
    )
        if not name:
            continue

        # 数值：当前行（优先%/纯数字匹配）、或下一行/上一行
        value = None
        # 优先当前行百分比
        m = PERCENT_PATTERN.search(line["text"])
        if m:
            value = float(m.group(1))
        if value is None:
            m2 = RAW_NUMBER_PATTERN.search(line["text"])
            if m2:
                raw_val = float(m2.group(1))
                if 0.5 < raw_val < 90:
                    value = round(raw_val, 2)
        # 只在数值确实没找到时，才查找相邻行
        if value is None and i + 1 < len(lines):
            m = PERCENT_PATTERN.search(lines[i + 1]["text"])
            if m:
                value = float(m.group(1))
        if value is None and i > 0:
            m = PERCENT_PATTERN.search(lines[i - 1]["text"])
            if m:
                value = float(m.group(1))

        if value is None:
            continue
        # 拒绝明显无意义的极值
        if value < 0.5 or value > 90:
            continue

        tier = calculate_tier(
        name,
        value
        )


        if 1 <= tier <= 11:
            quality = "白"

        elif 12 <= tier <= 14:
            quality = "蓝"

        elif tier == 15:
            quality = "黑"

        else:
            quality = "未知"

        print("OCR词条:", name, value)
        all_affixes.append(
        (
            name,
            value,
            quality,
            tier
        )
    )

    print(f"[OCR] 识别到 {len(all_affixes)} 条词条")

    # 去重：同一属性只保留第一次出现
    seen = set()
    unique = []
    for name, val, qual, tier in all_affixes:
        if name not in seen:
            seen.add(name)
            unique.append({"name": name, "value": val,"tier":tier, "quality": qual})

    return {
        "equip_name": equip_name or "未知",
        "manufacturer": manufacturer or "未知",
        "equip_level": equip_level,
        "affixes": unique[:3],
        "raw_texts": all_texts,
        "confidence": round(avg_conf, 2),
    }


def is_result_reliable(parsed: dict) -> bool:
    if len(parsed["affixes"]) < 2:
        return False
    for a in parsed["affixes"]:
        if not (0.5 < a["value"] < 100):
            return False
    return True


def format_affix_result(parsed: dict) -> str:
    name = parsed.get("equip_name", "装备")
    if parsed.get("manufacturer", "未知") != "未知":
        name = parsed["manufacturer"] + name
    parts = ["装备: {} Lv.{}".format(name, parsed.get("equip_level", "?"))]
    for i, a in enumerate(parsed.get("affixes", []), 1):
        emoji = {"白": "\u26aa", "蓝": "\U0001f535", "黑": "\u26ab"}.get(a["quality"], "")
        parts.append("词条{}: {} +{}% [{}阶] {}".format(i, a["name"], a["value"], emoji))
    parts.append("置信度: {}".format(parsed["confidence"]))
    return "\n".join(parts)
