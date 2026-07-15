"""
统一 OCR 入口：腾讯云 OCR（新主力）
"""
from .paddle_ocr import parse_ocr_results, is_result_reliable
from .tencent_ocr import tencent_ocr, _convert_to_easyocr_format


async def recognize_equipment(image_path: str) -> dict:
    """
    识别 T10 装备截图：
    1. 腾讯云 OCR 优先（1000次/月免费）
    """
    # --- 腾讯云 OCR ---
    raw = await tencent_ocr(image_path)
    if raw:
        fmt = _convert_to_easyocr_format(raw)
        result = parse_ocr_results(fmt, image_path)
        result["ocr_method"] = "tencent"
        if result.get("affixes"):
            return result

    return {
        "equip_name": "未知", "manufacturer": "未知", "equip_level": 0,
        "affixes": [], "raw_texts": [], "confidence": 0,
        "ocr_method": "failed", "error": "腾讯云 OCR 识别失败",
    }
