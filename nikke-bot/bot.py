#!/usr/bin/env python3
"""
NIKKE T10 装备词条扫描 QQ 机器人
NoneBot2 + OneBot v11 + NapCat + 腾讯云 OCR
"""
from dotenv import load_dotenv
load_dotenv()
import re, aiohttp, nonebot, time
from pathlib import Path
from nonebot.adapters.onebot.v11 import (
    Adapter as OneBotV11Adapter, Bot,
    MessageEvent, GroupMessageEvent, PrivateMessageEvent,
)

nonebot.init(host="127.0.0.1", port=8080)
driver = nonebot.get_driver()
driver.register_adapter(OneBotV11Adapter)

from nonebot import on_message
from nonebot.rule import Rule
from nonebot.exception import FinishedException

from src.services.database import (
    init_db, save_equipment, query_user_equipment,
    query_group_ranking, get_user_stats, delete_equipment,delete_character_equipment,
)
from src.services.ocr import recognize_equipment
from src.services.paddle_ocr import format_affix_result


def cmd_parse(text):
    parts = text.strip().split()

    if not parts:
        return "", ""

    return parts[0].lower(), parts[1] if len(parts) > 1 else ""


async def should_reply(event):
    if isinstance(event, PrivateMessageEvent):
        return True
    if isinstance(event, GroupMessageEvent):
        t = event.get_plaintext().strip()
        if t.startswith("/"):
            return True
        for seg in event.message:
            if seg.type == "at" and seg.data.get("qq") == str(event.self_id):
                return True
        return False
    return True


SCREENSHOTS_DIR = Path(__file__).parent / "screenshots"
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

_pending = {}
_batch = {}
BATCH_TIMEOUT = 180
E_KEYS = ["攻击头", "防御衣", "体力手", "攻击鞋"]
E_EMOJI = {
    "攻击头": "\U0001FA96",
    "防御衣": "\U0001F455",
    "体力手": "\U0001F9E4",
    "攻击鞋": "\U0001F462",
}
E_LABELS = ["head", "body", "arm", "leg"]

main = on_message(priority=10, rule=Rule(should_reply), block=True)


@main.handle()
async def handle(bot, event):
    uid = str(event.user_id)
    gid = str(event.group_id) if isinstance(event, GroupMessageEvent) else None
    text = event.get_plaintext().strip()
    
    
    cmd, arg = cmd_parse(text)


# ==========================
# 最高优先级：取消
# ==========================

    if cmd in ("/取消录入", "/取消"):
        await do_cancel(event, uid)
        return


# ==========================
# 第二优先级：确认
# ==========================
    if uid in _pending and text.upper() in (
    "Y",
    "N",
    "YES",
    "NO"
):
        await do_confirm(event, uid, text.upper())
        return


# ==========================
# 第三优先级：图片录入
# ==========================
    b = _batch.get(uid)

    if b and b["active"]:
        await do_image(event, uid, gid, b)
        return

    if not text.startswith("/"):
        return

    cmd, arg = cmd_parse(text)

    print("[CMD] {} | arg={} | user={}".format(cmd, arg, uid[-4:]))

    try:
        await init_db()
        if cmd in ("/帮助", "/help"):
            await do_help()
        elif cmd in ("/词条录入", "/录入词条"):
            await do_start(event, uid, arg)
        elif cmd in ("/取消录入", "/取消"):
            await do_cancel(event, uid)
        elif cmd in ("/词条查看", "/查看词条"):
            await do_query(event, uid, gid, arg)
        elif cmd in ("/词条全部", "/我的装备"):
            await do_query_all(event, uid, gid)
        elif cmd in ("/词条排行", "/排行"):
            await do_ranking(event, gid, arg)
        elif cmd in ("/词条统计", "/我的统计"):
            await do_stats(event, uid, gid)
        elif cmd in ("/词条删除", "/删除装备"):
            await do_delete(event, uid, arg)
        else:
            await main.finish("未知命令，发送 /帮助 查看菜单")
    except FinishedException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        await main.send("出错了: {}".format(e))


# ===================== 帮助 =====================

async def do_help():
    await main.finish(
        "NIKKE T10 装备词条 Bot\n\n"
        "/词条录入 角色名 — 批量录入4部位装备词条\n"
        "  例: /词条录入 红莲\n"
        "/取消录入 — 取消当前录入\n"
        "/词条查看 角色名 — 查看某角色装备\n"
        "/词条全部 — 查看所有装备\n"
        "/词条排行 [属性] — 群内排行\n"
        "/词条统计 — 个人统计\n"
        "/词条删除 ID — 删除记录"
    )


# ===================== 批量录入 =====================

async def do_start(event, uid, char_name):
    if not char_name:
        await main.finish("请指定角色名，例如：/词条录入 红莲")
    if uid in _batch and _batch[uid]["active"]:
        await main.finish("你已在进行录入，请先完成或 /取消录入")

    _batch[uid] = {
        "active": True,
        "char": char_name,
        "images": {},       # 部位 -> 图片路径
        "img_urls": {},     # 部位 -> QQ 图片URL
        "idx": 0,
        "start": time.time(),
    }
    await main.finish(
        "正在为【{}】录入装备（{}分钟内有效）\n"
        "请一次性发送 4 张截图，按 攻击头→防御衣→体力手→攻击鞋 顺序\n"
        "或发送 /取消录入 取消".format(
            char_name, BATCH_TIMEOUT // 60
        )
    )


async def do_image(event, uid, gid, batch):
    """接收截图，全部收齐后再识别"""
    imgs = []
    for seg in event.message:
        if seg.type == "image":
            imgs.append(seg.data.get("url", ""))

    if not imgs:
        await main.send("请发送装备截图，或 /取消录入")
        return

    if time.time() - batch["start"] > BATCH_TIMEOUT:
        _batch.pop(uid, None)
        await main.finish("超时已取消，请重新 /词条录入")

    # 本次消息里有几张图就存几张
    for img_url in imgs:
        idx = batch["idx"]
        if idx >= len(E_KEYS):
            await main.send("已收到足够的截图，正在识别...")
            break
        ename = E_KEYS[idx]
        emoji = E_EMOJI[ename]
        batch["img_urls"][ename] = img_url
        pass  # silent
        batch["idx"] += 1

    # 全部收齐 → 开始识别
    if batch["idx"] >= len(E_KEYS):
        pass  # silent
        await _process_all_images(event, uid, gid, batch)


async def _process_all_images(event, uid, gid, batch):
    """下载所有截图并逐一识别，然后展示汇总"""
    batch["results"] = {}
    batch["images"] = {}

    for ename in E_KEYS:
        img_url = batch["img_urls"].get(ename)
        if not img_url:
            batch["results"][ename] = {"affixes": []}
            continue

        emoji = E_EMOJI[ename]
        pass  # silent: await main.send("识别 {} {} 中...".format(emoji, ename))

        idx_label = E_LABELS[E_KEYS.index(ename)]
        img_path = SCREENSHOTS_DIR / "{}_{}_{}.png".format(uid, idx_label, int(time.time()))
        async with aiohttp.ClientSession() as s:
            async with s.get(img_url) as r:
                img_path.write_bytes(await r.read())

        result = await recognize_equipment(str(img_path))
        result["equip_name"] = ename
        batch["results"][ename] = result
        batch["images"][ename] = str(img_path)

    # 展示汇总
    batch["active"] = False
    total_atk = 0.0
    total_ele = 0.0
    total_ammo = 0.0
    total_equip_count = 0
    has_fail = False

    summary = "[{}]\n——————————\n".format(batch["char"])
    for ename_item in E_KEYS:
        r = batch["results"].get(ename_item, {})
        if r.get("affixes"):
            total_equip_count += 1
            aff_str = "\n    ".join(
                "{}+{}%".format(a["name"], a["value"])
                for a in r["affixes"]
            )
            summary += "{} {}：\n    {}\n".format(E_EMOJI[ename_item], ename_item, aff_str)
            for a in r["affixes"]:
                if a["name"] == "攻击力":
                    total_atk += a["value"]
                elif a["name"] in ("优越代码伤害加成", "元素伤害加成"):
                    total_ele += a["value"]
                elif a["name"] == "最大装弹数":
                    total_ammo += a["value"]
        else:
            summary += "{} {}：识别失败\n".format(E_EMOJI[ename_item], ename_item)
            has_fail = True

    summary += "——————————\n"
    summary += "已识别 {} 件装备\n".format(total_equip_count)
    summary += "攻击力合计: +{:.2f}%\n".format(total_atk)
    summary += "优越代码伤害合计: +{:.2f}%\n".format(total_ele)
    summary += "装弹数合计: +{:.2f}%\n".format(total_ammo)
    if has_fail:
        summary += "\n部分失败，N 取消 / Y 录入已有结果"
    else:
        summary += "\n回复 Y 确认录入，N 取消"

    await main.send(summary)
    _pending[uid] = {
        "type": "batch",
        "results": batch["results"],
        "images": batch["images"],
        "gid": gid,
        "char": batch["char"],
    }


async def do_cancel(event, uid):
    batch = _batch.pop(uid, None)

    if batch:
        for path in batch.get("images", {}).values():
            try:
                Path(path).unlink()
            except:
                pass

    _pending.pop(uid, None)

    await main.finish("已取消录入")



# ===================== 确认 =====================
async def do_confirm(event, uid, text):
    if text in ("N", "NO"):
        _pending.pop(uid, None)
        _batch.pop(uid, None)
        await main.finish("已取消")

    data = _pending.pop(uid, None)
    if not data:
        await main.finish("没有待确认的记录")

    char_name = data["char"]
    gid = data.get("gid")
    saved = 0
    failed = []

    for ename_item in E_KEYS:
        r = data["results"].get(ename_item, {})
        if not r.get("affixes"):
            failed.append(ename_item)
            continue
        try:
            await save_equipment(
                user_id=uid,
                group_id=gid,
                character_name=char_name,
                equip_name=ename_item,
                manufacturer=r.get("manufacturer"),
                equip_level=r.get("equip_level", 5),
                affixes=r.get("affixes", []),
                screenshot_path=data["images"].get(ename_item),
                ocr_method=r.get("ocr_method", "baidu"),
            )
            saved += 1
        except Exception:
            failed.append(ename_item)

    # =====================
    # 删除临时截图
    # =====================

    for path in data.get("images", {}).values():
        try:
            Path(path).unlink()
        except Exception as e:
            print("删除图片失败:", path, e)


    msg = "[{}] 已录入 {}/{} 件".format(
        char_name,
        saved,
        len(E_KEYS)
    )

    if failed:
        msg += "  失败: {}".format(
            ", ".join(failed)
        )

    msg += "\n查看: /词条全部"

    await main.finish(msg)


# ===================== 查询 =====================

async def do_query(event, uid, gid, keyword):
    rows = await query_user_equipment(uid, gid, keyword or None)
    if not rows:
        kw_text = keyword if keyword else ""
        label = " " + kw_text + " 相关装备" if kw_text else "装备"
        await main.finish("暂无{}，/词条录入 角色名 开始".format(label))
    await main.finish(fmt_list(rows, 5))


async def do_query_all(event, uid, gid):
    rows = await query_user_equipment(uid, gid)
    if not rows:
        await main.finish("还没有录入任何装备")
    await main.finish("共 {} 件\n\n".format(len(rows)) + fmt_list(rows, len(rows)))


async def do_ranking(event, gid, affix):
    if not gid:
        await main.finish("排行只在群聊可用")
    rows = await query_group_ranking(gid, affix or None)
    if not rows:
        await main.finish("暂无排行数据")
    title = "最佳" + affix if affix else "装备"
    lines = ["{}排行：".format(title)]
    for i, r_item in enumerate(rows[:15], 1):
        m = {1: "1.", 2: "2.", 3: "3."}.get(i, "{}. ".format(i))
        lines.append(
            "{} {}{} +{}% - ***{}".format(
                m,
                r_item.get("manufacturer", ""),
                r_item.get("equip_name", ""),
                r_item.get("max_value", 0),
                r_item["user_id"][-4:],
            )
        )
    await main.finish("\n".join(lines))


async def do_stats(event, uid, gid):
    s = await get_user_stats(uid, gid)
    if s["total"] == 0:
        await main.finish("还没有录入装备")
    lines = ["共 {} 件".format(s["total"])]
    for k, v in s.get("by_equip", {}).items():
        lines.append("  {}: {} 件".format(k, v))
    await main.finish("\n".join(lines))


async def do_delete(event, uid, arg):

    # ID删除
    if arg.isdigit():

        success = await delete_equipment(
            int(arg),
            uid
        )

        if success:
            await main.finish(
                f"已删除装备 ID:{arg}"
            )
        else:
            await main.finish(
                "未找到该装备"
            )

    # 角色名删除
    else:

        count = await delete_character_equipment(
            uid,
            arg
        )

        if count:
            await main.finish(
                f"已删除【{arg}】的全部装备，共{count}条"
            )
        else:
            await main.finish(
                "没有找到该角色装备"
            )


# ===================== 格式化 =====================

def fmt_list(rows, limit):
    parts = []

    for r_item in rows[:limit]:

        ch = r_item.get("character_name", "")
        ch_text = " [{}]".format(ch) if ch else ""

        aff = []

        for i in range(1, 4):

            n = r_item.get(f"affix{i}_name")
            v = r_item.get(f"affix{i}_value")
            tier = r_item.get(f"affix{i}_tier")

            if n and v:

                # 阶级颜色
                if tier is None:
                    color = "?"
                elif 1 <= tier <= 11:
                    color = "⚪"
                elif 12 <= tier <= 14:
                    color = "🔵"
                elif tier == 15:
                    color = "⚫"
                else:
                    color = "?"

                aff.append(
                    "词条{}: {} +{}% {} [{}阶]".format(
                        i,
                        n,
                        v,
                        color,
                        tier if tier else "?"
                    )
                )

        aff_lines = "\n".join(aff)

        memo_line = (
            "\n备注: {}".format(r_item["memo"])
            if r_item.get("memo")
            else ""
        )

        card = (
            "[{}]{} {} Lv.{}\n{}".format(
                r_item["id"],
                ch_text,
                r_item.get("equip_name", "未知装备"),
                r_item.get("equip_level", 5),
                aff_lines,
            )
            + memo_line
        )

        parts.append(card)

    if len(rows) > limit:
        parts.append(
            "... 共 {} 条，/词条全部 查看全部".format(len(rows))
        )

    return "\n\n".join(parts)


if __name__ == "__main__":
    nonebot.run()
