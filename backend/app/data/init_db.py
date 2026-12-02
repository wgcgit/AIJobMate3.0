"""一键初始化：建库 → 建表 → 灌词表 → 建管理员

用法：
    python -m app.data.init_db --admin admin --password <你的密码>

流程：
1. 连 MySQL，CREATE DATABASE IF NOT EXISTS
2. create_all 建表（18 张）
3. 灌词表：读 seed/seed_vocabulary.sql 与 seed/seed_synonyms_v31.sql
4. 建管理员账号

词表种子文件由 `python -m app.data.build_vocabulary` 从 V2.0 种子生成。
"""

import argparse
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.security import get_password_hash


def split_db_url(url: str):
    """把 DATABASE_URL 拆成 (无库名 URL, 库名)"""
    from sqlalchemy.engine import make_url
    u = make_url(url)
    return u, u.database


def create_database() -> None:
    """建库。

    注意：SQLAlchemy 的 `URL.set(database=None)` 在 2.0.x 里不会清掉库名
    （None 被当成「不修改」），所以这里直接用 pymysql 连到服务器再建库。
    """
    u, dbname = split_db_url(settings.DATABASE_URL)
    if not dbname:
        raise SystemExit("DATABASE_URL 里没有库名")

    import pymysql

    conn = pymysql.connect(
        host=u.host or "127.0.0.1",
        port=u.port or 3306,
        user=u.username or "root",
        password=u.password or "",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{dbname}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cur.execute("SHOW DATABASES")
            exists = [r[0] for r in cur.fetchall()]
        conn.commit()
    finally:
        conn.close()

    # MySQL 在 Windows 上默认 lower_case_table_names=1，库名会被转成小写。
    # 所以要大小写不敏感地比对，不能用 `dbname not in exists`。
    lowered = {e.lower() for e in exists}
    if dbname.lower() not in lowered:
        raise SystemExit(f"建库失败：{dbname} 未出现在库列表中（现有：{exists}）")
    print(f"[1/4] 数据库 {dbname} 就绪")


def create_tables() -> None:
    """建表"""
    from app.db.database import Base, engine
    import app.main  # noqa: F401  触发模型注册
    Base.metadata.create_all(bind=engine)
    # ⚠️ **create_all 不会给已存在的表加列** ✓ ✗ → 显式补丁在这跑 ✓ ✓
    from app.data.schema_patch import apply_patches
    applied = apply_patches(engine)
    if applied:
        print(f"[2/4] 已补列：{', '.join(applied)}")
    print(f"[2/4] 建表完成，共 {len(Base.metadata.tables)} 张")


def _split_sql(text_content: str):
    """按分号切分 SQL，跳过注释行"""
    for chunk in text_content.split(";"):
        lines = [
            ln for ln in chunk.split("\n")
            if ln.strip() and not ln.strip().startswith("--")
        ]
        if lines:
            yield "\n".join(lines)


def seed_vocabulary() -> None:
    """灌词表"""
    from app.db.database import engine
    seed_dir = Path(__file__).resolve().parent.parent.parent / "seed"
    files = [
        seed_dir / "seed_vocabulary.sql",
        seed_dir / "seed_synonyms_v31.sql",
    ]
    for path in files:
        if not path.exists():
            print(f"      跳过（不存在）：{path.name}")
            continue
        content = path.read_text(encoding="utf-8")
        with engine.begin() as conn:
            for stmt in _split_sql(content):
                try:
                    conn.execute(text(stmt))
                except Exception as e:  # noqa: BLE001
                    print(f"      跳过一条语句：{str(e)[:80]}")
                    print(f"      语句前 100 字：{stmt[:100]}")
        print(f"      已导入 {path.name}")
    print("[3/4] 词表导入完成")


def create_admin(username: str, password: str) -> None:
    """建管理员"""
    from app.db.database import SessionLocal
    from app.models.user import User

    if len(password) < 8:
        raise SystemExit("密码至少 8 位")

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == username).first()
        if existing:
            print(f"[4/4] 用户 {username} 已存在，跳过")
            return
        user = User(
            username=username,
            password_hash=get_password_hash(password),
            role="admin",
        )
        db.add(user)
        db.commit()
        print(f"[4/4] 管理员 {username} 已创建")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化 V3.1 数据库")
    parser.add_argument("--admin", default="admin", help="管理员用户名")
    parser.add_argument("--password", default=None, help="管理员密码（不要传在命令行里，用环境变量更安全）")
    parser.add_argument("--skip-admin", action="store_true", help="跳过创建管理员")
    args = parser.parse_args()

    password = args.password or os.environ.get("AIJM_ADMIN_PASSWORD")
    if not args.skip_admin and not password:
        raise SystemExit(
            "需要管理员密码。用 --password 传，或设环境变量 AIJM_ADMIN_PASSWORD。"
        )

    create_database()
    create_tables()
    seed_vocabulary()
    if not args.skip_admin:
        create_admin(args.admin, password)
    else:
        print("[4/4] 跳过创建管理员")

    print("\n初始化完成。接下来：")
    print("  uvicorn app.main:app --reload")


if __name__ == "__main__":
    main()
