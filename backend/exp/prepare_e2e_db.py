"""给 e2e 准备一个**干净的库** ✓ ✓

## 为什么要有这个 ✓ ✓

**词表治理页有写操作** ✓ ✓ —— 「通过」会把候选词**合并进标准标签的同义词表** ✓ ✓
→ 那是**改标准词表**的活 ✓ ✗ → 跑在**开发库**上 → **开发库的词表被污染** ✓ ✗
→ 而且 approve 是**合并**（加同义词 ✓ ✓）→ **删不干净** ✓ ✗ → **不可回滚** ✓ ✗。

→ 所以 e2e **必须有自己的库** ✓ ✓ —— `AIJM_V31_E2E` ✓ ✓
→ 开发库**一个字都不动** ✓ ✓
→ **CI 本来就是全新库** ✓ ✓ → CI 里**直接就能跑** ✓ ✓。

## 为什么每次都**重建**而不是复用 ✓ ✓

e2e 要断言的是**词表治理的结果** ✓ ✓
→ 「通过之后标准标签多了一条同义词」 ✓ ✓ → 那条同义词**会留下来** ✓ ✗
→ 下次跑就**多了一条** ✓ ✗ → 断言就**不能写死** ✓ ✗ → 只能写成「至少有一条」✓ ✗ → **弱断言** ✓ ✗
→ **重建** → 每次都是**确定的状态** ✓ ✓ → 断言可以**写死** ✓ ✓。

代价 ✓ —— 建库 + 灌词表 **约 6 秒** ✓ ✓（实测 ✓ ✓）
→ 比「断言不能写死」的代价**小得多** ✓ ✓。

## 用法 ✓

```bash
DATABASE_URL="mysql+pymysql://root:@127.0.0.1:3306/AIJM_V31_E2E" \\
  ./.venv/Scripts/python.exe exp/prepare_e2e_db.py
```
"""
from __future__ import annotations

import os
import sys

# ⚠️ **两条路径都要加** ✓ ✓ —— 跟 `seed_e2e.py` 一个套路 ✓ ✓
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.db.database import Base  # noqa: E402


def drop_database() -> None:
    """**先删** ✓ ✓ —— 重建比重灌干净 ✓ ✓。

    ⚠️ **只删 e2e 那个库** ✓ ✗ —— **绝不能删开发库** ✓ ✗
    → 所以这里**硬校验**库名 ✓ ✓ → 名字不含 `E2E` 就**拒绝执行** ✓ ✓
    → 这是一步**够得着的**保险 ✓ ✓。
    """
    from sqlalchemy.engine import make_url

    url = make_url(settings.DATABASE_URL)
    dbname = url.database or ""
    if "E2E" not in dbname.upper():
        raise SystemExit(
            f"拒绝执行：库名 `{dbname}` 里没有 E2E ✗ —— "
            "这个脚本**只准**删 e2e 专用的库 ✓"
        )

    import pymysql

    conn = pymysql.connect(
        host=url.host or "127.0.0.1",
        port=url.port or 3306,
        user=url.username or "root",
        password=url.password or "",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{dbname}`")
        conn.commit()
    finally:
        conn.close()
    print(f"[1/2] 已删库 {dbname}")


def main() -> int:
    drop_database()

    # ⚠️ **走真正的初始化入口** ✓ ✓ —— 不要自己造 SQL ✓ ✗
    # → `init_db.sql` 是**导出件**（一句分号都没有 ✓ ✗）→ 灌不进去 ✓ ✗
    # → 真正的入口是 `app.data.init_db` ✓ ✓（建库 → 建表 → 灌两份 seed ✓ ✓）
    #
    # ⚠️ **调那三个函数，不调 `main()`** ✓ ✓ —— `main()` 会 `parse_args()` ✓ ✗
    # → 它读的是**本脚本的 argv** ✓ ✗ → 会去找 `--password` ✓ ✗ → 直接退出 ✓ ✗
    from app.data.init_db import create_database, create_tables, seed_vocabulary

    print("[2/2] 建库 + 建表 + 灌词表 …")
    create_database()
    create_tables()
    seed_vocabulary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
