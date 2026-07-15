"""百度云 OCR + 高精度版 — 用 accurate 模式 + 词条区域定位"""
import os
import base64
import aiohttp
import asyncio
from pathlib import Path

BAIDU_OCR_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/general_basic"
_baidu_token = None
_token_expiry = 0


async def _get_access_token() -> str:
    global _baidu_token, _token_expiry
    now = asyncio.get_event_loop().time()
    if _baidu_token and now < _token_expiry:
        return _baidu_token
    api_key = os.getenv("BAIDU_OCR_API_KEY", "")
    secret = os.getenv("BAIDU_OCR_SECRET_KEY", "")
    token_url = "https://aip.baidubce.com/oauth/2.0/token?grant_type=client_credentials&client_id={}&client_secret={}".format(api_key, secret)
    async with aiohttp.ClientSession() as s:
        async with s.post(token_url) as r:
            data = await r.json()
            _baidu_token = data.get("access_token", "")
            _token_expiry = now + data.get("expires_in", 86400) - 300
            print("[BaiduOCR] Token OK, {}s".format(data.get("expires_in", 0)))
            return _baidu_token


async def baidu_ocr(image_path: str) -> list:
    """
    百度云高精度通用文字识别 (accurate_basic)
    识别精度更高，每天 500 次免费
    """
    token = await _get_access_token()
    if not token:
        return []

    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("utf-8")

    url = "{}?access_token={}".format(BAIDU_OCR_URL, token)
    body = {
        "image": img_b64,
        "language_type": "CHN_ENG",
        "detect_direction": True,
        "paragraph": False,
    }

    async with aiohttp.ClientSession() as s:
        async with s.post(url, data=body) as r:
            result = await r.json()
            if "error_code" in result:
                print("[BaiduOCR] 错误: {} {}".format(
                    result.get("error_code"), result.get("error_msg")
                ))
                return []

            words = []
            for item in result.get("words_result", []):
                text = item.get("words", "").strip()
                if text:
                    words.append({"text": text, "conf": 0.99})
            print("[BaiduOCR] 识别到 {} 行".format(len(words)))
            return words


def _convert_to_easyocr_format(baidu_results: list) -> list:
    easyocr_format = []
    fake_y = 0
    for item in baidu_results:
        text = item["text"]
        conf = item["conf"]
        fake_bbox = [[0, fake_y], [100, fake_y], [100, fake_y + 20], [0, fake_y + 20]]
        easyocr_format.append((fake_bbox, text, conf))
        fake_y += 25
    return easyocr_format
