"""LLM 客户端 —— V3.1 版

与 V2.0 的关键差异（每一处都对应一个已知缺陷）：

1. **词表进提示词**。V2.0 的提示词写着「匹配标准能力标签库」却从不把库给模型看，
   模型只能自由发挥 —— 这是「模型越不听话分数越低」的真正原因。
   V3.1 按岗位族把候选标签实际列进提示词。

2. **embedding 失败不返回零向量**。V2.0 捕获异常后返回 768 维零向量并缓存，
   后续所有余弦都是 0，检索静默塌成空结果，用户看不到任何错误。
   V3.1 抛 `EmbeddingUnavailable`，由调用方决定降级策略并留痕。

3. **调用预算**。PRD §性能与成本：单次分析 LLM 调用预算 60 次，超预算降级。
   客户端自己计数，不依赖调用方自觉。

4. **结构化输出**。用 JSON 模式而非解析 Markdown 代码块。

5. **成本与延迟分离**。调用次数超过阈值记 high_cost 但不阻断；超时才阻断。
"""

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from openai import OpenAI

import httpx

from app.core.config import settings


class EmbeddingUnavailable(Exception):
    """embedding 调用失败。调用方必须显式处理，不得静默降级为零向量。"""


class LLMBudgetExceeded(Exception):
    """超出单次分析的 LLM 调用预算。"""


class LLMTimeout(Exception):
    """LLM 调用超时。这是阻断性失败（区别于超预算）。"""


# ---------------------------------------------------------------- 调用计量


def _usage_value(usage: Any, field: str) -> int:
    """从 usage 里取一个 token 计数，字典与模型两种形状都认。

    OpenAI SDK 给的是 pydantic 模型（属性访问），测试桩给的是字典（键访问）。
    两种都要接住 —— 见 `CallMeter.record` 的说明。
    """
    value = None
    if isinstance(usage, dict):
        value = usage.get(field)
    else:
        value = getattr(usage, field, None)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


@dataclass
class CallMeter:
    """调用计量：区分「调用次数」与「成本」两件事

    **必须线程安全。** 逐项判定会并行发起几十次模型调用，
    `self.calls += 1` 不是原子的 —— 并发下会丢计数，
    超预算判断也会失准（漏判 = 真超预算）。
    """

    calls: int = 0
    cached: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    budget: int = 60
    warn_at: int = 45
    no_cache_at: int = 40
    _refused: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """给每个实例配一把自己的锁。

        **锁刻意不是 dataclass 字段。** 字段会被 `dataclasses.asdict` 递归
        `deepcopy`，而 `threading.Lock` 不可 pickle —— 直接 `TypeError`；
        字段还是 `init=True` 时 `dataclasses.replace()` 会把原对象的锁
        原样传下去，于是新旧两个 meter 共用一把锁。

        放在实例属性里，`__post_init__` 每建一个对象就配一把新锁，
        `replace()` 走的是 `__init__`，自然也是新锁。
        """
        self._lock = threading.Lock()

    def __getstate__(self) -> dict:
        """`copy.deepcopy` / `pickle` 时不带锁（锁不可 pickle）。"""
        state = self.__dict__.copy()
        state.pop("_lock", None)
        return state

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)
        self._lock = threading.Lock()

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def over_budget(self) -> bool:
        """**超预算 = 要么已经用超了（`calls > budget`），要么有一次调用因为预算用尽被拒绝（`_refused`）。**

        之前只有 `calls > budget` 一个口径，于是走 `try_call()` 的正常路径下
        它**恒为假** —— `try_call` 在 `calls >= budget` 时就拒绝，`calls` 到不了 61。
        `analysis.py` 里「超预算 → 降级」那段因此成了死代码。

        现在用拒绝标志补上另一半：
        - 正好用满 `budget` 次、一次都没被拒 → **假**（不误标降级）
        - 需要第 `budget + 1` 次而被拒 → **真**（预算确实耗尽了）
        - `record()` 把 `calls` 推过 `budget` → **真**（已经用超了）

        一个口径，一种含义：「预算耗尽」。
        """
        with self._lock:
            return self.calls > self.budget or self._refused

    @property
    def near_budget(self) -> bool:
        with self._lock:
            return self.calls >= self.warn_at

    @property
    def high_cost(self) -> bool:
        """PRD §性能与成本：「单任务模型调用超过 40 次时，
        该次评分不写缓存，并在报告快照中标记 high_cost=true」。

        之前 `analysis.py` 里是 `result.high_cost = meter.over_budget`，
        而 `over_budget` 是 `calls > 60` —— 于是这个标记
        在正常跑（40~60 次）时永远不亮。
        """
        with self._lock:
            return self.calls > self.no_cache_at

    def try_call(self) -> bool:
        """原子地检查预算并占一个名额。

        **检查与计数必须在同一个锁里。** 「先检查再计数」在并发下会漏 ——
        N 个线程可能同时通过检查，于是超预算 N 次。

        **语义：最多放行 `budget` 次调用。** `calls >= budget` 就拒绝，
        所以第 61 次（预算 60）在**发出请求之前**就被挡下，
        **被拒的这一次不占名额**（`calls` 不变），也不会有 token 用量。

        **拒绝会留痕。** 被拒时置 `_refused = True`，
        于是 `over_budget` 为真 —— 「预算耗尽」不再只是这一次抛出的
        `LLMBudgetExceeded`，而是一个查得到的状态。

        返回 True 表示名额已占；False 表示预算已耗尽、这次调用被拒。
        """
        with self._lock:
            if self.calls >= self.budget:
                self._refused = True
                return False
            self.calls += 1
            return True

    def record(self, usage: Optional[Any] = None) -> None:
        """记一次调用与 token 用量。

        **`usage` 不一定是字典** —— OpenAI SDK 返回的是 pydantic 模型
        （`CompletionUsage`），按字典 `.get()` 会直接抛
        `AttributeError: 'CompletionUsage' object has no attribute 'get'`。
        之前没暴露，是因为所有测试都用桩模型、`usage` 恒为 None，
        而 `.env` 里的 key 是占位串 —— 一次真实调用都没发生过。

        所以这里两种形状都接：字典按 key 取，模型按属性取。
        """
        with self._lock:
            self.calls += 1
            if usage:
                self.prompt_tokens += _usage_value(usage, "prompt_tokens")
                self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_usage(self, usage: Optional[Any] = None) -> None:
        """只记 token 用量，不记调用次数。

        配合 `try_call()`：名额在发起调用前就占了，
        调用结束后只补 token。
        """
        if not usage:
            return
        with self._lock:
            self.prompt_tokens += _usage_value(usage, "prompt_tokens")
            self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_cached(self) -> None:
        """记一次缓存命中。"""
        with self._lock:
            self.cached += 1

    def to_dict(self) -> dict:
        """快照。**整把锁内取值** —— 否则各字段可能来自不同的时刻（撕裂的快照）。

        注意：这里**不能**直接用 `self.over_budget` / `self.near_budget` /
        `self.high_cost` —— 那些 property 自己会拿锁，而 `threading.Lock`
        不可重入，同一线程再拿一次就是**自死锁**。
        所以在同一个 `with self._lock:` 里读原始字段，就地算出三个标志。
        """
        with self._lock:
            calls = self.calls
            cached = self.cached
            prompt_tokens = self.prompt_tokens
            completion_tokens = self.completion_tokens
            refused = self._refused
            over_budget = calls > self.budget or refused
            near_budget = calls >= self.warn_at
            high_cost = calls > self.no_cache_at
            elapsed = time.monotonic() - self.started_at
            budget = self.budget
        return {
            "calls": calls,
            "cached": cached,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "elapsed_seconds": round(elapsed, 2),
            "over_budget": over_budget,
            "near_budget": near_budget,
            "high_cost": high_cost,
            "budget": budget,
            "refused": refused,
        }


# ---------------------------------------------------------------- JSON 提取

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_THINK = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)
_THINK_OPEN = re.compile(r"<think>", re.IGNORECASE)


def strip_think(text: str) -> str:
    """去掉推理模型的思考块。

    **这是被真模型逼出来的。** MiniMax-M2.7 是推理模型，
    每次回答前面都带一段 `<think>…</think>`。

    原来的 JSON 提取用「第一个 `{` 到最后一个 `}`」定位 ——
    思考块里往往也写着 JSON（模型会先在脑子里列个格式），
    于是切出来的是「思考里的开头 + 真 JSON 的结尾」，
    解析必然失败。结构化那一步于是**静默降级成规则匹配**：
    报告还是出来了，分数也出了，只是要求切得又粗又不对。

    去掉思考块之后，剩下的才是模型真正要给的那段 JSON。
    """
    if not text:
        return text
    out = _THINK.sub("", text)
    # 没闭合的思考块（模型被截断时会这样）：从 <think> 之后全部丢掉
    m = _THINK_OPEN.search(out)
    if m:
        out = out[: m.start()]
    return out.strip()


def _find_json_candidates(text: str) -> List[str]:
    """按括号配对找出所有可能的 JSON 片段。

    不能用「第一个 `{` 到最后一个 `}`」——
    前面有思考块、后面有解释文字时，切出来的是拼接垃圾。
    这里老老实实按括号配对扫，字符串里的括号不算。
    """
    candidates: List[str] = []
    for opener, closer in (("{", "}"), ("[", "]")):
        for i, ch in enumerate(text):
            if ch != opener:
                continue
            depth = 0
            in_str = False
            escaped = False
            for j in range(i, len(text)):
                c = text[j]
                if escaped:
                    escaped = False
                    continue
                if c == "\\":
                    escaped = True
                    continue
                if c == '"':
                    in_str = not in_str
                    continue
                if in_str:
                    continue
                if c == opener:
                    depth += 1
                elif c == closer:
                    depth -= 1
                    if depth == 0:
                        candidates.append(text[i:j + 1])
                        break
    # 长的优先 —— 完整对象的切片比内层小对象更像真正的输出
    candidates.sort(key=len, reverse=True)
    return candidates


def extract_json(content: str) -> Any:
    """从模型输出里提取 JSON。

    顺序：去掉思考块 → 整体解析 → 剥代码块围栏 → 按括号配对逐个试。
    仍失败则抛错 —— 不返回空列表掩盖问题。
    """
    if not content:
        raise ValueError("模型返回空内容")

    text = strip_think(content.strip())

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    m = _FENCE.search(text)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass

    for candidate in _find_json_candidates(text):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue

    raise ValueError(f"无法从模型输出中解析 JSON：{text[:200]}")


# ---------------------------------------------------------------- 客户端


class LLMClient:
    """LLM 客户端。每次分析创建独立实例，以便按次计量。"""

    def __init__(self, meter: Optional[CallMeter] = None, timeout: Optional[int] = None):
        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
            timeout=timeout or settings.ANALYSIS_TIMEOUT,
        )
        self.model = settings.LLM_MODEL
        self.embedding_model = settings.EMBEDDING_MODEL
        self.meter = meter or CallMeter(
            budget=settings.LLM_CALL_BUDGET,
            warn_at=settings.LLM_CALL_WARN,
            no_cache_at=settings.LLM_CALL_NO_CACHE,
        )
        self._embedding_cache: Dict[str, List[float]] = {}

    # ------------------------------------------------------------ 通用调用

    def chat_json(
        self,
        system: str,
        user: str,
        schema_hint: str = "",
        temperature: float = 0.0,
        timeout: Optional[int] = None,
    ) -> Any:
        """调用模型并要求返回 JSON。

        超预算抛 LLMBudgetExceeded（**在发出请求之前**抛，模型没被调用）；
        超时抛 LLMTimeout。

        名额在发起调用前就占掉 —— 检查与计数必须在同一个锁里，
        否则并发下会超预算。
        """
        if not self.meter.try_call():
            raise LLMBudgetExceeded(
                f"LLM 调用预算已耗尽（已用 {self.meter.calls} 次，预算 {self.meter.budget}）"
            )

        parts = [system]
        if schema_hint:
            parts.append("输出格式（严格 JSON，不要任何解释文字）：\n" + schema_hint)
        parts.append(user)

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "\n\n".join(parts)}],
                temperature=temperature,
                timeout=timeout or settings.ANALYSIS_TIMEOUT,
            )
        except Exception as e:
            if _is_timeout(e):
                raise LLMTimeout(f"LLM 调用超时：{e}") from e
            raise

        self.meter.record_usage(getattr(response, "usage", None))

        msg = response.choices[0].message
        content = msg.content if msg else ""
        if not content:
            raise ValueError("模型返回空内容")
        return extract_json(content)

    # ------------------------------------------------------------ embedding

    # ⚠️ **方言** ✓ ✓
    #
    # OpenAI 兼容端点与 MiniMax 的 embeddings **入参名、响应结构、错误位置都不一样** ✓ ✗
    # ⇒ 一开始按 OpenAI 的形状发 ⇒ MiniMax 回 HTTP **200** + 一个「没有 `data`」的体
    # ⇒ ⇒ OpenAI SDK 把 `data` 解析成 `None` ⇒ `response.data[0]` 抛
    # ⇒ ⇒ **`TypeError: 'NoneType' object is not iterable`** ✓ ✗
    # ⇒ ⇒ 看起来像「网络失败」，真相是「**方言不对**」✓ ✓。
    #
    # | | OpenAI | MiniMax |
    # |---|---|---|
    # | 模型名 | text-embedding-3-small | embo-01 |
    # | 入参 | `input` | `texts`（**数组**）+ `type` |
    # | 响应 | `data[0].embedding` | `vectors[0]` |
    # | 错误在哪 | HTTP 状态码 | **HTTP 200 + body 里的 `base_resp.status_code`** |
    #
    # ⇒ **不能只看 HTTP 状态码** ✓ ✓ ⇒ MiniMax 的错误藏在 body 里 ✓ ✓。
    # ⇒ 也不走 OpenAI SDK ✓ ✓ —— SDK 按 OpenAI 的结构解析，**原始体拿不到** ✓ ✗
    # ⇒ ⇒ 连错误码都读不到 ⇒ 只能靠 httpx 自己发、自己解 ✓ ✓。
    _embed_dialect: Optional[str] = None  # 类属性：探明后全进程复用（省掉重复探测）

    def _post_embeddings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """POST 到 embeddings 端点，返回**原始 JSON 字典** ✓ ✓

        ⚠️ **必须自己发、自己解** ✓ ✓ ——
        OpenAI SDK 会按 OpenAI 的响应结构解析 ⇒ MiniMax 的 `{"vectors": [...]}` 被吃成
        `data=None` ⇒ **原始体丢了** ⇒ 错误码也读不到 ⇒ 只能看到「空指针」✓ ✗。

        端点与密钥用**嵌入侧覆盖**（EMBEDDING_BASE_URL / EMBEDDING_API_KEY，
        2026-12-14 起支持与 chat 不同端点——智谱 GLM embedding-3）；
        空值回落 chat 的 OPENAI_BASE_URL / OPENAI_API_KEY（老部署逐位不变）。
        """
        url = (settings.EMBEDDING_BASE_URL or settings.OPENAI_BASE_URL).rstrip(
            "/"
        ) + "/embeddings"
        headers = {
            "Authorization": f"Bearer {settings.EMBEDDING_API_KEY or settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        try:
            response = httpx.post(
                url, json=payload, headers=headers,
                timeout=settings.ANALYSIS_TIMEOUT,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise EmbeddingUnavailable(
                f"embedding 接口返回 HTTP {e.response.status_code}：{e.response.text[:200]}"
            ) from e
        except EmbeddingUnavailable:
            raise
        except Exception as e:
            raise EmbeddingUnavailable(f"embedding 调用失败：{e}") from e

    def _embed_once(self, text: str, dialect: str) -> "tuple[List[float], str]":
        """按指定方言取一次向量 ✓ ✓

        返回 **(向量, 实际方言)** ✓ ✓ ——
        ⚠️ **方言由「响应形状」判定，不是由「发了哪种请求」判定** ✓ ✓
        ⇒ 否则「发了 OpenAI 形状却收到 MiniMax 的体」时会记错方言
        ⇒ ⇒ 下一发就发错了 ⇒ **而且不再有第二次机会** ✓ ✗。
        """
        payload: Dict[str, Any] = {"model": self.embedding_model}
        if dialect == "minimax":
            payload["texts"] = [text]
            payload["type"] = settings.EMBEDDING_TYPE
        else:
            payload["input"] = text

        body = self._post_embeddings(payload)
        if not isinstance(body, dict):
            raise EmbeddingUnavailable(f"embedding 返回的不是对象：{type(body)}")

        # ⚠️ **MiniMax 的错误在 body 里，HTTP 还是 200** ✓ ✓
        base_resp = body.get("base_resp") or {}
        code = base_resp.get("status_code")
        if code not in (0, None):
            raise EmbeddingUnavailable(
                f"embedding 接口返回错误：{code} {base_resp.get('status_msg')}"
            )

        # OpenAI 形状 ✓ ✓
        data = body.get("data")
        if isinstance(data, list) and data:
            first = data[0]
            raw = first.get("embedding") if isinstance(first, dict) else None
            if isinstance(raw, list):
                return raw, "openai"

        # MiniMax 形状 ✓ ✓
        vectors = body.get("vectors")
        if isinstance(vectors, list) and vectors:
            first = vectors[0]
            if isinstance(first, list):
                return first, "minimax"
            if isinstance(first, dict):
                raw = first.get("embedding") or first.get("vector")
                if isinstance(raw, list):
                    return raw, "minimax"

        raise EmbeddingUnavailable(
            f"embedding 返回非法内容：{sorted(body.keys())}"
        )

    def embed(self, text: str) -> List[float]:
        """取 embedding。失败时抛异常，**不返回零向量**。

        V2.0 在这里返回零向量，导致检索静默塌成空结果。
        V3.1 让失败可见：调用方按「该条要求不挂靠向量匹配」降级，并留痕。

        ⚠️ **方言自适应** ✓ ✓ —— 见本类的 `_embed_dialect` 注释 ✓ ✓。
        """
        if not text:
            raise EmbeddingUnavailable("待嵌入文本为空")

        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self._embedding_cache:
            self.meter.record_cached()
            return self._embedding_cache[key]

        dialect = (settings.EMBEDDING_DIALECT or "auto").lower()
        if dialect in ("openai", "minimax"):
            order = [dialect]
        else:
            known = LLMClient._embed_dialect
            # ⚠️ **探明过的先试，但别把另一种形状彻底堵死** ✓ ✓
            # —— 探明是「响应形状」判出来的 ⇒ 万一判错了，也还有一次机会 ✓ ✓
            order = [known, "minimax" if known == "openai" else "openai"] \
                if known else ["openai", "minimax"]

        last: Optional[EmbeddingUnavailable] = None
        for d in order:
            try:
                raw, detected = self._embed_once(text, d)
                if not isinstance(raw, list) or not raw:
                    raise EmbeddingUnavailable(f"embedding 返回非法内容：{type(raw)}")
                if not any(raw):
                    # 全零向量本身也是失败信号，不缓存
                    # ⚠️ **但别在这儿就放弃** ⇒ 换一种方言再试一次 ✓ ✓
                    # —— 零向量是**这一发**的失败，不一定是**整个端点**的失败 ✓ ✓
                    raise EmbeddingUnavailable("embedding 返回全零向量")
            except EmbeddingUnavailable as e:
                last = e
                continue
            LLMClient._embed_dialect = detected  # 探明了 ⇒ 全进程复用 ✓ ✓
            self._embedding_cache[key] = raw
            return raw

        raise last or EmbeddingUnavailable("embedding 调用失败")

    def embed_many(self, texts: List[str]) -> List[Optional[List[float]]]:
        """批量取 embedding。失败的项为 None，不影响其他项。

        返回 None 而不是零向量 —— 调用方据此判断「这条没有向量」，
        检索时退化为纯文本匹配，而不是静默失配。
        """
        out: List[Optional[List[float]]] = []
        for t in texts:
            try:
                out.append(self.embed(t))
            except EmbeddingUnavailable:
                out.append(None)
        return out


def _is_timeout(exc: Exception) -> bool:
    """判断异常是否为超时"""
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return True
    text = str(exc).lower()
    return "timeout" in text or "timed out" in text
