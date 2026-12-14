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
from app.core.band_lines import PAIRED_BAND_LINES  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.security import get_password_hash  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.snapshot import JobSnapshot  # noqa: E402
from app.models.tag import TagCandidatePool  # noqa: E402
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

#: ⚠️ **故意多建的那条 JD** ✓ ✓ —— 名字要一眼看出是「故意的」✓ ✓
ID_DRIFT_JOB_NAME = "E2E 冒烟 · （故意的）多一条 JD，用来错开 id 空间"

#: ⚠️ **两个待审候选词** ✓ ✓ —— 词表治理的写操作要有东西可点 ✓ ✓
#: 一个给「通过」用 ✓ ✓、一个给「驳回」用 ✓ ✓ → **各一个** ✓ ✓
#: （用**两个不同的词** ✓ ✓ → 不然一条被改成 approved 之后 ✓ ✗
#:   另一条用例就找不到它了 ✓ ✗ → **两条用例会互相踩** ✓ ✗）
CANDIDATE_FOR_APPROVE = "E2E候选词甲"
CANDIDATE_FOR_REJECT = "E2E候选词乙"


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


def ensure_id_drift(db, user) -> int:
    """**故意让两个 id 空间错开** ✓ ✓ —— 这是本文件**最要紧**的一步 ✓ ✓

    ## 为什么 ✓

    V3.1 里有**两个 id 空间** ✓ ✓：`jobs.id` 与 `job_snapshots.id` ✓ ✓
    → 报告页的 URL 用的是**后者** ✓ ✓
    → 而 `POST /analysis` 修之前返回的是**前者** ✓ ✗ → 报告页 **404** ✓ ✗

    ## 怎么让它们错开 ✓

    两个表**各自从 1 开始递增** ✓ ✗ → 同样多的情况下**两边 id 一样** ✓ ✗
    → 那个 bug 就**藏得住** ✓ ✗ → e2e 跑的是**干净库**（CI 每次新建 ✓ ✓）
    → **测不出来** ✓ ✗

    → 所以让 **`jobs` 表的行数 > `job_snapshots` 表的行数** ✓ ✓
    → 这样「提交返回的 `jobs.id`」必然**大于**「报告的 `job_snapshot_id`」 ✓ ✓
    → 旧行为（返回 `jobs.id`）→ 报告页**必然 404** ✓ ✓ → **e2e 真抓得到** ✓ ✓

    ## 为什么用循环而不是写死条数 ✓

    「多一条」**只在第一次跑的时候**成立 ✓ ✗
    → 每次跑 e2e 都会**各多一行**（提交建 1 个 Job + 1 个 JobSnapshot ✓ ✓）
    → 差值**一直保持 1** ✓ ✓ → 但**重复跑**之后**谁也不保证** ✓ ✗
    → 循环到**真的错开为止** ✓ ✓ → **幂等** ✓ ✓ → **不管库是干净的还是跑过十遍的** ✓ ✓

    ⚠️ **别删这个函数** ✓ ✗ —— 删了 e2e 就**又变成假绿**了 ✓ ✗
    """
    created = 0
    for _ in range(20):  # ⚠️ **上限** ✓ ✓ —— 不许无限循环 ✓ ✓
        n_jobs = db.query(Job).count()
        n_snaps = db.query(JobSnapshot).count()
        if n_jobs > n_snaps:
            return created
        db.add(Job(
            user_id=user.id,
            job_name=f"{ID_DRIFT_JOB_NAME} #{n_jobs + 1}",
            company_name=COMPANY_NAME,
            content=JD,
        ))
        db.commit()
        created += 1
    return created


def ensure_candidates(db, user) -> dict:
    """造**两个待审候选词** ✓ ✓ —— 词表治理的写操作要有东西可点 ✓ ✓

    ## 为什么必须是「待审」✓ ✓

    候选池页面默认只看 `status=pending` ✓ ✓
    → 候选不是 pending ✓ ✗ → **页面里看不见** ✓ ✗ → 用例没法点 ✓ ✗

    ## 为什么每个词**只造一条** ✓ ✓

    approve / reject **都只改状态** ✓ ✓ → **同一个词点两次** ✓ ✗
    → 第二次就**找不到它了** ✓ ✗ → **两条用例会互相踩** ✓ ✗
    → 所以**两个不同的词** ✓ ✓ → **互不干扰** ✓ ✓

    ⚠️ **这依赖 e2e 用自己的库** ✓ ✓ —— 库每次重建 ✓ ✓
    → 所以这里**清掉重名的那几条** ✓ ✓ → **每次都是干净的两条** ✓ ✓

    ⚠️ **只有快档会调它** ✓ ✓ —— 由 `E2E_SEED_CANDIDATES=1` 控制 ✓ ✓
    → @live 档跑在**开发库**上 ✓ ✗ → 不该往那儿塞候选 ✓ ✓
    """
    out = {}
    for key, name in (
        ("approve", CANDIDATE_FOR_APPROVE),
        ("reject", CANDIDATE_FOR_REJECT),
    ):
        db.query(TagCandidatePool).filter(
            TagCandidatePool.tag_name == name
        ).delete()
        c = TagCandidatePool(
            tag_name=name,
            tag_desc=f"E2E 冒烟 · 用来测「{key}」的候选词",
            category="E2E",
            source_type="jd",
            status="pending",
        )
        db.add(c)
        db.flush()
        out[key] = c.id
    db.commit()
    return out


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
            # ⚠️ **档位线必须与当前 γ 成对** ✓ ✓ —— 生产默认 γ 已是 `coverage_product`
            #   （2026-12-15 签字）⇒ 拿现制线 80/60/40 去配它，就是
            #   `app/core/band_lines.py` 守卫要拦的**半开** ⇒ 种子自己不能犯这个错 ✓ ✓
            #   ⇒ 这里从登记表取**该 γ 的配对线** ✓ ✓（守卫判定：1e-6 逐位相等）。
            band_thresholds=PAIRED_BAND_LINES[settings.SCALE_RECAL_VARIANT],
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

        # ⚠️ **落库之后**再错开 ✓ ✓ —— **顺序要紧** ✓ ✓
        # → 种子自己这份报告**建了一个 JobSnapshot** ✓ ✗
        # → 如果**先**错开再落库 ✓ ✗ → 差值被**填平** ✓ ✗ → 又变成**假绿** ✓ ✗
        ensure_id_drift(db, user)

        # ⚠️ **候选词只给「快档」种** ✓ ✓ —— 开关控制 ✓ ✓
        # → @live 档跑在**开发库**上 ✓ ✗（那边没有 e2e 专用库 ✓ ✓）
        # → 候选词**用不上** ✓ ✓（live spec 不测写操作 ✓ ✓）
        # → 不种的话**开发库会多两条待审候选** ✓ ✗ → **污染** ✓ ✗
        candidates = {}
        if os.environ.get("E2E_SEED_CANDIDATES") == "1":
            candidates = ensure_candidates(db, user)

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
            # ⚠️ **候选词的 id** ✓ ✓ —— 词表治理的写操作用例要用 ✓ ✓
            # → 没开开关时是 `null` ✓ ✓ → 那两条用例会**明确报错** ✓ ✓（而不是莫名其妙地失败 ✓ ✗）
            "candidate_for_approve": candidates.get("approve"),
            "candidate_for_reject": candidates.get("reject"),
            "candidate_name_for_approve": CANDIDATE_FOR_APPROVE,
            "candidate_name_for_reject": CANDIDATE_FOR_REJECT,
        }
        # ⚠️ **只往 stdout 打这一行 JSON** ✓ ✓ —— 别的输出走 stderr ✓ ✓
        # → 调用方好解析 ✓ ✓（人读也读得懂 ✓ ✓）
        print(json.dumps(out, ensure_ascii=False))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
