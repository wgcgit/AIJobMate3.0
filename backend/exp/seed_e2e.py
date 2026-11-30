"""给 e2e 准备数据 —— **一条命令产出全部** ✓ ✓

**做什么** ✓ ✓：

1. 建/更新一个**专用账号** `e2e`（**role=admin** ✓ —— `/admin/tags` 要 admin 才进得去 ✓ ✓）；
2. 用**桩模型**跑一遍完整分析 ✓ ✓ → 落一份**结构真、来源真**的报告 ✓ ✓；
3. 往 stdout 打**一行 JSON** ✓ ✓ —— e2e 的 `global-setup.ts` 读它 ✓ ✓。

**为什么要专用账号** ✓ —— 复用 `admin` 的话 ✓ ✗
→ e2e 造的报告**混进 admin 的列表** ✓ ✗ → 报告数**每次跑都变** ✓ ✗ → 断言**没法写死** ✓ ✗
→ 而且 e2e 会**改 admin 的数据** ✓ ✗ → 出问题**分不清是谁弄的** ✓ ✗。

**⚠️ 这不是产品功能** ✓ ✓ —— 别把它当样本数据源 ✓ ✓。

用法 ✓：
```bash
./.venv/Scripts/python.exe exp/seed_e2e.py
```
"""
from __future__ import annotations

import json
import os
import sys

# ⚠️ **两条路径都要加** ✓ ✓ ——
# `exp/` 这一层 → 找得到同目录的 `stub_fixtures` ✓ ✓
# 后端根目录 → 找得到 `app` 包 ✓ ✓
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.core.security import get_password_hash  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.analysis import run_analysis  # noqa: E402
from app.services.persistence import persist_analysis  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

from stub_fixtures import JD, RESUME, StubLLM  # noqa: E402

#: e2e 专用账号 ✓ ✓ —— **不跟 admin 混** ✓ ✓
E2E_USERNAME = "e2e"
E2E_PASSWORD = "E2E_Local_2026!"

#: 报告的显示名 ✓ ✓ —— e2e 报告在「我的报告」里一眼认得出 ✓ ✓
JOB_NAME = "E2E 冒烟 · 高级后端工程师（交易系统）"
COMPANY_NAME = "E2E 冒烟 · 某电商平台"
RESUME_NAME = "E2E 冒烟 · 张工-后端工程师"


def ensure_user(db) -> User:
    """建账号或把已有的**重置**成已知密码 ✓ ✓。

    ⚠️ **每次都重置密码** ✓ ✓ —— 密码写死在 e2e 配置里 ✓ ✓
    → 上次跑的时候被人改过 ✓ ✗ → 这次跑登录不上 ✓ ✗ → **白跑** ✓ ✗
    → 重置一下就**永远是已知的那个** ✓ ✓。
    """
    user = db.query(User).filter(User.username == E2E_USERNAME).first()
    if user is None:
        user = User(username=E2E_USERNAME, password_hash=get_password_hash(E2E_PASSWORD))
        # ⚠️ **必须是 admin** ✓ ✓ —— `/admin/tags` 那页 `meta.requiresAdmin` ✓ ✓
        # → 非 admin 会被路由守卫踢回 `/` ✓ ✗ → e2e 测不到那一页 ✓ ✗
        user.role = "admin"
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        user.password_hash = get_password_hash(E2E_PASSWORD)
        user.role = "admin"
        db.commit()
    return user


def main() -> int:
    db = SessionLocal()
    try:
        user = ensure_user(db)

        # ⚠️ **词表要能加载出来** ✓ ✓ —— 检索层靠它 ✓ ✓
        # → 词表空了的话 ✓ ✗ → 命中数全是 0 ✓ ✗ → 报告是空的 ✓ ✗ → e2e 测不到东西 ✓ ✗
        index = load_index(db, with_vectors=False)

        llm = StubLLM()
        result = run_analysis(
            jd_text=JD,
            resume_text=RESUME,
            llm=llm,
            index=index,
            alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=True,
            stability_enabled=True,
        )

        report_id = persist_analysis(
            db,
            user_id=user.id,
            result=result,
            jd_text=JD,
            resume_text=RESUME,
            job_name=JOB_NAME,
            company_name=COMPANY_NAME,
            resume_name=RESUME_NAME,
        )
        db.commit()

        # ⚠️ **报告页的 URL id 是 `job_snapshot_id`** ✓ ✓ —— **不是 `report_id`** ✓ ✗
        # → 后端 `get_report` 按 `ReportSnapshot.job_snapshot_id == job_id` 查 ✓ ✓
        # → 列表接口给的 `job_id` 字段**就是它** ✓ ✓（`job_id=r.job_snapshot_id or 0` ✓ ✓）
        # → （`exp/verify_ui.mjs` 里写的是 `report_id ?? id` ✓ ✗ —— **那个是错的** ✓ ✗
        #    → 只是**碰巧**样本数据里两个 id 一样 ✓ ✓ → 才没露馅 ✓ ✗）
        job_id = None
        try:
            from app.models.analysis import ReportSnapshot

            snap = (
                db.query(ReportSnapshot)
                .filter(ReportSnapshot.id == report_id)
                .first()
            )
            if snap is not None:
                job_id = snap.job_snapshot_id
        except Exception:
            job_id = None

        out = {
            "username": E2E_USERNAME,
            "password": E2E_PASSWORD,
            "user_id": user.id,
            "report_id": report_id,
            "job_id": job_id,
            "score": result.aggregate.score,
            "coverage": result.aggregate.coverage,
        }
        # ⚠️ **只往 stdout 打这一行 JSON** ✓ ✓ —— 别的输出走 stderr ✓ ✓
        # → 调用方好解析 ✓ ✓（人读也读得懂 ✓ ✓）
        print(json.dumps(out, ensure_ascii=False))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
