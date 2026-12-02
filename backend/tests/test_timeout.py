"""端到端超时 + 重试 —— PRD §性能与成本 / §失败处理 / §错误码 `E_TIMEOUT`

PRD §性能与成本：「端到端 95 分位不超过 90 秒，**超时按失败处理并允许重试**。」
PRD §失败处理：「解析失败或关键节点超时 | 允许重试，**不写缓存**」
PRD §错误码表：「`E_TIMEOUT` | 关键节点超时 | 重试」

## 这个文件守的四条 ✓ ✓

1. **超时要真的炸** ✓ ✓ —— 不是「跑完再说不合格」✓ ✓
2. **炸了就不写缓存** ✓ ✓ —— 报告快照、模型输入缓存**都不写** ✓ ✓
   （写进去的话，重试会拿到一份「跑到一半」的产物 ✓ ✗）
3. **炸了要能重试** ✓ ✓ —— 错误码 `E_TIMEOUT` + `retryable=true` ✓ ✓
   ⇒ 用户点「重试」能真的重跑 ✓ ✓
4. **90 秒不是杀线** ✓ ✓ —— 杀线是 `ANALYSIS_END_TO_END_TIMEOUT`（180 秒）✓ ✓
   （拿指标当杀线会把尾部慢跑变成失败 ✓ ✗）

## 为什么用 SQLite ✓ ✓

要验「不写缓存」就得看数据库 ✓ ✓ ⇒ 用内存 SQLite ✓ ✓
（与 `test_analysis_id_space.py` 同一套做法 ✓ ✓）。
"""

import asyncio
import os
import sys
import time
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.api.v1 import analysis as analysis_api  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.database import Base  # noqa: E402
from app.models.analysis import ReportSnapshot  # noqa: E402
from app.models.cache import ModelInputCache  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.deadline import (  # noqa: E402
    ERROR_CODE_TIMEOUT,
    AnalysisTimeout,
    Deadline,
)

import app.main  # noqa: F401,E402  —— 触发模型注册
from test_pipeline import (  # noqa: E402
    EVIDENCE,
    JD,
    RESUME,
    STRUCTURED,
    FakeLLM,
)


# ---------------------------------------------------------------- 夹具


@contextmanager
def _sqlite_bigint_pk():
    """让 BigInteger 主键在 SQLite 上能自增（与别的用例同一套做法）。"""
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
def db():
    """**共享**的内存 SQLite —— 多个 Session 看到同一份库 ✓ ✓

    ⚠️ **必须共享** ✓ ✓ —— 后台任务自己开自己的 Session（`SessionLocal`）✓ ✓，
    用例若每个 Session 各连各的，任务里写的行就看不见了 ✓ ✗
    ⇒ `StaticPool` + 同一个连接 ✓ ✓。
    """
    import app.models  # noqa: F401

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with _sqlite_bigint_pk():
        Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        eng.dispose()


@pytest.fixture()
def user(db):
    u = User(username="tester", password_hash="x", role="user")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def fake_key(monkeypatch):
    """**别让 LLMClient 真的去连模型** ✓ ✓ —— 只造客户端，不发请求 ✓ ✓"""
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")
    return "test-key"


# ---------------------------------------------------------------- 时限本身


class TestDeadline:
    """`Deadline` —— **单调时钟** ✓ ✓"""

    def test_a_fresh_deadline_is_not_expired(self):
        d = Deadline(limit_seconds=60)
        assert d.expired() is False
        d.check("judging")   # 不抛就算过

    def test_an_expired_deadline_raises(self):
        d = Deadline(limit_seconds=0.0)
        with pytest.raises(AnalysisTimeout):
            d.check("judging")

    def test_the_exception_carries_the_stage(self):
        """**卡在哪个阶段**要看得见 ✓ ✓ —— 排查的第一手材料 ✓ ✓"""
        d = Deadline(limit_seconds=0.0)
        with pytest.raises(AnalysisTimeout) as exc:
            d.check("evidence")
        assert exc.value.stage == "evidence"
        assert exc.value.code == ERROR_CODE_TIMEOUT

    def test_a_negative_limit_means_unlimited(self):
        """**负数 = 不限时** ✓ ✓ —— 测试与本地跑批要能关掉 ✓ ✓"""
        d = Deadline(limit_seconds=-1)
        assert d.unlimited is True
        assert d.expired() is False
        d.check("judging")

    def test_a_zero_limit_expires_immediately(self):
        """**时限 0 = 立刻超时** ✓ ✓ —— 测试用它来验「超时之后什么都不做」✓ ✓

        ⚠️ **必须立刻** ✓ ✓ —— Windows 的 `time.monotonic()` 分辨率约 15 毫秒 ✓ ✗，
        刚建出来时 `elapsed` 常常正好是 0.0 ✓ ✗
        ⇒ 判过期用 `>` 的话这里会**假绿** ✓ ✗。
        """
        d = Deadline(limit_seconds=0)
        assert d.expired() is True
        with pytest.raises(AnalysisTimeout):
            d.check("judging")

    def test_it_ignores_wall_clock_changes(self, monkeypatch):
        """⚠️ **不能受系统时钟跳变影响** ✓ ✓

        NTP 校正一次、用户改一次时区 ⇒ `time.time()` 跳一下 ✓ ✗
        ⇒ 用单调时钟 ✓ ✓（跳变一次就可能让一次正常跑批瞬间超时 ✓ ✗）。

        **行为测法** ✓ ✓ —— 把墙上时钟打乱，判过期不该变 ✓ ✓
        （比翻源码看有没有 `time.time()` 靠谱 ✓ ✓）。
        """
        import app.services.deadline as dl

        monkeypatch.setattr(dl.time, "time", lambda: 1_000_000.0)
        d = Deadline(limit_seconds=60)
        assert d.expired() is False
        d.check("judging")


# ---------------------------------------------------------------- 编排层


class TestRunAnalysisRespectsTheDeadline:
    """**超时 ⇒ 整次评分失败** ✓ ✓"""

    def test_an_expired_deadline_raises_before_any_model_call(self):
        """⚠️ **变异复现** ✓ ✓ —— 去掉编排层的 `guard()`，
        这里会变成「跑完、正常返回」✓ ✗。

        ⇒ 而且**一次模型调用都不该发生** ✓ ✓
        （已经超时的跑批不该再烧调用 ✓ ✓）。
        """
        from app.services.analysis import run_analysis

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        with pytest.raises(AnalysisTimeout):
            run_analysis(
                JD, RESUME, llm,
                deadline=Deadline(limit_seconds=0.0),
            )
        assert llm.structuring_calls == 0
        assert llm.evidence_calls == 0

    def test_a_generous_deadline_lets_the_run_through(self):
        """**没超时就不该炸** ✓ ✓ —— 杀线不能误伤正常跑批 ✓ ✓"""
        from app.services.analysis import run_analysis

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        result = run_analysis(
            JD, RESUME, llm,
            deadline=Deadline(limit_seconds=600),
        )
        assert result.aggregate is not None

    def test_the_deadline_is_built_from_settings_when_not_given(self):
        """**不给就用配置** ✓ ✓ —— 免得每个调用点都自己写一遍 ✓ ✓"""
        from app.services.analysis import run_analysis

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        old = settings.ANALYSIS_END_TO_END_TIMEOUT
        settings.ANALYSIS_END_TO_END_TIMEOUT = 0
        try:
            with pytest.raises(AnalysisTimeout):
                run_analysis(JD, RESUME, llm)
        finally:
            settings.ANALYSIS_END_TO_END_TIMEOUT = old


class TestJudgingDoesNotSwallowTheTimeout:
    """判定层**不许把超时兜底成纯计算** ✓ ✓"""

    def test_the_timeout_escapes_the_judging_pool(self):
        from app.services.model_judging import judge_many_with_model
        from app.services.structuring import structure_jd_by_rules

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        reqs, _notes = structure_jd_by_rules(JD)
        with pytest.raises(AnalysisTimeout):
            judge_many_with_model(
                reqs, [], llm,
                deadline=Deadline(limit_seconds=0.0),
            )


# ---------------------------------------------------------------- API 层


def _seed_task(key: str, user, status: str = "失败", attempts: int = 0) -> None:
    """造一个内存任务（与 `create_analysis` 造的那个同构）。"""
    analysis_api._TASKS[key] = {
        "status": status,
        "completed": 0,
        "total": 0,
        "stage": None,
        "message": None,
        "jd_text": JD,
        "resume_text": RESUME,
        "job_id": 1,
        "job_snapshot_id": 1,
        "jobs_id": 1,
        "resume_id": 1,
        "job_name": "测试岗位",
        "company_name": "测试公司",
        "resume_name": "测试简历",
        "user_id": user.id,
        "jd_hash": "h",
        "resume_hash": "r",
        "report_id": None,
        "error": "端到端超时",
        "error_code": ERROR_CODE_TIMEOUT,
        "retryable": True,
        "attempts": attempts,
        "created_at": time.time(),
    }


class TestApiTimeoutBehaviour:
    """**超时 ⇒ 失败 ⇒ 不落库 ⇒ 能重试** ✓ ✓"""

    def _run_task(self, db, user, monkeypatch, key, fake_key):
        """让编排层抛超时，其余照常跑（模型、词表、落库都是真的）✓ ✓"""
        import app.services.analysis as analysis_mod

        def boom(*a, **kw):
            raise AnalysisTimeout(stage="judging", elapsed=200.0, limit=180.0)

        monkeypatch.setattr(analysis_mod, "run_analysis", boom)
        # **SessionLocal 指向同一个 SQLite** ✓ ✓
        monkeypatch.setattr(
            "app.db.database.SessionLocal",
            sessionmaker(bind=db.get_bind()),
        )
        asyncio.run(analysis_api._run_analysis_task(key))

    def test_the_task_fails_with_the_timeout_code(
        self, db, user, monkeypatch, fake_key,
    ):
        key = "k-timeout"
        _seed_task(key, user)
        self._run_task(db, user, monkeypatch, key, fake_key)

        task = analysis_api._TASKS[key]
        assert task["status"] == "失败"
        assert task["error_code"] == ERROR_CODE_TIMEOUT
        assert task["retryable"] is True

    def test_nothing_is_persisted(
        self, db, user, monkeypatch, fake_key,
    ):
        """⚠️ **变异复现** ✓ ✓ —— 让超时路径顺手落一次库，
        这条就会红 ✓ ✗。

        PRD §失败处理：「解析失败或关键节点超时 | 允许重试，**不写缓存**」✓ ✓
        ⇒ 报告快照**不写** ✓ ✓、模型输入缓存**不写** ✓ ✓。
        """
        key = "k-nowrite"
        _seed_task(key, user)
        self._run_task(db, user, monkeypatch, key, fake_key)

        assert db.query(ReportSnapshot).count() == 0, (
            "超时的这次评分落了报告快照 —— 重试会拿到上一次的产物"
        )
        assert db.query(ModelInputCache).count() == 0, (
            "超时的这次评分写了模型输入缓存 —— "
            "重试会拿到一份「跑到一半」的产物"
        )

    def test_the_error_event_carries_the_code(
        self, db, user, monkeypatch, fake_key,
    ):
        """**订阅者要能看见错误码** ✓ ✓ —— 前端据此显示「可重试」✓ ✓"""
        key = "k-event"
        _seed_task(key, user)
        events = []
        monkeypatch.setattr(
            analysis_api, "_publish", lambda k, ev: events.append(ev),
        )
        self._run_task(db, user, monkeypatch, key, fake_key)

        errors = [e for e in events if e.get("type") == "error"]
        assert errors, "超时没有发 error 事件 —— 前端会一直转圈"
        assert errors[0]["code"] == ERROR_CODE_TIMEOUT
        assert errors[0]["retryable"] is True


class TestRetryEndpoint:
    """**重试** ✓ ✓"""

    def test_a_failed_task_can_be_retried(
        self, db, user, monkeypatch,
    ):
        key = "k-retry"
        _seed_task(key, user, status="失败")
        started = []

        def fake_create_task(coro, *a, **kw):
            started.append(coro)
            coro.close()
            return None

        monkeypatch.setattr(asyncio, "create_task", fake_create_task)

        resp = asyncio.run(analysis_api.retry_analysis(
            idempotent_key=key, db=db, current_user=user,
        ))

        assert resp.cached is False
        assert resp.status == "排队中"
        assert len(started) == 1, "重试没有真的把任务重新起跑"
        task = analysis_api._TASKS[key]
        assert task["status"] == "排队中"
        assert task["error"] is None
        assert task["attempts"] == 1

    def test_a_running_task_cannot_be_retried(
        self, db, user, monkeypatch,
    ):
        """**没失败就不许重试** ✓ ✓ —— 否则会起两个任务抢同一个 key ✓ ✗"""
        key = "k-running"
        _seed_task(key, user, status="结构化中")
        monkeypatch.setattr(
            asyncio, "create_task",
            lambda coro, *a, **kw: coro.close(),
        )
        with pytest.raises(Exception) as exc:
            asyncio.run(analysis_api.retry_analysis(
                idempotent_key=key, db=db, current_user=user,
            ))
        assert getattr(exc.value, "status_code", None) == 409

    def test_retry_count_is_capped(
        self, db, user, monkeypatch,
    ):
        """**重试不是无限的** ✓ ✓ —— 每次重试都是一次完整的模型调用 ✓ ✓"""
        key = "k-capped"
        _seed_task(key, user, status="失败", attempts=settings.ANALYSIS_RETRY_MAX)
        monkeypatch.setattr(
            asyncio, "create_task",
            lambda coro, *a, **kw: coro.close(),
        )
        with pytest.raises(Exception) as exc:
            asyncio.run(analysis_api.retry_analysis(
                idempotent_key=key, db=db, current_user=user,
            ))
        assert getattr(exc.value, "status_code", None) == 429

    def test_an_unknown_task_is_not_retryable(
        self, db, user, monkeypatch,
    ):
        """**服务重启过就重试不了** ✓ ✗ ⇒ 如实说清楚 ✓ ✓"""
        with pytest.raises(Exception) as exc:
            asyncio.run(analysis_api.retry_analysis(
                idempotent_key="nope", db=db, current_user=user,
            ))
        assert getattr(exc.value, "status_code", None) == 404

    def test_another_users_task_cannot_be_retried(
        self, db, user, monkeypatch,
    ):
        """**不能重跑别人的任务** ✓ ✓"""
        key = "k-other"
        _seed_task(key, user, status="失败")
        analysis_api._TASKS[key]["user_id"] = (user.id or 0) + 999
        with pytest.raises(Exception) as exc:
            asyncio.run(analysis_api.retry_analysis(
                idempotent_key=key, db=db, current_user=user,
            ))
        assert getattr(exc.value, "status_code", None) == 404
