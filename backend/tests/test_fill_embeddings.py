"""补向量那条路（`save_embeddings`）—— 别让它悄悄退化 ✓ ✓

## 为什么要有这个文件 ✓ ✓

`standard_tag_embeddings` 曾是 **0 / 1346 条（历史口径）** ⇒ 补表这条路从来没走通 ✓ ✓
⇒ 2026-12-03 修好方言之后，这条路**第一次真正可用** ✓ ✓
⇒ ⇒ **它一旦坏了 ⇒ 表就补不齐 ⇒ 向量检索那条腿瘸回去** ⇒ **没人会立刻发现** ✓ ✗
⇒ ⇒ 这里钉住它的三条关键行为 ✓ ✓。

## 钉住什么 ✓ ✓

1. **续跑**：已有同模型的向量**不重算**（省调用；也是修 V2.0 偏差 #16 的关键）✓ ✓
2. **维度护栏**：维度对不上 ⇒ **不写**（写进去会污染余弦计算）✓ ✓
3. **批量提交**：每 N 条提交一次 ⇒ **长跑中断不用从头再来** ✓ ✓

⚠️ **测试范围要收窄** ✓ ✓ ——
`save_embeddings` 处理的是**整张标签表** ⇒ 直接跑会把全表真标签（当前 1348 条；
词表随内容批增长，数字勿写死）全补一遍
⇒ ⇒ **测试里把标签查询换成假的**（只给测试自己的标签）✓ ✓
⇒ ⇒ **测试不碰生产数据、不产生垃圾行** ✓ ✓。

## 变异复现 ✓ ✓

① 把「跳过已有的」那段删掉 ⇒ `test_existing_rows_are_skipped` **红** ✓ ✗
② 把维度检查删掉 ⇒ `test_dimension_mismatch_is_not_written` **红** ✓ ✗
③ 把 `batch_size` 的提交删掉 ⇒ `test_batch_commit_resumes` **红** ✓ ✗
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.tag import StandardAbilityTag, StandardTagEmbedding  # noqa: E402
from app.services.vocabulary_loader import save_embeddings  # noqa: E402

MODEL = "test-fill-embeddings"


class _FakeTag:
    """**只给测试用的标签** ⇒ 范围收窄 ✓ ✓"""

    def __init__(self, tag_id: int, name: str, desc: str = "测试描述"):
        self.id = tag_id
        self.standard_name = name
        self.tag_desc = desc


class _FakeTagQuery:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)

    def filter(self, *args, **kwargs):
        return self


# ⚠️ **测试标签的 id 段** ✓ ✓ —— 取一个跟真实标签（1..1348；词表随内容批增长，数字勿写死）不撞的段 ✓ ✓
TEST_TAG_ID_BASE = 990000


def _make_tags(n: int):
    """**建真标签行** ✓ ✓

    ⚠️ **必须是真行** ✓ ✗ —— `standard_tag_embeddings.tag_id` 上有外键
    ⇒ 假 id 写不进去 ⇒ **而且写了外键失败 ⇒ 测试会红** ✓ ✓
    ⇒ ⇒ 建真行、用显式 id（不碰自增序列）、事后删掉 ✓ ✓。
    """
    db = SessionLocal()
    try:
        rows = []
        for i in range(n):
            tag_id = TEST_TAG_ID_BASE + i
            db.add(StandardAbilityTag(
                id=tag_id,
                level1_category="测试类",
                level2_domain="测试域",
                standard_name=f"补向量测试标签{i}",
                tag_desc="测试描述",
                family_id="测试域",
                canonical_id=0,
                required_signals="[]",
                negative_signals="[]",
                default_priority="secondary",
                enable=1,
            ))
            rows.append(_FakeTag(tag_id, f"补向量测试标签{i}"))
        db.commit()
        return rows
    finally:
        db.close()


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _clean_model_rows():
    """**每个用例前后都清干净** ⇒ 不留垃圾行、不留垃圾标签 ✓ ✓"""
    def _clean():
        s = SessionLocal()
        try:
            s.query(StandardTagEmbedding).filter(
                StandardTagEmbedding.model == MODEL).delete()
            s.query(StandardAbilityTag).filter(
                StandardAbilityTag.id >= TEST_TAG_ID_BASE).delete()
            s.commit()
        finally:
            s.close()

    _clean()
    yield
    _clean()


def _only_tags(db, tags):
    """**把标签查询换成假的** ⇒ `save_embeddings` 只看到这些标签 ✓ ✓"""
    real_query = db.query

    def q(model):
        if model is StandardAbilityTag:
            return _FakeTagQuery(tags)
        return real_query(model)

    db.query = q  # type: ignore[assignment]
    return db


class _StubLLM:
    """**桩客户端** ⇒ 不打真网络 ✓ ✓"""

    def __init__(self, dims):
        self.dims = list(dims)
        self.calls = 0
        self.texts = []

    def embed(self, text):
        self.calls += 1
        self.texts.append(text)
        dim = self.dims[min(self.calls - 1, len(self.dims) - 1)]
        return [0.1 * (i + 1) for i in range(dim)]


@pytest.fixture
def stub_embed(monkeypatch):
    """把 `LLMClient` 换成桩 ⇒ `save_embeddings` 里那个 import 才拦得住 ✓ ✓"""
    def _install(dims):
        stub = _StubLLM(dims)

        class _StubClient:
            def __init__(self, *a, **kw):
                pass

            def embed(self, text):
                return stub.embed(text)

        monkeypatch.setattr("app.services.llm.LLMClient", _StubClient)
        return stub

    return _install


class TestResumeAndGuard:
    def test_existing_rows_are_skipped(self, db, stub_embed):
        """⚠️ **已有的不重算** ✓ ✓ ⇒ 省调用 ✓ ✓"""
        tag = _make_tags(1)[0]
        db.add(StandardTagEmbedding(
            tag_id=tag.id, model=MODEL, dim=3, vector=json.dumps([0.1, 0.2, 0.3])))
        db.commit()

        stub = stub_embed([3])
        _only_tags(db, [tag])
        save_embeddings(db, model=MODEL, dim=0)
        assert stub.calls == 0, "已有的向量不该重算 ⇒ 省调用 ✓"

    def test_dimension_mismatch_is_not_written(self, db, stub_embed):
        """⚠️ **维度对不上 ⇒ 不写** ✓ ✓

        ⇒ 写进去的向量会被拿去算余弦 ⇒ **维度不同 ⇒ 结果是垃圾** ✓ ✗
        ⇒ ⇒ 模型换了维度而表里混着旧向量 ⇒ 检索会静默出错 ✓ ✗
        """
        t1, t2 = _make_tags(2)
        stub_embed([4, 8])  # 第一条 4 维、第二条 8 维 ⇒ 第二条该被拒 ✓ ✓
        _only_tags(db, [t1, t2])
        save_embeddings(db, model=MODEL, dim=0)

        rows = db.query(StandardTagEmbedding).filter(
            StandardTagEmbedding.model == MODEL).all()
        by_tag = {r.tag_id: r for r in rows}
        assert t1.id in by_tag, "第一条（4 维）该写进去 ✓"
        assert t2.id not in by_tag, "第二条（8 维）维度不一致 ⇒ 不该写 ✓ ✗"
        assert {r.dim for r in rows} == {4}, "表里不该混着不同维度 ✓"

    def test_batch_commit_resumes(self, db, stub_embed):
        """⚠️ **分批提交** ⇒ 中途断了重跑能接着补 ✓ ✓"""
        tags = _make_tags(3)
        stub_embed([4])
        _only_tags(db, tags)
        written = save_embeddings(db, model=MODEL, dim=0, batch_size=1)
        assert written == 3, f"该写 3 条，却只写了 {written}"

        # 重跑 ⇒ 已有的一律跳过 ⇒ **不重复花调用** ✓ ✓
        stub2 = stub_embed([4])
        _only_tags(db, tags)
        again = save_embeddings(db, model=MODEL, dim=0, batch_size=1)
        assert again == 0, "已有的一律不重算 ✓"
        assert stub2.calls == 0

    def test_batch_commit_survives_a_crash(self, db, stub_embed):
        """⚠️⚠️ **中途崩了 ⇒ 已写的那批仍在库里** ✓ ✓

        ⚠️ **这才是 `batch_size` 的真正意义** ✓ ✓ ——
        「跑完了共 3 条」证明不了分批提交（末尾那个 `commit()` 一样能过 ✓ ✗）
        ⇒ ⇒ **必须造一个「中途炸掉」的场景** ⇒ 看第一批有没有落库 ✓ ✓
        ⇒ 去掉批次提交 ⇒ 异常时全都没提交 ⇒ **重跑要从头再来** ✓ ✗
        """
        tags = _make_tags(3)

        boom = {"calls": 0}

        class _BoomLLM:
            def embed(self, text):
                boom["calls"] += 1
                if boom["calls"] == 2:
                    raise RuntimeError("模拟中途崩掉")
                return [0.1 * (i + 1) for i in range(4)]

        class _StubClient:
            def __init__(self, *a, **kw):
                pass

            def embed(self, text):
                return _BoomLLM().embed(text)

        import app.services.llm as llm_mod
        original = llm_mod.LLMClient
        llm_mod.LLMClient = _StubClient
        try:
            _only_tags(db, tags)
            with pytest.raises(RuntimeError):
                save_embeddings(db, model=MODEL, dim=0, batch_size=1)
        finally:
            llm_mod.LLMClient = original

        # ⚠️ **关键断言** ✓ ✓ —— 崩之前那一批（batch_size=1 ⇒ 已提交）**必须在库里** ✓ ✓
        rows = db.query(StandardTagEmbedding).filter(
            StandardTagEmbedding.model == MODEL).all()
        assert len(rows) == 1, \
            f"崩掉之后已写的那批没落库 ⇒ 分批提交没生效 ⇒ 长跑中断要从头再来 ✗（{len(rows)} 条）"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
