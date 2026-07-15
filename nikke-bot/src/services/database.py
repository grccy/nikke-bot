"""
SQLite 数据库操作层（异步）
"""
import aiosqlite
import os
from pathlib import Path
from src.models.schema import CREATE_TABLES_SQL

DB_DIR = Path(__file__).parent.parent.parent / "data"
DB_PATH = DB_DIR / "nikke.db"


async def get_db() -> aiosqlite.Connection:
    """获取数据库连接"""
    db = await aiosqlite.connect(str(DB_PATH))
    db.row_factory = aiosqlite.Row
    return db


async def init_db():
    """初始化数据库：建表"""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    db = await get_db()
    await db.executescript(CREATE_TABLES_SQL)
    await db.commit()
    await db.close()


async def save_equipment(
    user_id: str,
    group_id: str | None,
    character_name: str,
    equip_name: str,
    manufacturer: str | None,
    equip_level: int,
    affixes: list[dict],
    screenshot_path: str | None = None,
    ocr_method: str = "paddleocr",
) -> int:
    """
    保存一条装备记录，返回记录的 ID
    affixes 格式: [
        {"name": "攻击力", "value": 15.6, "quality": "金"},
        {"name": "暴击伤害", "value": 24.3, "quality": "紫"},
        ...
    ]
    """
    db = await get_db()

    # 确保用户存在
    await db.execute(
        "INSERT OR IGNORE INTO users (user_id, group_id) VALUES (?, ?)",
        (user_id, group_id),
    )

    # 组装词条数据（最多 3 条）
    affix_data = {}
    for i, affix in enumerate(affixes[:3], start=1):
        print("保存词条:", affix)
        
        affix_data[f"affix{i}_name"] = affix.get("name")
        affix_data[f"affix{i}_value"] = affix.get("value")
        affix_data[f"affix{i}_quality"] = affix.get("quality")
        affix_data[f"affix{i}_tier"] = affix.get("tier")

    cursor = await db.execute(
        """
        INSERT INTO t10_equipment
            (user_id, group_id, character_name, equip_name, manufacturer, equip_level,
             affix1_name, affix1_value, affix1_quality,affix1_tier,
             affix2_name, affix2_value, affix2_quality,affix2_tier,
             affix3_name, affix3_value, affix3_quality,affix3_tier,
             screenshot_path, ocr_method)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id, group_id, character_name, equip_name, manufacturer, equip_level,
            affix_data.get("affix1_name"), affix_data.get("affix1_value"), affix_data.get("affix1_quality"),affix_data.get("affix1_tier"),
            affix_data.get("affix2_name"), affix_data.get("affix2_value"), affix_data.get("affix2_quality"),affix_data.get("affix2_tier"),
            affix_data.get("affix3_name"), affix_data.get("affix3_value"), affix_data.get("affix3_quality"),affix_data.get("affix3_tier"),
            screenshot_path, ocr_method,
        ),
    )
    await db.commit()
    record_id = cursor.lastrowid
    await db.close()
    return record_id


async def query_user_equipment(
    user_id: str,
    group_id: str | None = None,
    keyword: str | None = None,
) -> list[dict]:
    """查询用户的装备记录，keyword 同时匹配角色名和装备名"""
    db = await get_db()

    query = "SELECT * FROM t10_equipment WHERE user_id = ?"
    params = [user_id]

    if keyword:
        query += " AND (equip_name LIKE ? OR character_name LIKE ?)"
        params.append(f"%{keyword}%")
        params.append(f"%{keyword}%")

    query += " ORDER BY created_at DESC"

    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await db.close()

    return [dict(row) for row in rows]


async def query_group_ranking(
    group_id: str,
    affix_name: str | None = None,
    order_by: str = "affix1_value",
    limit: int = 20,
) -> list[dict]:
    """群内词条排行（按指定词条数值降序）"""
    db = await get_db()

    if affix_name:
        # 搜索三条词条中匹配指定属性名的最大数值
        # 这里用 UNION 把三条词条展开再排序
        query = """
        SELECT user_id, equip_name, manufacturer,
               CASE
                   WHEN affix1_name LIKE ? THEN affix1_value
                   WHEN affix2_name LIKE ? THEN affix2_value
                   WHEN affix3_name LIKE ? THEN affix3_value
               END AS max_value,
               created_at
        FROM t10_equipment
        WHERE group_id = ?
          AND (affix1_name LIKE ? OR affix2_name LIKE ? OR affix3_name LIKE ?)
        ORDER BY max_value DESC
        LIMIT ?
        """
        like = f"%{affix_name}%"
        params = [like, like, like, group_id, like, like, like, limit]
    else:
        # 默认按第一条词条数值排
        query = """
        SELECT user_id, equip_name, manufacturer,
               affix1_value AS max_value, created_at
        FROM t10_equipment
        WHERE group_id = ?
        ORDER BY affix1_value DESC
        LIMIT ?
        """
        params = [group_id, limit]

    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await db.close()

    return [dict(row) for row in rows]


async def delete_equipment(record_id: int, user_id: str) -> bool:
    """删除一条装备记录（仅限本人）"""
    db = await get_db()
    cursor = await db.execute(
        "DELETE FROM t10_equipment WHERE id = ? AND user_id = ?",
        (record_id, user_id),
    )
    await db.commit()
    deleted = cursor.rowcount > 0
    await db.close()
    return deleted


async def get_user_stats(user_id: str, group_id: str | None = None) -> dict:
    """个人装备统计"""
    db = await get_db()

    query = "SELECT COUNT(*) as total FROM t10_equipment WHERE user_id = ?"
    params = [user_id]
    if group_id:
        query += " AND group_id = ?"
        params.append(group_id)

    cursor = await db.execute(query, params)
    row = await cursor.fetchone()
    total = row[0] if row else 0

    # 按部位统计
    query2 = """
    SELECT equip_name, COUNT(*) as count
    FROM t10_equipment
    WHERE user_id = ?
    """
    params2 = [user_id]
    if group_id:
        query2 += " AND group_id = ?"
        params2.append(group_id)
    query2 += " GROUP BY equip_name"

    cursor2 = await db.execute(query2, params2)
    by_equip = {row["equip_name"]: row["count"] for row in await cursor2.fetchall()}

    await db.close()

    return {"total": total, "by_equip": by_equip}

async def delete_character_equipment(
    user_id,
    character_name
):

    db = await get_db()

    cursor = await db.execute(
        """
        DELETE FROM t10_equipment
        WHERE user_id=?
        AND character_name LIKE ?
        """,
        (
            user_id,
            f"%{character_name}%"
        )
    )

    await db.commit()

    count = cursor.rowcount

    await db.close()

    return count