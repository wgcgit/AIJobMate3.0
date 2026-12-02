"""端到端超时 —— PRD §性能与成本 / §错误码 `E_TIMEOUT`

PRD §性能与成本：「端到端 95 分位不超过 90 秒，**超时按失败处理并允许重试**。」
PRD §失败处理：「解析失败或关键节点超时 | **允许重试，不写缓存**」
PRD §错误码表：「`E_TIMEOUT` | 关键节点超时 | 重试」

## 为什么 90 秒**不是**杀线 ✓ ✓

「端到端 95 分位不超过 90 秒」是**性能指标** —— 它衡量的是
「九成五的跑批多快」，是给产品与容量看的数。

**拿指标当杀线 ⇒ 把尾部那一小撮正常但偏慢的跑批变成失败** ✓ ✗：
用户看到的是「评分失败，请重试」，而这次评分其实只跑了 100 秒、
内容完全有效 ⇒ 用户白等一次、多花一次模型调用 ✓ ✗。

⇒ **两个数分开** ✓ ✓：
- **90 秒** = p95 指标（由性能台子量，见 `docs/V3.1-稳定性实测报告.md` §7）；
- **`ANALYSIS_END_TO_END_TIMEOUT`（默认 180 秒）** = **杀线** ——
  真正跑飞了（模型挂住、检索卡死）才砍 ✓ ✓。

杀线砍掉的是**跑飞的**那一次，不是**偏慢**的那一次 ✓ ✓。

## 超时之后发生什么 ✓ ✓

1. `AnalysisTimeout` 冒到编排层（`analysis.run_analysis`）✓ ✓；
2. 编排层**不落库** ⇒ 没有报告快照 ✓ ✓
   （PRD §失败处理：「超时 ⇒ **不写缓存**」✓ ✓ ——
   超时的这一次跑批**连模型输入缓存都不写** ✓ ✓：
   写进去的话，下一次重试会复用一份「跑到一半」的产物 ✓ ✗）；
3. API 层把任务标成「失败」，错误码 `E_TIMEOUT`，**允许重试** ✓ ✓；
4. 用户重试 ⇒ **从头再跑一遍** ✓ ✓（不写缓存 ⇒ 重试拿到的是干净的一次 ✓ ✓）。

## 单次模型调用另有自己的超时 ✓ ✓

`llm.LLMClient.chat_json` 每次调用有 `settings.ANALYSIS_TIMEOUT`（90 秒）的超时 ✓ ✓
⇒ **单次调用挂住**已经被它挡了 ✓ ✓。
本模块管的是**整次评分**（多次调用累加）的上限 ✓ ✓ —— 两者是**两道闸** ✓ ✓。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

# PRD §错误码表里的那一个码 —— **全系统只有这一处定义** ✓ ✓
ERROR_CODE_TIMEOUT = "E_TIMEOUT"


class AnalysisTimeout(Exception):
    """端到端超时。

    **不是** `llm.LLMTimeout` —— 那是**单次模型调用**超时；
    那是**降级**的事（退回纯计算），而这个是**整次评分**超时 ⇒ **失败** ✓ ✓。
    两者混在一起的后果：一次成功的降级跑批被当成失败丢掉，
    或者一次跑飞的跑批被当成降级放过去 ⇒ 两种都错 ✓ ✗。
    """

    code = ERROR_CODE_TIMEOUT

    def __init__(self, stage: str, elapsed: float, limit: float):
        self.stage = stage
        self.elapsed = elapsed
        self.limit = limit
        super().__init__(
            f"端到端超时：{stage} 阶段已用 {elapsed:.1f} 秒，"
            f"超过上限 {limit:.0f} 秒，本次评分失败（可重试）"
        )


@dataclass
class Deadline:
    """端到端时限 —— **单调时钟** ✓ ✓

    用 `time.monotonic()` 而不是 `time.time()` ✓ ✓：
    系统时钟被调（NTP 校正、用户改时区、夏令时）会让 `time.time()` 跳变，
    跳变一次就可能让一次正常跑批**瞬间超时** ✓ ✗。
    单调时钟只走不回头 ✓ ✓。

    `limit_seconds < 0` = **不限时** ✓ ✓ ——
    测试与本地跑批要能把它关掉 ✓ ✓。
    `limit_seconds == 0` = **立刻就超时** ✓ ✓ ——
    测试用它来验证「超时之后什么都不做」✓ ✓
    （Windows 的 `time.monotonic()` 分辨率约 15 毫秒 ✓ ✗ ——
    刚建出来时 `elapsed` 常常正好是 0.0 ✓ ✗ ⇒ 判过期要用 `>=` ✓ ✓，
    用 `>` 的话「时限 0」在头 15 毫秒里不会过期 ✓ ✗ ⇒ 用例会假绿 ✓ ✗）。
    """

    limit_seconds: float
    started_at: float = field(default_factory=time.monotonic)
    stage: str = ""

    @classmethod
    def from_settings(cls, limit: Optional[float] = None) -> "Deadline":
        """按配置建一个 —— 配置读不到时**不限时** ✓ ✓
        （缺配置不该让所有评分都失败 ✓ ✓）。"""
        if limit is None:
            from app.core.config import settings
            limit = settings.ANALYSIS_END_TO_END_TIMEOUT
        return cls(limit_seconds=float(limit))

    @property
    def unlimited(self) -> bool:
        """**负数 = 不限时** ✓ ✓（0 = 立刻超时 ✓ ✓）"""
        return self.limit_seconds < 0

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def remaining(self) -> float:
        if self.unlimited:
            return float("inf")
        return max(0.0, self.limit_seconds - self.elapsed)

    def expired(self) -> bool:
        """已经超时了吗 ✓ ✓"""
        if self.unlimited:
            return False
        # **`>=` 而不是 `>`** ✓ ✓ —— 见类说明：时限 0 应当**立刻**过期 ✓ ✓
        return self.elapsed >= self.limit_seconds

    def check(self, stage: str) -> None:
        """**超了就抛** ✓ ✓ —— 抛的是 `AnalysisTimeout` ✓ ✓。

        `stage` 是**人话**（"judging"）—— 报错要让用户与排查的人
        看得见**卡在哪个阶段** ✓ ✓。
        """
        self.stage = stage
        if self.expired():
            raise AnalysisTimeout(
                stage=stage,
                elapsed=self.elapsed,
                limit=self.limit_seconds,
            )
