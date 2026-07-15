"""
数据库表结构定义
"""
from datetime import datetime

# 建表 SQL
CREATE_TABLES_SQL = """
-- 用户表
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    group_id TEXT,
    nickname TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- T10 装备词条表
CREATE TABLE IF NOT EXISTS t10_equipment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    group_id TEXT,
    character_name TEXT DEFAULT '',
    equip_name TEXT NOT NULL,
    equip_level INTEGER DEFAULT 5,
    manufacturer TEXT,
    -- 词条1
    affix1_name TEXT,
    affix1_value REAL,
    affix1_quality TEXT,
    affix1_tier INTEGER,
    -- 词条2
    affix2_name TEXT,
    affix2_value REAL,
    affix2_quality TEXT,
    affix2_tier INTEGER,
    -- 词条3
    affix3_name TEXT,
    affix3_value REAL,
    affix3_quality TEXT,
    affix3_tier INTEGER,
    -- 元数据
    screenshot_path TEXT,
    ocr_method TEXT DEFAULT 'paddleocr',
    memo TEXT,
    is_verified INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

-- 索引
CREATE INDEX IF NOT EXISTS idx_t10_user ON t10_equipment(user_id);
CREATE INDEX IF NOT EXISTS idx_t10_group ON t10_equipment(group_id);
CREATE INDEX IF NOT EXISTS idx_t10_equip ON t10_equipment(equip_name);
CREATE INDEX IF NOT EXISTS idx_t10_char ON t10_equipment(character_name);
"""
