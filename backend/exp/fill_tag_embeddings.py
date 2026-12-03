"""补标签向量 —— 2026-12-03 打通的那条路 ✓ ✓

## 为什么有这个脚本 ✓ ✓

`standard_tag_embeddings` 一直是 **0 / 1346 条** ⇒ **向量检索那条腿从来没活过** ✓ ✓
⇒ 根因不是「provider 不支持 embedding」，是**我们说错了方言** ✓ ✓
（模型名 / 入参名 / 响应字段 / 错误位置，**四处** ⇒ 见 `tests/test_embedding_dialect.py` ✓ ✓）。

⇒ **2026-12-03 已实测打通**：`embo-01` + `texts` + `type=db` ⇒ **1536 维** ✓ ✓
⇒ 语义也对（同域余弦 0.99 / 跨域 0.28 ✓ ✓）。

## ⚠️ **补表不动分数** ✓ ✓

⇒ 打分路径 `load_index(s, with_vectors=False)` ⇒ `TagEntry.vector` 恒为 None ✓ ✓
⇒ ⇒ **向量分支在生产里根本不触发** ✓ ✓
⇒ ⇒ **所以补表是安全的** ✓ ✓ —— 但**打开向量检索**（把 `with_vectors` 翻成 True
+ 每次分析算一个查询向量）**会改分数基线** ⇒ 那是**口径活，要主理人点头** ✓ ✗
⇒ ⇒ 本脚本**只补表，不开检索** ✓ ✓。

## 用法 ✓ ✓

```bash
# 试跑 10 条（先看一眼对不对）
.venv/Scripts/python.exe exp/fill_tag_embeddings.py --limit 10

# 全量（可中断，重跑会接着补）
.venv/Scripts/python.exe exp/fill_tag_embeddings.py
```

⚠️ **可中断、可续跑** ✓ ✓ —— 每 100 条提交一次 ⇒ 断了重跑接着补 ✓ ✓
⚠️ **一次一条标签 = 一次 embedding 调用** ⇒ 1346 条 = **1346 次调用** ✓ ✓
⇒ 走的是 provider 的 **embedding** 档（不是 chat 档）⇒ 成本远低于一次模型跑批 ✓ ✓。
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.models.tag import StandardTagEmbedding  # noqa: E402
from app.services.vocabulary_loader import save_embeddings  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="补标签向量")
    ap.add_argument("--limit", type=int, default=0, help="最多补几条（0 = 全部）")
    ap.add_argument("--model", default="", help="向量模型名（默认取 settings.EMBEDDING_MODEL）")
    ap.add_argument("--dry-run", action="store_true", help="只看要补哪些，不写库")
    args = ap.parse_args()

    model = args.model or settings.EMBEDDING_MODEL
    db = SessionLocal()
    try:
        existing = {
            e.tag_id for e in db.query(StandardTagEmbedding)
            .filter(StandardTagEmbedding.model == model).all()
        }
        total = db.query(StandardTagEmbedding).count()
        print(f"=== 补标签向量（模型 {model}）===")
        print(f"表里已有：{total} 条（其中同模型 {len(existing)} 条）")
        print(f"方言：{settings.EMBEDDING_DIALECT} ｜ type：{settings.EMBEDDING_TYPE}")

        if args.dry_run:
            print("--dry-run ⇒ 不写库 ⇒ 到此为止 ✓")
            return

        t0 = time.time()
        written = save_embeddings(db, model=model, dim=0, limit=args.limit)
        now = db.query(StandardTagEmbedding).count()
        print(f"新写 {written} 条 ｜ 表里现在 {now} 条 ｜ 用时 {time.time() - t0:.1f}s")
    finally:
        db.close()


if __name__ == "__main__":
    main()
