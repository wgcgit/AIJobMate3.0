"""降级阶梯 —— PRD §性能与成本

PRD §性能与成本：「若模型调用次数超预算，按以下阶梯降级：
**① 关闭边界加采；② 稳定性采样从 must + 前三项缩到 must 项；③ 仍超限则标记降级。**」

## 为什么把它抽成一个模块 ✓ ✓

原先这段阶梯是**内联在编排层里的一段 if** ✓ ✗ ——
三个后果 ✓ ✗：

1. **看不见** ✓ ✗ —— 阶梯触发了，报告里**一个字都没有** ✓ ✗。
   用户看到的是一份「降级完成」的报告，看不出降在哪一步 ✓ ✗。
2. **测不到** ✓ ✗ —— 内联分支没有独立的入口，
   「① 生效时到底发生什么」只能靠整条链路的跑批去看 ✓ ✗。
3. **① 其实是死代码** ✓ ✗ —— 「关闭边界加采」这一步只在
   **边界加采本来开着**时才有东西可关 ✓ ✗；
   而边界加采又只在**档位开着**时才会开 ✓ ✗
   ⇒ 生产口径（档位未接上，`band_enabled=False`）下这一步**永远什么都不做** ✓ ✗。

⇒ 抽出来之后 ✓ ✓：
- 每一步都是**一个能看见的开关**（`LadderPlan` 上的字段）✓ ✓；
- 触发了哪几步**写进 `result.notes`** ✓ ✓ —— 报告里看得见 ✓ ✓；
- 每一步都有独立用例 ✓ ✓；
- ① 在生产口径下会**明说「本就没开」** ✓ ✓ ——
  不假装做了动作 ✓ ✓（假装做了比不做好：排查的人会照着假线索找 ✓ ✗）。

## 阶梯是**按预算**触发的 ✓ ✓

不是「调用次数超了就降级」✓ ✗ ——
是「**剩下的额度不够跑完原计划**才降级」✓ ✓：
```
剩余额度 = 预算 - 已用
原计划要花 = 每项调用数 × 采样项数
剩余额度 >= 原计划要花 ⇒ 不降级 ✓ ✓
```
⚠️ **「每项调用数」怎么算** ✓ ✓ ——
- 边界加采**开着**：每项 4 次（2 个扰动轮 + 2 个加采轮）✓ ✓；
- 边界加采**关着**：每项 2 次（2 个扰动轮）✓ ✓。

（基线轮复用基线判定结果，**不额外调模型** ✓ ✓ ⇒ 不计入 ✓ ✓。）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

# 阶梯的三步 —— **常量** ✓ ✓（写进 notes 时用它们，文案才不会各处不一致 ✓ ✓）
STEP_BOUNDARY = "①"
STEP_SHRINK = "②"
STEP_DEGRADED = "③"


@dataclass
class LadderPlan:
    """阶梯的结果 —— **一个纯计划，不做别的** ✓ ✓

    | 字段 | 说的是哪一步 |
    |---|---|
    | `sampled_codes` | ② 之后要采哪些项 |
    | `band_enabled` | ① 之后边界加采还开着吗 |
    | `degraded` | ③ 要不要标降级 |
    | `steps` | **实际触发**了哪几步 |
    | `notes` | 给用户看的话（进 `result.notes`）✓ ✓ |
    """

    sampled_codes: List[str] = field(default_factory=list)
    band_enabled: bool = True
    degraded: bool = False
    steps: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def fired(self) -> bool:
        """**有没有真的降级** ✓ ✓ —— 没降级就别在报告里提阶梯 ✓ ✓"""
        return bool(self.steps)


def plan_degradation(
    budget: int,
    used: int,
    sampled_codes: Sequence[str],
    must_codes: Sequence[str],
    band_enabled: bool,
    has_band_thresholds: bool,
    enabled: bool = True,
) -> LadderPlan:
    """按预算算一份降级计划 —— **纯函数** ✓ ✓

    参数：

    - `budget` / `used`：调用预算与已用次数 ✓ ✓；
    - `sampled_codes`：原计划要采样的项（must + 权重前三）✓ ✓；
    - `must_codes`：② 要缩到的那批 ✓ ✓；
    - `band_enabled`：边界加采现在开着吗 ✓ ✓；
    - `has_band_thresholds`：有档位线吗 ✓ ✓
      （**没有档位线就没什么「近档位线」可加采** ✓ ✓ ⇒ 边界加采等于没开 ✓ ✓）；
    - `enabled`：阶梯总开关 ✓ ✓
      （关掉 = 只按原计划跑，不缩采样、不标降级 ✓ ✓ ——
      **用于对照实验** ✓ ✓，也用于「预算由别处兜底」的场合 ✓ ✓）。

    返回 `LadderPlan` ✓ ✓ —— **不抛异常、不打日志、不碰数据库** ✓ ✓。
    """
    plan = LadderPlan(
        sampled_codes=list(sampled_codes),
        band_enabled=band_enabled,
    )

    if not enabled:
        plan.notes.append("降级阶梯已关闭：按原计划执行")
        return plan

    remaining = budget - used
    # **每项要花几次调用** ✓ ✓ —— 边界加采开着是 4 次，关着是 2 次 ✓ ✓。
    per_item = 4 if (band_enabled and has_band_thresholds) else 2
    need = per_item * len(plan.sampled_codes)

    if remaining >= need:
        # **额度够 ⇒ 不降级** ✓ ✓ —— 不留痕迹 ✓ ✓
        # （报告里提一句「阶梯没触发」是噪声 ✓ ✗）。
        return plan

    # ---- ① 关闭边界加采
    if band_enabled and has_band_thresholds:
        plan.band_enabled = False
        plan.steps.append(STEP_BOUNDARY)
        plan.notes.append(
            "降级阶梯①：调用预算不足，已关闭边界加采"
            "（近档位线时的加采轮停掉，档位改报单值）"
        )
    else:
        # **本就没开** ⇒ ① 无事可做 ✓ ✓
        # **但要说出来** ✓ ✓ —— 不说的话，排查的人会以为 ① 生效了 ✓ ✗
        # （去代码里找一个「没生效的降级」比找不到更费时间 ✓ ✗）。
        plan.notes.append(
            "降级阶梯①：边界加采本来就没开（无档位线或档位未启用），此步无事可做"
        )

    # ---- ② 采样从 must + 前三项缩到 must 项
    shrunk = list(must_codes)
    if shrunk != plan.sampled_codes:
        plan.sampled_codes = shrunk
        plan.steps.append(STEP_SHRINK)
        plan.notes.append(
            f"降级阶梯②：稳定性采样缩到 must 项"
            f"（{len(sampled_codes)} 项 → {len(shrunk)} 项）"
        )

    # ---- ③ 仍超限 ⇒ 标降级
    need = 2 * len(plan.sampled_codes)
    if remaining < need:
        plan.degraded = True
        plan.steps.append(STEP_DEGRADED)
        plan.notes.append(
            f"LLM 调用预算不足（已用 {used} 次，预算 {budget} 次），"
            f"本次部分结论基于降级判定"
        )

    return plan
