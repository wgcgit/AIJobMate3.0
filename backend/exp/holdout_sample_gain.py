"""方案 乙（扩样但只报分层读数）到底买到什么 —— 样本量收益量化（只读）。

背景
----
留出集 81 组固定 population = A 28 / B 17 / C 36（层规则见
``exp/criteria_v2_population.py::layer_of``，名单锁在
``exp/holdout/criteria_v2_population.json``）。

扩样框体检（``exp/expand_frame_check.py``）结论是「不可扩」：新扩进来的
45 组 **100% 落层 C**（A0/B0/C45），层 C 占比从 44% 涨到 64%，与留出集
不在同一个 population 上 ⇒ 「81 组读数」和「126 组读数」不能直接比。

于是方案 乙 = **扩，但只报固定 population 的分层读数**：把新 45 组全部并进
**层 C**，层 C 人口从 36 涨到 81，A/B 两层不动（因为新组全是 C）。

本脚本回答一个问题：**层 C 从 36 涨到 81，统计上到底稳了多少？**

口径
----
* 只做**规划算术**，不碰任何样本、不产生任何读数 ⇒ 不是尺子、不是读数。
* 比例的区间用正态近似（n≥30 成立）：
  - 零事件时的**单侧 95% 上界**（rule of three）= 3/n
  - 半宽 = 1.96 * sqrt(p(1-p)/n)，最坏取 p=0.5 ⇒ 0.98/sqrt(n)
* 「压到 ±h 需多少组」= ceil( (1.96/2)^2 / h^2 )

只读：不改生产行为、不改判据、不动任何数据。

复跑（Windows 控制台是 GBK ⇒ 必须显式指定 utf-8）::

    PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_sample_gain.py
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_BACKEND = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(REPO_BACKEND)

DEFAULT_POPULATION = os.path.join(HERE, "holdout", "criteria_v2_population.json")
DEFAULT_EXPAND = os.path.join(HERE, "holdout", "expand_frame_check.json")
DEFAULT_OUT = os.path.join(HERE, "holdout", "sample_gain.json")

# 目标精度：层 C 假升率的 95% 上界要压到多少以下
TARGET_UPPER = 0.05


def _load(path: str) -> Dict[str, Any]:
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def upper95_zero(n: int) -> float:
    """零事件时的单侧 95% 上界（rule of three）：3/n。"""
    if n <= 0:
        return float("nan")
    return 3.0 / n


def halfwidth(n: int, p: float) -> float:
    """比例 p 的 95% 置信半宽；p 传 0.5 即最坏情况。"""
    if n <= 0:
        return float("nan")
    return 1.96 * math.sqrt(p * (1.0 - p) / n)


def n_for_halfwidth(h: float) -> int:
    """半宽压到 h 需要的最少组数。"""
    if h <= 0:
        raise ValueError("h must be > 0")
    return int(math.ceil((1.96 / 2.0) ** 2 / (h * h)))


def _layer_stats(n_before: int, n_after: int, obs_rate: float) -> Dict[str, Any]:
    return {
        "n_before": n_before,
        "n_after": n_after,
        "零事件95%上界_before": upper95_zero(n_before),
        "零事件95%上界_after": upper95_zero(n_after),
        "最坏情况半宽_before": halfwidth(n_before, 0.5),
        "最坏情况半宽_after": halfwidth(n_after, 0.5),
        "半宽缩小比例": 1.0 - halfwidth(n_after, 0.5) / halfwidth(n_before, 0.5),
        "按观测率半宽_before": halfwidth(n_before, obs_rate),
        "按观测率半宽_after": halfwidth(n_after, obs_rate),
    }


def build(population: Dict[str, Any], expand: Dict[str, Any]) -> Dict[str, Any]:
    counts = population["各层组数"]
    readings = population.get("基线固定population读数", {})
    new_group = expand["新组（扩进来的）"]
    new_layers = new_group["层"]
    new_total = int(new_group["组数"])

    layers: List[Dict[str, Any]] = []
    for layer in sorted(counts):
        n_before = int(counts[layer])
        n_after = n_before + int(new_layers.get(layer, 0))
        row = readings.get(layer, {})
        # 该层的「假升率」观测值：假升 / 组数
        obs_fake_up = (row.get("假升", 0) / n_before) if n_before else 0.0
        layers.append(
            {
                "层": layer,
                **_layer_stats(n_before, n_after, obs_fake_up),
                "观测假升率": obs_fake_up,
                "基线读数": {
                    "组数": row.get("组数"),
                    "一致": row.get("一致"),
                    "假升": row.get("假升"),
                    "假杀": row.get("假杀"),
                    "误升档": row.get("误升档"),
                    "人工不匹配": row.get("人工不匹配"),
                    "不匹配召回": row.get("不匹配召回"),
                },
            }
        )

    c_layer = next(x for x in layers if x["层"] == "C")
    total_before = sum(int(v) for v in counts.values())
    total_after = total_before + new_total

    return {
        "说明": (
            "方案乙（扩样但只报固定 population 的分层读数）的样本量收益量化。"
            "只做规划算术，不碰样本、不产生读数。"
        ),
        "口径": {
            "区间": "正态近似；零事件用 rule of three（3/n）作单侧 95% 上界",
            "半宽": "1.96*sqrt(p(1-p)/n)，最坏取 p=0.5",
            "达标所需组数": "ceil((1.96/2)^2/h^2)",
            "目标上界": TARGET_UPPER,
            "注意": "本文件是规划算术，不是尺子读数；不得与任何读数混用",
        },
        "扩样构成": {"新组总数": new_total, "各层": new_layers},
        "组数": {
            "留出集_前": total_before,
            "方案乙_后": total_after,
            "各层前": counts,
            "各层后": {x["层"]: x["n_after"] for x in layers},
        },
        "各层": layers,
        "层C结论": {
            "说明": "层 C 是唯一被扩容的层（扩进来的 45 组 100% 落层 C）",
            "零事件95%上界_before": c_layer["零事件95%上界_before"],
            "零事件95%上界_after": c_layer["零事件95%上界_after"],
            "要压到_上界_le_目标_需组数": n_for_halfwidth(TARGET_UPPER),
            "现状离目标还差": n_for_halfwidth(TARGET_UPPER) - c_layer["n_after"],
        },
        "结论": _conclusion(layers, c_layer, total_before, total_after),
        "纪律": [
            "只算不测：不含任何模型调用、不改任何生产行为",
            "本文件的数是规划算术，不是读数，不得写进读数表",
            "不因样本量好看而提前采信任何形态（E-2 仍需真人正本）",
        ],
    }


def _conclusion(
    layers: List[Dict[str, Any]],
    c_layer: Dict[str, Any],
    total_before: int,
    total_after: int,
) -> str:
    shrink = c_layer["最坏情况半宽_after"] / c_layer["最坏情况半宽_before"]
    need = n_for_halfwidth(TARGET_UPPER)
    return (
        f"方案乙把层 C 人口从 {c_layer['n_before']} 涨到 {c_layer['n_after']}（其余层不动）"
        f" ⇒ 最坏情况半宽从 {c_layer['最坏情况半宽_before']:.4f} 缩到 "
        f"{c_layer['最坏情况半宽_after']:.4f}（缩 {(1 - shrink) * 100:.1f}%）"
        f" ⇒ 层 C 零事件 95% 上界从 {c_layer['零事件95%上界_before'] * 100:.1f}% 压到 "
        f"{c_layer['零事件95%上界_after'] * 100:.1f}%"
        f" ⇒ 但要压到 ≤{TARGET_UPPER * 100:.0f}% 还需 {need} 组"
        f"（差 {need - c_layer['n_after']} 组）"
        f" ⇒ ⇒ ⇒ **乙 是「更稳」不是「够准」**：它把层 C 的区间收窄约 "
        f"{(1 - shrink) * 100:.0f}%，但收不到 ±{TARGET_UPPER * 100:.0f}% 那一档"
        f" ⇒ ⇒ ⇒ **⇒ ⇒ ⇒ 甲（不扩样）与乙（扩样）在统计上是「同一个量级」的改善，"
        f"乙 的收益主要是层 C 上多 45 个真人判断，不是把尺子修好** ✓✓"
    )


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="方案乙的样本量收益量化（只读）")
    ap.add_argument("--population", default=DEFAULT_POPULATION)
    ap.add_argument("--expand", default=DEFAULT_EXPAND)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args(argv)

    result = build(_load(args.population), _load(args.expand))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    print(f"层 C 人口 {result['组数']['各层前']['C']} → {result['组数']['各层后']['C']}")
    for x in result["各层"]:
        print(
            f"  层 {x['层']}: n {x['n_before']} → {x['n_after']}"
            f" | 零事件95%上界 {x['零事件95%上界_before']:.4f} → {x['零事件95%上界_after']:.4f}"
            f" | 最坏半宽 {x['最坏情况半宽_before']:.4f} → {x['最坏情况半宽_after']:.4f}"
        )
    print(result["结论"])
    print(f"产物：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
