"""**显式的小迁移** —— 给已存在的表加列 ✓ ✓

## 为什么要有这个 ✓ ✓

项目**没有 Alembic** ✓ ✗ —— 建表靠 `Base.metadata.create_all` ✓ ✓。
但 `create_all` **只建缺失的表，不会给已存在的表加列** ✓ ✗
→ 模型里加一个字段，老库的 `INSERT` 直接报 `Unknown column` ✓ ✗。

→ 所以这里维护一张**手写的补丁表** ✓ ✓：
每条补丁 = (表名, 列名, 列类型) ✓ ✓ → 幂等 ✓ ✓（已存在就跳过 ✓ ✓）。

## 为什么不用「自动同步所有列」 ✓ ✗

那等于自己写一个 Alembic ✓ ✗ —— **越权** ✓ ✗。
→ 补丁**必须手写、要人看一眼才加** ✓ ✓ ⇒ 改 schema 是**显式动作** ✓ ✓
（这跟 `main.py` 启动事件里的注释是同一个口径 ✓ ✓）。

## 用法 ✓ ✓

```python
from app.data.schema_patch import apply_patches
apply_patches(engine)          # 幂等 ✓ ✓
```

⚠️ **新增补丁的规矩** ✓ ✓：
1. 一定要能**重复执行**（先查 `information_schema` 再 ALTER ✓ ✓）；
2. 要给**老数据**一个合理的默认值 ✓ ✓（或允许 NULL ✓ ✓）；
3. 改完**重新导出** `init_db.sql`（`python -m app.data.dump_schema --out init_db.sql`）✓ ✓
   —— 它是导出件，不改它，**新库与老库就长得不一样** ✓ ✗。
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

# (表名, 列名, MySQL 列类型)
Patch = Tuple[str, str, str]

# ⚠️ **这张表就是 schema 的变更历史** ✓ ✓ —— 加列只改这里 ✓ ✓
PATCHES: List[Patch] = [
    # 2026-12-01 上线门槛第 3 条：拦截日志要查得到 ⇒ notes + 阶段耗时一起落库。
    # （这两列是一起加的：同一个波次、同一个目的 —— 让「查得到」和「拆得开」成立。）
    ("report_snapshots", "notes", "JSON"),
    ("report_snapshots", "stage_timings", "JSON"),
]


def _column_exists(engine, table: str, column: str) -> bool:
    """查这个列在不在 ✓ ✓

    ⚠️ **用 SQLAlchemy 的 inspector** ✓ ✓ —— 不要手写
    `information_schema.COLUMNS` ✓ ✗
    → 那是 **MySQL 专有的** ✓ ✗ → SQLite 上跑不了 ✓ ✗（测试就废了 ✓ ✗）
    → inspector 是**跨方言**的 ✓ ✓，而且走的是方言自己的元数据 ✓ ✓。
    """
    from sqlalchemy import inspect

    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def apply_patches(engine=None) -> List[str]:
    """把缺的列补上 ✓ ✓ —— 返回**实际执行过**的补丁 ✓ ✓（便于日志与测试 ✓ ✓）"""
    if engine is None:
        from app.db.database import engine as default_engine
        engine = default_engine

    applied: List[str] = []
    for table, column, coltype in PATCHES:
        if _column_exists(engine, table, column):
            continue
        with engine.begin() as conn:
            conn.exec_driver_sql(
                f"ALTER TABLE `{table}` ADD COLUMN `{column}` {coltype}"
            )
        applied.append(f"{table}.{column}")
    return applied


def pending_patches(engine=None) -> List[Patch]:
    """还没打的补丁 ✓ ✓ —— 供测试与体检用 ✓ ✓"""
    if engine is None:
        from app.db.database import engine as default_engine
        engine = default_engine

    return [
        p for p in PATCHES
        if not _column_exists(engine, p[0], p[1])
    ]


if __name__ == "__main__":  # pragma: no cover
    done = apply_patches()
    print(f"已补列：{done or '（无）'}")
