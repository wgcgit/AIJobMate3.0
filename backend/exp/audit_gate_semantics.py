"""审计「门槛项在两处显示不一致」到底多常发生（交付状态 §7 的 E 项）。

⚠️ **E 项原文** ✓ ✓：
「门槛列表写「已满足」、矩阵里同一条写「部分满足」—— 两处口径不同，
用户会以为系统自相矛盾」⇒ **状态：待定** ✓ ✗。

⚠️ **为什么值得先量再拍** ✓ ✓：
「两处口径不同」这件事本身**不是缺陷** —— 两处算的**本来就是两件事**：
| 位置 | 字段 | 判据 |
|---|---|---|
| 门槛清单 | `gate_state` | `judge_gate()` ⇒ 命中 `required_signals` + 负向信号 + 量化下限 ⇒ **三态**（通过/不通过/未提及） |
| 证据矩阵 | `state` | 命中信号数 ⇒ 档位映射 ⇒ **四态**（满足/部分满足/未满足/简历未证明） |

⇒ ⇒ **矛盾不矛盾，取决于「同一条要求」在两处的结论搭不搭** ✓ ✓
⇒ ⇒ 而这件事**不用猜** ⇒ **跑一遍判定包就能数出来** ✓ ✓。

用法：
    python exp/audit_gate_semantics.py            # 用仓库里的判定包
    python exp/audit_gate_semantics.py <pack.json>
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List

DEFAULT_PACK = os.path.join(os.path.dirname(__file__), "packs", "判定包_20261203.json")

#: 矩阵状态（`state`）与门槛状态（`gate_state`）的**搭法** ⇒ 分三类
CONSISTENT = "一致"
TOLERABLE = "可解释（门槛更严）"
CONTRADICTORY = "矛盾"
#: ⚠️ **2026-12-04 补的一档** ✓ ✓ ——
#: 「**门槛说通过、矩阵却只给「部分满足 / 低分**」⇒ **两处显示不一致** ✓ ✓
#: ⚠️ **之前漏了这一档** ⇒ ⇒ E 项「原样不成立」的结论**要改** ✓ ✓
#: ⇒ 真根因：门槛查的是**原样词**（「本科」），矩阵走的是**时效锚点**
#: ⇒ ⇒ 学历 2018 年毕业 ⇒ 矩阵说「不新鲜」⇒ s=1 ⇒ **两处打架** ✓ ✓
#: ⇒ ⇒ **与 A 类（「低分 must」）同一个根因** ⇒ 一处修，两处消 ✓ ✓
DIVERGENT = "显示不一致（门槛通过、矩阵低分）"


def classify(row_state: str, gate_state: str) -> str:
    """判一条门槛项在两处的结论搭不搭。

    ⚠️ **口径** ✓ ✓：
    - 门槛清单是**硬性条件**的判定（能不能投）⇒ 三态
    - 矩阵是**这条要求被证明到什么程度**（打几分）⇒ 四态
    ⇒ 一个门槛项「矩阵说满足、门槛说通过」⇒ **一致** ✓
    ⇒ 「矩阵说满足、门槛说不通过」⇒ **矛盾**（硬性条件不满足却被当成满足）⚠️
    ⇒ 「矩阵说满足、门槛说未提及」⇒ **可解释**（门槛要求的是 `required_signals`
      那种**原样出现的词**，简历可能用别的方式表达了 ⇒ 门槛查不到但内容被证明了）
    """
    if gate_state == "不通过":
        # 门槛判「不通过」⇒ 硬性条件冲突 ⇒ 矩阵还给它「满足」就是真矛盾
        return CONTRADICTORY if row_state in ("满足", "部分满足") else CONSISTENT
    if gate_state == "未提及":
        # 门槛查不到原样词，但内容被证明了 ⇒ 可解释，不算自相矛盾
        return TOLERABLE if row_state in ("满足", "部分满足") else CONSISTENT
    # gate_state == "通过"
    if row_state == "部分满足":
        # ⚠️ 门槛说「过了」、矩阵只给「部分满足」⇒ **两处显示不一致** ✓ ✓
        # （⚠️ 矩阵「未证明」不算 ⇒ 那就是**门槛更宽松**，方向相反 ⇒ 可解释 ✓ ✓）
        return DIVERGENT
    return CONSISTENT


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PACK
    with open(path, encoding="utf-8") as f:
        groups: List[Dict[str, Any]] = json.load(f)

    total = 0
    by_class: Dict[str, List[str]] = {}
    detail: List[str] = []
    per_group: List[str] = []

    for g in groups:
        rows = g.get("rows") or []
        g_total = 0
        g_bad = 0
        for r in rows:
            gate_state = r.get("gate_state")
            if not gate_state:
                continue
            total += 1
            g_total += 1
            verdict = classify(r.get("state") or "", gate_state)
            by_class.setdefault(verdict, []).append(
                f"{g.get('name')} / {r.get('req_code')}（矩阵={r.get('state')} 门槛={gate_state}）"
            )
            if verdict != CONSISTENT:
                g_bad += 1
                detail.append(
                    f"  {verdict}：{g.get('name')} / {r.get('req_code')}"
                    f"「{r.get('text')}」矩阵={r.get('state')} 门槛={gate_state}"
                )
        per_group.append(f"  {g.get('name')}：门槛项 {g_total} 条，其中不一致 {g_bad} 条")

    print(f"判定包：{path}")
    print(f"组数：{len(groups)}　门槛项总数：{total}")
    print()
    for k in (CONSISTENT, TOLERABLE, DIVERGENT, CONTRADICTORY):
        print(f"{k}：{len(by_class.get(k, []))} 条")
    print()
    if detail:
        print("不一致的条目：")
        for d in detail:
            print(d)
        print()
    print("分组：")
    for line in per_group:
        print(line)

    bad = len(by_class.get(TOLERABLE, [])) + len(by_class.get(CONTRADICTORY, []))
    print()
    if not bad:
        print("✅ **全部一致 ⇒ E 项不成立**（不用改，也不用你拍）")
        return 0
    print(f"⚠️ **不一致 {bad} 条** ⇒ E 项成立 ⇒ 需要拍「矩阵里门槛项显示哪个」")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
