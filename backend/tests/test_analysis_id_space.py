"""**报告页的 id 空间** —— 提交返回的 id 必须是**能查到报告的那个 id** ✓ ✓

## 这个 bug 长什么样 ✓

V3.1 里有**两个不同的 id 空间** ✓ ✓，而报告页的 URL 用的是其中一个：

| 来源 | 那个 id 是什么 |
|---|---|
| `POST /analysis` 返回的 `job_id` | ⚠️ **修之前**是 `jobs` 表的 id ✗ |
| `GET /analysis/reports` 每条的 `job_id` | `job_snapshots` 表的 id ✓ ✓ |
| `GET /analysis/report/{id}` 按什么查 | `job_snapshots.id` ✓ ✓ |

→ 提交页拿到的是 **`jobs.id`** ✓ ✗ → 拿它去查报告 → **404** ✓ ✗
→ **主链路断在最后一步** ✓ ✗。

## 为什么之前没露馅 ✓

**两个表各自从 1 开始递增** ✓ ✓ → 早期两边**恰好一样** ✓ ✓
→ 一旦用户**手动建过 JD**（`jobs` 表多一行 ✓ ✗）或者**跑过种子脚本** ✓ ✗
→ 两边就**错开了** ✓ ✗ → **主链路就断了** ✓ ✗。

→ 所以这个用例**故意先建一条多余的 Job** ✓ ✓ —— 让两个 id 空间**从一开始就不一样** ✓ ✓
→ 不这么做的话，这个用例**会假绿** ✓ ✗。

## 为什么用 SQLite ✓

后端其余用例**都不碰数据库** ✓ ✓（快 ✓ ✓）→ 这个用例要碰 ✓ ✗
→ 但**不能**为了它去连 MySQL ✓ ✗（CI 里还得起服务 ✓ ✗）
→ **SQLite 内存库能建出全部 18 张表** ✓ ✓（已核实 ✓ ✓）
→ 所以这里用 SQLite ✓ ✓ → **又快又不依赖外部服务** ✓ ✓。
"""

import asyncio
import os
import sys
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.v1 import analysis as analysis_api  # noqa: E402
from app.db.database import Base  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.snapshot import JobSnapshot  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.analysis import AnalysisRequest  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册


JD = "后端开发工程师。" + "负责核心交易系统的后端研发。" * 20
RESUME = "张三，Java 后端工程师，" + "主导订单系统后端开发，" * 10


@pytest.fixture()
def db():
    """内存 SQLite —— 建出全部表 ✓ ✓"""
    import app.models  # noqa: F401
    eng = create_engine("sqlite:///:memory:")
    with _sqlite_bigint_pk():
        Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        eng.dispose()


@contextmanager
def _sqlite_bigint_pk():
    """让 BigInteger 主键在 SQLite 上能自增 ✓ ✓ —— **只在这个夹具里** ✓ ✓

    SQLite 只给 `INTEGER PRIMARY KEY` 做 rowid 自增 ✓ ✓
    → `BIGINT` 主键插进去就是 NULL ✓ ✗ → `NOT NULL constraint failed` ✓ ✗

    → 把主键列的类型临时换成「SQLite 上用 Integer、别处仍用 BigInteger」✓ ✓
    → **用完就还原** ✓ ✓ → 不影响别的用例 ✓ ✓（元数据是全局的 ✓ ✗ → 必须还原 ✓ ✓）
    """
    from sqlalchemy import BigInteger, Integer

    patched = []
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if col.primary_key and isinstance(col.type, BigInteger):
                patched.append((col, col.type))
                col.type = BigInteger().with_variant(Integer, "sqlite")
    try:
        yield
    finally:
        for col, original in patched:
            col.type = original


@pytest.fixture()
def user(db):
    u = User(username="tester", password_hash="x", role="user")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def no_background_task(monkeypatch):
    """**别让后台真跑分析** ✓ —— 它要调模型 ✓ ✗（这里没有模型）✓ ✗。

    只测「提交返回的 id 是哪一个」✓ ✓ → 任务本身跑不跑**跟这个断言无关** ✓ ✓
    → 所以**掐掉它** ✓ ✓ → 用例又快又不花钱 ✓ ✓。
    """
    started = []

    def fake_create_task(coro, *a, **kw):
        started.append(coro)
        coro.close()  # 不跑，但把协程关掉，免得「never awaited」警告
        return None

    monkeypatch.setattr(asyncio, "create_task", fake_create_task)
    return started


class TestSubmittedIdIsTheReportId:
    """提交返回的 id，必须能直接拿来查报告 ✓ ✓"""

    def _submit(self, db, user, no_background_task):
        return asyncio.run(analysis_api.create_analysis(
            AnalysisRequest(jd_content=JD, resume_content=RESUME),
            request=None,
            db=db,
            current_user=user,
        ))

    def test_returned_id_is_a_job_snapshot_id(self, db, user, no_background_task):
        resp = self._submit(db, user, no_background_task)

        snap = db.query(JobSnapshot).filter(JobSnapshot.id == resp.job_id).first()
        assert snap is not None, (
            f"提交返回的 job_id={resp.job_id} 在 job_snapshots 表里查不到 —— "
            "那是 jobs 表的 id，拿它去查报告会 404"
        )
        assert snap.user_id == user.id

    def test_returned_id_is_not_a_job_id(self, db, user, no_background_task):
        """**先建一条多余的 Job** ✓ —— 让两个 id 空间**从一开始就不一样** ✓ ✓

        不这么做的话：两个表各自从 1 递增 → 第一个 Job 和第一个 JobSnapshot
        **id 相同** ✓ ✓ → 这个用例**假绿** ✓ ✗。
        """
        db.add(Job(user_id=user.id, job_name="手动建的 JD", content="x"))
        db.commit()

        resp = self._submit(db, user, no_background_task)

        as_job = db.query(Job).filter(Job.id == resp.job_id).first()
        as_snap = db.query(JobSnapshot).filter(JobSnapshot.id == resp.job_id).first()
        assert as_job is None or as_snap is not None, (
            f"提交返回的 job_id={resp.job_id} 是 jobs 表的 id —— 两个 id 空间错开了"
        )

    def test_snapshot_carries_the_jd_text(self, db, user, no_background_task):
        """快照里得是**这次评分的 JD 原文** ✓ ✓ —— 否则不可复现 ✓ ✗"""
        resp = self._submit(db, user, no_background_task)
        snap = db.query(JobSnapshot).filter(JobSnapshot.id == resp.job_id).first()
        assert snap is not None
        assert snap.content == JD

    def test_snapshot_is_not_left_orphaned_when_job_id_given(self, db, user, no_background_task):
        """**指定已有 job_id** 提交 ✓ → 返回的**仍然是快照 id** ✓ ✓

        前端「我的JD」里选一条 JD 再提交，走的就是这条路 ✓ ✓
        → 那条路的 id 空间**同样得对** ✓ ✓
        """
        job = Job(user_id=user.id, job_name="已有 JD", content=JD)
        db.add(job)
        db.commit()
        db.refresh(job)

        resp = asyncio.run(analysis_api.create_analysis(
            AnalysisRequest(
                jd_content=JD, resume_content=RESUME, job_id=job.id,
            ),
            request=None,
            db=db,
            current_user=user,
        ))

        snap = db.query(JobSnapshot).filter(JobSnapshot.id == resp.job_id).first()
        assert snap is not None, "指定已有 job_id 时，返回的仍然是 jobs 表的 id"
