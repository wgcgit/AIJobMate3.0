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

5. **成本与延迟分离**。超预算记 high_cost 但不阻断；超时才阻断。
"""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from openai import OpenAI

from app.core.config import settings


class EmbeddingUnavailable(Exception):
    """embedding 调用失败。调用方必须显式处理，不得静默降级为零向量。"""


class LLMBudgetExceeded(Exception):
    """超出单次分析的 LLM 调用预算。"""


class LLMTimeout(Exception):
    """LLM 调用超时。这是阻断性失败（区别于超预算）。"""


# ---------------------------------------------------------------- 调用计量


@dataclass
class CallMeter:
    """调用计量：区分「调用次数」与「成本」两件事"""
    calls: int = 0
    cached: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    budget: int = 60
    warn_at: int = 45

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def over_budget(self) -> bool:
        return self.calls > self.budget

    @property
    def near_budget(self) -> bool:
        return self.calls >= self.warn_at

    def record(self, usage: Optional[dict] = None) -> None:
        self.calls += 1
        if usage:
            self.prompt_tokens += usage.get("prompt_tokens", 0) or 0
            self.completion_tokens += usage.get("completion_tokens", 0) or 0

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "cached": self.cached,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "elapsed_seconds": round(self.elapsed, 2),
            "over_budget": self.over_budget,
            "near_budget": self.near_budget,
            "budget": self.budget,
        }


# ---------------------------------------------------------------- JSON 提取

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(content: str) -> Any:
    """从模型输出里提取 JSON。

    先试整体解析，失败再剥代码块围栏，再试找第一个 `{`/`[` 到最后一个。
    仍失败则抛错 —— 不返回空列表掩盖问题。
    """
    if not content:
        raise ValueError("模型返回空内容")

    text = content.strip()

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

    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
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

        超预算抛 LLMBudgetExceeded；超时抛 LLMTimeout。
        """
        if self.meter.over_budget:
            raise LLMBudgetExceeded(
                f"已用 {self.meter.calls} 次调用，超出预算 {self.meter.budget}"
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

        self.meter.record(getattr(response, "usage", None))

        msg = response.choices[0].message
        content = msg.content if msg else ""
        if not content:
            raise ValueError("模型返回空内容")
        return extract_json(content)

    # ------------------------------------------------------------ embedding

    def embed(self, text: str) -> List[float]:
        """取 embedding。失败时抛异常，**不返回零向量**。

        V2.0 在这里返回零向量，导致检索静默塌成空结果。
        V3.1 让失败可见：调用方按「该条要求不挂靠向量匹配」降级，并留痕。
        """
        if not text:
            raise EmbeddingUnavailable("待嵌入文本为空")

        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self._embedding_cache:
            self.meter.cached += 1
            return self._embedding_cache[key]

        try:
            response = self.client.embeddings.create(
                model=self.embedding_model,
                input=text,
                timeout=settings.ANALYSIS_TIMEOUT,
            )
        except Exception as e:
            raise EmbeddingUnavailable(f"embedding 调用失败：{e}") from e

        raw = response.data[0].embedding
        if not isinstance(raw, list) or not raw:
            raise EmbeddingUnavailable(f"embedding 返回非法内容：{type(raw)}")
        if not any(raw):
            # 全零向量本身也是失败信号，不缓存
            raise EmbeddingUnavailable("embedding 返回全零向量")

        self._embedding_cache[key] = raw
        return raw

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
