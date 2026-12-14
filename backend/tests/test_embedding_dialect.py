"""embedding 方言 —— 2026-12-03 挖出来的真缺陷 ✓ ✓

## 背景 ✓ ✓

`standard_tag_embeddings` 一直是 **0 / 1346 条（历史口径——2026-12-03 当时的词表规模，词表随内容批增长）** ⇒ 向量检索那条腿**从来没活过** ✓ ✓
⇒ 根因不是「provider 不支持 embedding」，是**我们说错了方言** ✓ ✓：

| | OpenAI | MiniMax（默认端点） |
|---|---|---|
| 模型名 | `text-embedding-3-small` | **`embo-01`** |
| 入参 | `input` | **`texts`（数组）+ `type`** |
| 响应 | `data[0].embedding` | **`vectors[0]`** |
| 错误在哪 | HTTP 状态码 | **HTTP 200 + body 里 `base_resp.status_code`** |

⇒ 之前按 OpenAI 的形状发 ⇒ MiniMax 回 HTTP 200 + 一个没有 `data` 的体
⇒ ⇒ OpenAI SDK 把 `data` 解析成 `None` ⇒ `response.data[0]` 抛
⇒ ⇒ **`TypeError: 'NoneType' object is not iterable`** ✓ ✗
⇒ ⇒ 看起来像「网络失败」，真相是「参数名不对」✓ ✓。

## 这条护栏钉住什么 ✓ ✓

1. **两种响应形状都要能解** ✓ ✓（MiniMax 的 `vectors` / OpenAI 的 `data`）
2. **MiniMax 的错误在 body 里** ⇒ **不能只看 HTTP 状态码** ✓ ✓
3. **方言自适应** ⇒ 探明后**全进程复用**（不重复试错）✓ ✓
4. **失败要抛 `EmbeddingUnavailable`** ⇒ **不返回零向量**（V2.0 的老坑）✓ ✓
5. ⚠️ **生产不许偷偷用向量** ✓ ✓ ⇒ 见 `TestProductionDoesNotUseVectors` ✓ ✓

## 变异复现 ✓ ✓

① 把 `_embed_once` 里 MiniMax 分支的 `vectors` 改成 `data`
   ⇒ `test_minimax_shape_is_parsed` **红** ✓ ✗
② 把 `base_resp` 的检查删掉 ⇒ `test_minimax_error_is_read_from_body` **红** ✓ ✗
③ 把 `LLMClient._embed_dialect` 的写回删掉 ⇒ `test_dialect_is_remembered` **红** ✓ ✗
"""

import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.llm import (  # noqa: E402
    EmbeddingUnavailable,
    LLMClient,
)

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def _reset_dialect():
    """**方言是类级缓存** ⇒ 每个用例都要从头探 ✓ ✓"""
    LLMClient._embed_dialect = None
    yield
    LLMClient._embed_dialect = None


def _client_with(monkeypatch, handler) -> LLMClient:
    """造一个「发请求时返回 handler(payload)」的客户端 ✓ ✓

    ⚠️ **不打真网络** ✓ ✓ —— 桩在 `_post_embeddings` 这一层，
    ⇒ 测的是「**方言对不对**」，不是「网络通不通」✓ ✓。
    """
    client = LLMClient()
    calls = []

    def fake_post(payload):
        calls.append(payload)
        return handler(payload)

    monkeypatch.setattr(client, "_post_embeddings", fake_post)
    client._calls = calls  # type: ignore[attr-defined]
    return client


MINIMAX_OK = {"vectors": [[0.1, 0.2, 0.3]], "base_resp": {"status_code": 0}}
OPENAI_OK = {"data": [{"embedding": [0.4, 0.5, 0.6]}]}


class TestResponseShapes:
    def test_minimax_shape_is_parsed(self, monkeypatch):
        """**MiniMax 的 `vectors`** ✓ ✓"""
        c = _client_with(monkeypatch, lambda p: MINIMAX_OK)
        assert c.embed("正则表达式") == [0.1, 0.2, 0.3]
        assert LLMClient._embed_dialect == "minimax"

    def test_openai_shape_is_parsed(self, monkeypatch):
        """**OpenAI 的 `data`** ✓ ✓"""
        c = _client_with(monkeypatch, lambda p: OPENAI_OK)
        assert c.embed("正则表达式") == [0.4, 0.5, 0.6]
        assert LLMClient._embed_dialect == "openai"

    def test_minimax_error_is_read_from_body(self, monkeypatch):
        """⚠️ **MiniMax 的错误在 body 里，HTTP 还是 200** ✓ ✓

        ⇒ 只看状态码就**看不出失败** ⇒ 必须查 `base_resp` ✓ ✓
        """
        c = _client_with(monkeypatch, lambda p: {
            "vectors": None,
            "base_resp": {"status_code": 2013, "status_msg": "missing required parameter"},
        })
        with pytest.raises(EmbeddingUnavailable) as ei:
            c.embed("正则表达式")
        assert "2013" in str(ei.value)

    def test_garbage_body_raises(self, monkeypatch):
        """**不认识的结构 ⇒ 抛，不返回零向量** ✓ ✓"""
        c = _client_with(monkeypatch, lambda p: {"whatever": 1})
        with pytest.raises(EmbeddingUnavailable):
            c.embed("正则表达式")


class TestDialectDetection:
    def test_falls_back_to_minimax(self, monkeypatch):
        """**先试 OpenAI 形状、失败再试 MiniMax 形状** ✓ ✓

        ⚠️ 桩要**模仿真实端点**：MiniMax 收到 `input` 时回的是
        **HTTP 200 + body 里的 `base_resp.status_code != 0`** ⇒ 不是抛异常 ✓ ✓
        """
        def handler(p):
            if "texts" in p:
                return MINIMAX_OK
            return {"vectors": None,
                    "base_resp": {"status_code": 2013, "status_msg": "missing required parameter"}}

        c = _client_with(monkeypatch, handler)
        assert c.embed("正则表达式") == [0.1, 0.2, 0.3]
        assert LLMClient._embed_dialect == "minimax"

    def test_dialect_is_remembered(self, monkeypatch):
        """**探明后不再重复试错** ✓ ✓（省调用）"""
        seen = []

        def handler(p):
            seen.append(sorted(p.keys()))
            if "texts" in p:
                return MINIMAX_OK
            return {"vectors": None, "base_resp": {"status_code": 2013, "status_msg": "x"}}

        c = _client_with(monkeypatch, handler)
        c.embed("甲")
        assert len(seen) == 2, "第一次应当试两个形状"
        c.embed("乙")
        assert len(seen) == 3, "探明后只该再发一次 ⇒ 却发了两次 ⇒ 缓存没生效 ✗"

    def test_explicit_dialect_sends_only_that_shape(self, monkeypatch):
        """**显式写 dialect ⇒ 只发那一种形状** ✓ ✓"""
        from app.core.config import settings
        monkeypatch.setattr(settings, "EMBEDDING_DIALECT", "minimax")
        c = _client_with(monkeypatch, lambda p: MINIMAX_OK)
        c.embed("正则表达式")
        assert c._calls[0].keys() >= {"texts", "type"}
        assert "input" not in c._calls[0]


class TestFailureIsVisible:
    def test_empty_text_raises(self):
        c = LLMClient()
        with pytest.raises(EmbeddingUnavailable):
            c.embed("")

    def test_all_zero_vector_raises(self, monkeypatch):
        """⚠️ **全零向量是失败信号** ⇒ 抛、不缓存 ✓ ✓（V2.0 的老坑）"""
        c = _client_with(monkeypatch, lambda p: {"vectors": [[0.0, 0.0]]})
        with pytest.raises(EmbeddingUnavailable):
            c.embed("正则表达式")
        assert c._embedding_cache == {}

    def test_all_zero_vector_still_tries_the_other_dialect(self, monkeypatch):
        """⚠️ **零向量是「这一发」的失败，不一定是「整个端点」的失败** ✓ ✓

        ⇒ 第一个方言返零 ⇒ **要换另一种方言再试一次** ⇒
        ⇒ 换过去拿到真向量 ⇒ **成功** ✓ ✓
        ⇒ （若不换，就会白白扔掉一次机会 ✓ ✗）
        """
        seen = []

        def responder(payload):
            seen.append(payload)
            # 第一发（OpenAI 形状）返全零；第二发（MiniMax 形状）返真向量
            if "input" in payload:
                return {"data": [{"embedding": [0.0, 0.0]}]}
            return {"vectors": [[0.1, 0.2]]}

        c = _client_with(monkeypatch, responder)
        vec = c.embed("正则表达式")
        assert vec == [0.1, 0.2]
        assert len(seen) == 2, "应该试了两种方言"

    def test_http_error_is_wrapped(self, monkeypatch):
        """**HTTP 错误 ⇒ `EmbeddingUnavailable`**（不是裸的 httpx 异常）✓ ✓

        ⚠️ **桩打在 `httpx.post` 上**，不打在 `_post_embeddings` 上 ✓ ✓
        ⇒ 否则测的就不是「包装」而是「桩自己抛什么」✓ ✗。
        """
        import httpx

        def boom(*args, **kwargs):
            raise httpx.HTTPStatusError(
                "boom",
                request=httpx.Request("POST", "http://x"),
                response=httpx.Response(500, text="server error"),
            )

        monkeypatch.setattr("app.services.llm.httpx.post", boom)
        c = LLMClient()
        with pytest.raises(EmbeddingUnavailable) as ei:
            c.embed("正则表达式")
        assert "500" in str(ei.value)


class TestProductionDoesNotUseVectors:
    """⚠️ **生产不许偷偷用向量** ✓ ✓

    ⇒ 打分路径 `load_index(s, with_vectors=False)` ⇒ `TagEntry.vector` 恒为 None
    ⇒ ⇒ 向量分支**根本不触发** ✓ ✓
    ⇒ ⇒ **补向量表不会动分数** ✓ ✓（这正是敢补表的前提 ✓ ✓）
    ⇒ ⇒ ⚠️ 一旦有人把它翻成 True ⇒ **分数基线会变** ⇒ 必须重跑锚定集 ✓ ⚠️
    ⇒ ⇒ 这里钉住「**现在是 False**」⇒ 有人要改 ⇒ 用例先红 ⇒ 逼他做决定 ✓ ✓
    """

    def test_analysis_loads_index_without_vectors(self):
        src = open(os.path.join(BACKEND, "app", "api", "v1", "analysis.py"),
                   encoding="utf-8").read()
        assert "load_index(s, with_vectors=False)" in src, \
            "打分路径不再用 with_vectors=False ⇒ 向量分支会触发 ⇒ 分数基线要重认 ⚠️"

    def test_no_call_site_passes_a_query_vector(self):
        """**从没人算查询向量** ⇒ 向量分支即便有表也不会触发 ✓ ✓"""
        import pathlib
        offenders = []
        for path in pathlib.Path(BACKEND, "app").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "vector=" in text and "vocabulary_loader" not in str(path):
                offenders.append(str(path))
        assert not offenders, \
            f"这些文件开始传查询向量了 ⇒ 向量分支会触发 ⇒ 分数基线要重认 ⚠️：{offenders}"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
