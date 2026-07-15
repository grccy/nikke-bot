"""
腾讯云 OCR API 客户端
每月免费 1000 次，轻量 HTTP 直接用，不装 SDK
"""
import os
import base64
import json
import hmac
import hashlib
import time as _time
import aiohttp


def _sign(secret_key, date, service, string_to_sign):
    """腾讯云 API TC3-HMAC-SHA256 签名"""
    def _hmac(key, msg):
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("TC3" + secret_key).encode("utf-8"), date)
    k_service = _hmac(k_date, service)
    k_signing = _hmac(k_service, "tc3_request")
    return hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()


async def tencent_ocr(image_path: str) -> list:
    """腾讯云通用印刷体识别，返回文字列表"""
    secret_id = os.getenv("TENCENT_SECRET_ID", "")
    secret_key = os.getenv("TENCENT_SECRET_KEY", "")
    if not secret_id or not secret_key:
        print("[TencentOCR] 密钥未配置")
        return []

    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("utf-8")

    # 请求参数
    host = "ocr.tencentcloudapi.com"
    service = "ocr"
    action = "GeneralBasicOCR"
    version = "2018-11-19"
    region = "ap-guangzhou"
    timestamp = int(_time.time())
    date = _time.strftime("%Y-%m-%d", _time.gmtime(timestamp))

    payload = json.dumps({"ImageBase64": img_b64, "LanguageType": "zh"})

    # 签名
    canonical_headers = "content-type:application/json\nhost:{}\n".format(host)
    signed_headers = "content-type;host"
    hashed_payload = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    canonical_request = "POST\n/\n\n{}\n{}\n{}".format(
        canonical_headers, signed_headers, hashed_payload
    )
    algorithm = "TC3-HMAC-SHA256"
    credential_scope = "{}/{}/tc3_request".format(date, service)
    hashed_canonical_request = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = "{}\n{}\n{}\n{}".format(
        algorithm, timestamp, credential_scope, hashed_canonical_request
    )
    signature = _sign(secret_key, date, service, string_to_sign)

    authorization = (
        "{} Credential={}/{}, SignedHeaders={}, Signature={}".format(
            algorithm, secret_id, credential_scope, signed_headers, signature
        )
    )

    headers = {
        "Authorization": authorization,
        "Content-Type": "application/json",
        "Host": host,
        "X-TC-Action": action,
        "X-TC-Version": version,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Region": region,
    }

    url = "https://{}".format(host)

    async with aiohttp.ClientSession() as s:
        async with s.post(url, data=payload, headers=headers) as r:
            result = await r.json()
            resp = result.get("Response", {})
            if "Error" in resp:
                print("[TencentOCR] 错误: {} {}".format(
                    resp["Error"].get("Code"), resp["Error"].get("Message")
                ))
                return []

            words = []
            for item in resp.get("TextDetections", []):
                text = item.get("DetectedText", "").strip()
                if text:
                    words.append({"text": text, "conf": item.get("Confidence", 99) / 100.0})
            print("[TencentOCR] 识别到 {} 行".format(len(words)))
            return words


def _convert_to_easyocr_format(tencent_results: list) -> list:
    """转成统一格式"""
    fmt = []
    fake_y = 0
    for item in tencent_results:
        fake_bbox = [[0, fake_y], [100, fake_y], [100, fake_y + 20], [0, fake_y + 20]]
        fmt.append((fake_bbox, item["text"], item["conf"]))
        fake_y += 25
    return fmt
