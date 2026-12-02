"""从 SQLAlchemy 元数据导出 MySQL DDL

V2.0 的 `init_db.sql` 是手写的，和模型已经漂移（11 张表 vs 15 张表）。
V3.1 改成**从模型生成**，杜绝手写漂移。

用法：
    python -m app.data.dump_schema --out init_db.sql
"""

import argparse
import sys

from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects import mysql

sys.stdout.reconfigure(encoding="utf-8")

from app.db.database import Base, engine  # noqa: E402
import app.main  # noqa: F401,E402  触发所有模型注册


def dump() -> str:
    dialect = mysql.dialect()
    lines = [
        "-- AIJobMate V3.1 数据库结构",
        "-- 由 `python -m app.data.dump_schema` 从 SQLAlchemy 模型生成，请勿手改。",
        f"-- 表数：{len(Base.metadata.tables)}",
        "",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS = 0;",
        "",
    ]

    for name, table in Base.metadata.tables.items():
        lines.append(f"-- ---- {name}")
        lines.append(str(CreateTable(table).compile(dialect=dialect)).strip())
        lines.append("")

        for index in sorted(table.indexes, key=lambda ix: ix.name or ""):
            lines.append(str(CreateIndex(index).compile(dialect=dialect)).strip())
            lines.append("")

    lines.append("SET FOREIGN_KEY_CHECKS = 1;")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="导出 MySQL DDL")
    parser.add_argument("--out", required=True, help="输出文件路径")
    args = parser.parse_args()

    sql = dump()
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(sql)
    print(f"已写出 {args.out}（{len(Base.metadata.tables)} 张表）")


if __name__ == "__main__":
    main()
