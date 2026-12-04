"""对比两次探针跑批 ⇒ ⇒ **量出「剔泛用词」到底救回多少** ✓ ✓

## 这脚本干什么 ✓ ✓

§3.4 的实测结论：**「学历时效误伤」这种纯分数平移，压根不动一致率** ✓ ✓
⇒ ⇒ **那么「挂错标签」这一条到底动不动得动一致率？** ⇒ ⇒ **必须实测** ✓ ✓

⇒ ⇒ 本脚本拿**两份探针跑批结果**（基线 / 剔了泛用词之后）对比：

| 指标 | 意思 |
|---|---|
| **出分组数** | 覆盖度够不够（31 组出不了分 ⇒ 人没信息可标） |
| **未证明条数** | 误判「简历未证明」的量（633 条是压缩分数的元凶） |
| **档位一致率** | 三套档位线各算一遍（判定包线 / PRD 分位线 / 回校线） |
| **方向分布** | 不一致时「产品更高 / 产品更低」各几条（偏置方向） |

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/compare_generic_fix.py \
    "C:/Users/86134/AppData/Local/Temp/aijm_caliber/aijm_caliber_probe_baseline.json" \
    "C:/Users/86134/AppData/Local/Temp/aijm_caliber/aijm_caliber_probe.json"
```

⚠️ **零模型调用** ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

_ORDER = ["不匹配", "一般", "良好", "优秀"]

#: 三套档位线 ✓ ✓ ⇒ 「换线救一致率」这条路本来就不存在 ⇒ ⇒ 要看**同一套线**下变没变 ✓ ✓
BAND_LINES: Dict[str, Dict[str, float]] = {
    "判定包线 80/60/40": {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0},
    "PRD 分位线 57.65/45.15/33.14": {"优秀": 57.65, "良好": 45.15,
                                   "一般": 33.14, "不匹配": 0.0},
    "回校线 27.22/27.22/0（拟合的）": {"优秀": 27.22, "良好": 27.22,
                                      "一般": 0.0, "不匹配": 0.0},
}


def assign_band(score: Optional[float], lines: Dict[str, float]) -> Optional[str]:
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= lines[name]:
            return name
    return "不匹配"


def load_probe(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def summarize(probe: Dict[str, Any], labels: Dict[str, Any]) -> Dict[str, Any]:
    rows = probe.get("rows") or []
    scored = [(r.get("name"), r.get("现状分数")) for r in rows
              if r.get("现状分数") is not None]
    unproven = sum(int(r.get("简历未证明条数") or 0) for r in rows)
    reqs = sum(int(r.get("要求数") or 0) for r in rows)

    out: Dict[str, Any] = {
        "组数": len(rows),
        "出分组数": len(scored),
        "未证明条数": unproven,
        "要求条数": reqs,
        "未证明率": (unproven / reqs) if reqs else None,
        "档位": {},
    }
    for line_name, lines in BAND_LINES.items():
        agree = higher = lower = 0
        for name, score in scored:
            band = assign_band(score, lines)
            mine = (labels.get(name) or {}).get("band")
            if not band or not mine:
                continue
            if band == mine:
                agree += 1
            elif _ORDER.index(band) > _ORDER.index(mine):
                higher += 1
            else:
                lower += 1
        total = agree + higher + lower
        out["档位"][line_name] = {
            "可比组数": total,
            "一致": agree,
            "一致率": (agree / total) if total else None,
            "产品更高": higher,
            "产品更低": lower,
        }
    return out


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    base_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber",
        "aijm_caliber_probe_baseline.json")
    new_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber", "aijm_caliber_probe.json")

    labels_path = os.path.join(here, "labels", "anchor50_model_side.json")
    with open(labels_path, encoding="utf-8") as f:
        lab_doc = json.load(f)
    labels = {x["name"]: x for x in lab_doc.get("labels") or []}

    base = summarize(load_probe(base_path), labels)
    new = summarize(load_probe(new_path), labels)

    print("=" * 78)
    print("「剔泛用词」（i）对比基线")
    print("=" * 78)
    print()
    print(f"{'指标':<34}{'基线':>14}{'剔泛用词':>14}{'变化':>14}")
    print("-" * 78)
    for key in ("组数", "出分组数", "未证明条数"):
        b, n = base[key], new[key]
        print(f"{key:<34}{b:>14}{n:>14}{n - b:>+14}")
    b, n = base["未证明率"], new["未证明率"]
    print(f"{'未证明率':<34}{b:>13.2%}{n:>14.2%}{(n - b):>+14.2%}")
    print()
    for line_name in BAND_LINES:
        bb = base["档位"][line_name]
        nn = new["档位"][line_name]
        print(f"— 档位线：{line_name}")
        print(f"{'  可比组数':<32}{bb['可比组数']:>14}{nn['可比组数']:>14}"
              f"{nn['可比组数'] - bb['可比组数']:>+14}")
        print(f"{'  一致率':<32}{bb['一致率']:>13.3f} {nn['一致率']:>13.3f} "
              f"{(nn['一致率'] or 0) - (bb['一致率'] or 0):>+13.3f}")
        print(f"{'  产品更高 / 更低':<30}"
              f"{str(bb['产品更高']) + ' / ' + str(bb['产品更低']):>16}"
              f"{str(nn['产品更高']) + ' / ' + str(nn['产品更低']):>16}")
        print()

    # 逐组分数变化 ✓ ✓
    b_rows = {r.get("name"): r for r in load_probe(base_path).get("rows") or []}
    n_rows = {r.get("name"): r for r in load_probe(new_path).get("rows") or []}
    deltas: List[tuple] = []
    for name, nrow in n_rows.items():
        brow = b_rows.get(name) or {}
        bs, ns = brow.get("现状分数"), nrow.get("现状分数")
        if bs is None and ns is None:
            continue
        deltas.append((name, bs, ns, (ns or 0) - (bs or 0)))
    deltas.sort(key=lambda x: -abs(x[3]))
    print("=== 逐组分数变化（前 15）===")
    for name, bs, ns, d in deltas[:15]:
        print(f"  {name:<44} {bs if bs is None else f'{bs:.2f}':>8}"
              f" → {ns if ns is None else f'{ns:.2f}':>8}   {d:+.2f}")
    changed = [x for x in deltas if abs(x[3]) > 1e-9]
    print(f"  ⇒ 分数变的组：{len(changed)} / {len(deltas)}")

    out = os.path.join(os.path.expandvars(r"%TEMP%"), "aijm_caliber",
                       "泛用词修复实测_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"基线": base, "剔泛用词": new,
                   "逐组": [{"组": a, "基线分": b, "新分": c, "差": d}
                            for a, b, c, d in deltas]},
                  f, ensure_ascii=False, indent=1)
    print(f"\n已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
