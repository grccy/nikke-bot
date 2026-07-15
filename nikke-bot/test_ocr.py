"""腾讯云 OCR 快速测试"""
import asyncio, sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, str(Path(__file__).parent))

from src.services.tencent_ocr import tencent_ocr, _convert_to_easyocr_format
from src.services.paddle_ocr import parse_ocr_results, format_affix_result

imgs_dir = Path(__file__).parent / "screenshots"
imgs = sorted(
    [p for p in imgs_dir.glob("*.png") if all(x not in p.name for x in ["_sharp","_crop","_test","_pre"])],
    key=lambda x: x.stat().st_mtime
)

if not imgs:
    print("没有截图！")
    exit(1)

img = str(imgs[-1])
print("测试: {}".format(Path(img).name))

async def main():
    raw = await tencent_ocr(img)
    if not raw:
        print("腾讯云返回空")
        return

    print("\n识别文字 ({} 行):".format(len(raw)))
    for item in raw:
        print("  {}".format(item["text"]))

    data = _convert_to_easyocr_format(raw)
    parsed = parse_ocr_results(data, img)
    print("\n解析:")
    print(format_affix_result(parsed))
    print("可靠: {}".format(len(parsed["affixes"]) >= 2))

asyncio.run(main())
