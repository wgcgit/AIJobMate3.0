"""重跑窗口的缓存命中判定 —— PRD §性能与成本

PRD §性能与成本：「单任务模型调用超过 **40** 次时，**该次评分不写缓存**，
并在报告快照中标记 `high_cost=true`。」

标记那半边在落库时就做完了（`persist_analysis` 写 `high_cost=1`）。
这一层测的是**另一半**：高成本的那份快照**不能**被当成缓存命中直接返回 ——
否则下一次同样的输入会白拿一次 45 次调用的结果，既不重算也不计费。

判定必须是纯函数（不碰数据库）——
这样不需要建数据库测试基座就能测。
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.models.analysis import ReportSnapshot
from app.schemas.analysis import AnalysisRequest
from app.services.persistence import is_rerun_cache_hit


def _snap(high_cost=0, age_seconds=60):
    """造一份假的报告快照 —— 只带被读的字段。"""
    created = datetime.now() - timedelta(seconds=age_seconds)
    return SimpleNamespace(created_at=created, high_cost=high_cost)


class TestIsRerunCacheHit:

    def test_none_snapshot_is_not_hit(self):
        """没有快照 —— 没有东西可当缓存。"""
        assert is_rerun_cache_hit(None, 0.0) is False

    def test_missing_created_at_is_not_hit(self):
        """老快照没有时间戳 —— 判不出在不在窗口内，不能算命中。"""
        snap = SimpleNamespace(created_at=None, high_cost=0)
        assert is_rerun_cache_hit(snap, 0.0) is False

    def test_outside_window_is_not_hit(self):
        """窗口外的快照 —— 早于窗口起点。"""
        snap = _snap(high_cost=0, age_seconds=7200)
        window_start = (datetime.now() - timedelta(seconds=3600)).timestamp()
        assert is_rerun_cache_hit(snap, window_start) is False

    def test_inside_window_normal_cost_is_hit(self):
        """窗口内、调用次数没超 40 —— 正常缓存命中，直接返回不重算。"""
        snap = _snap(high_cost=0, age_seconds=60)
        window_start = (datetime.now() - timedelta(seconds=3600)).timestamp()
        assert is_rerun_cache_hit(snap, window_start) is True

    def test_inside_window_high_cost_is_not_hit(self):
        """PRD §性能与成本 的核心一条：超过 40 次调用的评分**不写缓存**。

        报告快照本身照写（带 `high_cost=true` 标记），
        但它不再被当成缓存命中直接返回 —— 下次同样的输入要重新算。
        """
        snap = _snap(high_cost=1, age_seconds=60)
        window_start = (datetime.now() - timedelta(seconds=3600)).timestamp()
        assert is_rerun_cache_hit(snap, window_start) is False

    def test_high_cost_truthy_flag_is_not_hit(self):
        """`high_cost` 存的是整数 0/1 —— 任何真值都算高成本。"""
        snap = _snap(high_cost=2, age_seconds=60)
        window_start = (datetime.now() - timedelta(seconds=3600)).timestamp()
        assert is_rerun_cache_hit(snap, window_start) is False

    def test_missing_high_cost_attribute_treated_as_normal(self):
        """老数据没有这个字段 —— 视为未超阈值，按普通缓存命中处理。"""
        snap = SimpleNamespace(created_at=datetime.now())
        window_start = (datetime.now() - timedelta(seconds=3600)).timestamp()
        assert is_rerun_cache_hit(snap, window_start) is True


# ---------------------------------------------------------------- API 接线


class _StubQuery:
    """假查询 —— 过滤条件一律忽略，只按给定结果返回。"""

    def __init__(self, result):
        self._result = result

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self._result


class _StubDb:
    """假 session —— 够提交接口走完「命中缓存」与「重新提交」两条路。"""

    def __init__(self, snapshot):
        self._snapshot = snapshot
        self._next_id = 0
        self.added = []

    def query(self, model):
        if model is ReportSnapshot:
            return _StubQuery(self._snapshot)
        return _StubQuery(None)

    def add(self, obj):
        self.added.append(obj)
        self._next_id += 1
        obj.id = self._next_id

    def flush(self):
        pass

    def commit(self):
        pass


class TestApiRerunCacheWiring:
    """API 层的接线：窗口判断必须走 `is_rerun_cache_hit`。

    纯函数测对了还不够 —— 接线漏了（比如仍然只看时间窗），
    高成本的那次评分照样会被当成缓存直接返回。
    """

    def _post(self, snapshot, monkeypatch):
        import asyncio

        from app.api.v1 import analysis as api_analysis

        # 后台任务不跑（它要自己开真数据库 session）
        # —— 协程要 close 掉，不然留下 "never awaited" 的告警
        def _no_task(coro, *a, **k):
            coro.close()
            return None

        monkeypatch.setattr(asyncio, "create_task", _no_task)
        db = _StubDb(snapshot)
        payload = AnalysisRequest(jd_content="职" * 200, resume_content="简历" * 50)
        user = SimpleNamespace(id=1)
        resp = asyncio.run(
            api_analysis.create_analysis(payload, None, db, user)
        )
        # 提交接口会往全局任务表里塞一条 —— 用完清掉，别污染别的用例
        api_analysis._TASKS.pop(resp.idempotent_key, None)
        return resp

    def _snap(self, high_cost=0):
        return SimpleNamespace(
            created_at=datetime.now(),
            high_cost=high_cost,
            job_snapshot_id=42,
        )

    def test_high_cost_snapshot_is_not_served_from_cache(self, monkeypatch):
        """PRD §性能与成本：超过 40 次调用的那次评分不写缓存 ——
        下次同样的输入要重新算，不能返回 cached=True。"""
        resp = self._post(self._snap(high_cost=1), monkeypatch)
        assert resp.cached is False

    def test_normal_snapshot_is_served_from_cache(self, monkeypatch):
        """普通快照仍然按重跑窗口命中 —— 不重算、不重复计费。"""
        resp = self._post(self._snap(high_cost=0), monkeypatch)
        assert resp.cached is True
        assert resp.job_id == 42
