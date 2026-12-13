"""门槛 2 的正式口径：**≥10 组输入**，每组连跑三次，算「极差 ≤8 的比例」

## 为什么要另起一个台子 ✓ ✓

`stability_rig.py` 量的是**一组输入**的三连跑（极差、翻转明细、归因）✓ ✓。
PRD §上线门槛第 2 条要的是**比例**：

> 同一输入连跑三次，**极差不大于 8 的比例不低于 90%**

⇒ **一组输入算不出比例** ✓ ✗ ⇒ 要 **≥10 组输入**各跑三次 ✓ ✓
（10 组 × 3 次 ≈ **1200 次模型调用** ⇒ 配额与 zhouyi_seg1_v2 共用 ⇒ 要主理人点头 ✓ ✓）。

## 口径 ✓ ✓

| 项 | 取值 | 为什么 |
|---|---|---|
| 连跑次数 | **3** | PRD 写死「连跑三次」✓ ✓ |
| 内建采样 | **关着**（= 生产口径 ✓ ✓） | 2026-12-02 起生产路径不采样 ✓ ✓（口径 ③ 之后判定层确定 ⇒ 采样白花钱 ✓ ✗）⇒ 22 次调用/次 ✓ ✓；`--with-stability` 打开 = **回归哨兵**模式 ✓ ✓ |
| 阈值 | 极差 ≤ **8** ✓ | PRD 写死 ✓ ✓ |
| 达标比例 | ≥ **90%** ✓ | PRD 写死 ✓ ✓ |

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/gate2_proportion.py \\
  --manifest <输出目录>/manifest.json --out-dir <输出目录>
```

⚠️ **清单里的路径写相对路径**（相对清单文件所在目录）✓ ✓
⇒ 仓库里不留盘符 ✓ ✓（CI 卫生那关 ✓ ✗）。

⚠️ **可续跑** ✓ ✓ —— 每组输入的结果单独落一个 JSON ⇒ 中断了重跑会跳过已完成的 ✓ ✓
（一次跑完 ≈ **2 小时** ⇒ 必须后台 + 可续跑 ✓ ✓）。
⚠️ **调用量 = 组数 × 3 × 每次的调用数** ✓ ✓ ⇒ **先算好配额再开跑** ✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

# ⚠️ **复用同一个台子的那一份** ✓ ✓ ——「同一件事只许一份实现」✓ ✓
# → 跑一次的口径、采样的开关、分数复算公式**不许各写一份** ✓ ✗（会漂 ✓ ✗）
from stability_rig import _one_run, analyse  # noqa: E402


THRESHOLD = 8.0
TARGET_RATIO = 0.9
RUNS_PER_INPUT = 3


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _resolve(manifest_dir: Path, path: str) -> str:
    """**相对路径按清单所在目录解** ✓ ✓
    ⇒ 清单里可以写相对路径 ⇒ **仓库里不留盘符** ✓ ✓（CI 卫生那关 ✓ ✗）。"""
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


def run_one_input(
    name: str,
    jd_text: str,
    resume_text: str,
    index,
    runs: int = RUNS_PER_INPUT,
    stability_enabled: bool = True,
    write_cache: bool = True,
) -> Dict[str, Any]:
    """一组输入连跑 N 次 ⇒ 极差 ⇒ 达没达标 ✓ ✓"""
    result: List[Dict[str, Any]] = []
    for i in range(runs):
        print(f"  [{name}] 第 {i + 1}/{runs} 次 …", flush=True)
        r = _one_run(jd_text, resume_text, index, "", False,
                     stability_enabled, write_cache)
        result.append(r)
        print(
            f"  [{name}] 第 {i + 1}/{runs} 次：分数={r['score']} "
            f"要求={r['requirement_count']} 条 证据={r['evidence_count']} 条 "
            f"调用={r['llm_calls']} 耗时={r['elapsed_seconds']}s",
            flush=True,
        )
    report = analyse(result)
    scores = [s for s in report["scores"] if s is not None]
    if not scores:
        # ⚠️ **这一组「不出分」** ⇒ 本门槛对它**不适用** ✓ ✓
        # PRD：覆盖度不足 ⇒ 报告**不出分数**（也不分档）✓ ✓
        # ⇒ 不是「不稳定」，是**没有分数可比** ✓ ✗
        return {
            "name": name,
            "scores": [],
            "raw_scores": report["raw_scores"],
            "真值极差": None,
            "达标": None,
            "不适用": True,
            "不适用原因": "三次跑都没有分数（覆盖度不足 ⇒ 按 PRD 不出分）",
            "判定翻转条数": report["归因"].get("判定翻转条数"),
            "翻转明细": report["翻转明细"],
            "内建自估极差": report["内建自估极差"],
            "调用合计": sum(r["llm_calls"] for r in result),
            "逐次": result,
        }
    if len(scores) < len(result):
        # ⚠️ **有的跑出分、有的没出分** ⇒ 这是**不稳定** ✓ ✗
        # （分数一会儿有一会儿没有 ⇒ 用户看到的结论在变）✓ ✗
        return {
            "name": name,
            "scores": report["scores"],
            "raw_scores": report["raw_scores"],
            "真值极差": None,
            "达标": False,
            "不适用": False,
            "失败原因": (
                f"{len(result)} 次跑里只有 {len(scores)} 次出分 ⇒ "
                "分数一会儿有一会儿没有 ⇒ **不稳定**（不是覆盖度问题）"
            ),
            "判定翻转条数": report["归因"].get("判定翻转条数"),
            "翻转明细": report["翻转明细"],
            "内建自估极差": report["内建自估极差"],
            "调用合计": sum(r["llm_calls"] for r in result),
            "逐次": result,
        }
    return {
        "name": name,
        "scores": report["scores"],
        "raw_scores": report["raw_scores"],
        "真值极差": report["真值极差"],
        "达标": (report["真值极差"] is not None
                 and report["真值极差"] <= THRESHOLD),
        "不适用": False,
        "判定翻转条数": report["归因"].get("判定翻转条数"),
        "翻转明细": report["翻转明细"],
        "内建自估极差": report["内建自估极差"],
        "调用合计": sum(r["llm_calls"] for r in result),
        "逐次": result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="门槛 2 的比例统计（≥10 组输入）")
    parser.add_argument("--manifest", required=True, help="输入清单 JSON")
    parser.add_argument("--out-dir", required=True, help="结果目录（每组一个 JSON）")
    parser.add_argument("--runs", type=int, default=RUNS_PER_INPUT, help="每组连跑几次")
    parser.add_argument(
        "--with-stability", action="store_true",
        help="⚠️ **开着内建采样**（回归哨兵模式）✓ ✓ —— "
             "⚠️ **默认是关掉的** ✓ ✓：生产路径 2026-12-02 起不采样 ✓ ✓ "
             "（口径 ③ 之后判定层确定 ⇒ 采样必然采到同一个值 ⇒ 白花钱 ✓ ✗）✓ ✓ "
             "⇒ **默认这一档才是生产口径** ✓ ✓；"
             "开着采样是**回归哨兵**（判定层一旦被改回吃模型，哨兵会立刻报出来）✓ ✓",
    )
    parser.add_argument(
        "--no-stability", action="store_true",
        help="= 默认（显式写出来用，语义同「不采样」）✓ ✓",
    )
    parser.add_argument(
        "--pure", action="store_true",
        help="走**纯计算**路径（不调模型）✓ ✓ —— **零调用、几分钟出完** ✓ ✓；"
             "⚠️ **不是**门槛 2 的口径（那是模型路径）✓ ✗ "
             "⇒ 只作**交叉验证**用：口径 ③ 之后两条路径**分数逐位相同** ✓ ✓ "
             "（实测：同一份快照，模型路径 59.52955367913149 = 纯计算路径 59.52955367913149 ✓ ✓）",
    )
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 组（0 = 全跑）")
    parser.add_argument(
        "--no-cache", action="store_true",
        help="⚠️ **不写上游缓存** ⇒ 量的是「每次都是全新的上游」那个对照组 ✓ ✓ "
             "⇒ **不是**生产口径 ✓ ✗（生产里第 2、3 次提交命中缓存 ✓ ✓）",
    )
    parser.add_argument(
        "--allow-model-calls", action="store_true",
        help="⚠️ **确认要烧真调用**（Task B 教训，2026-12-13）：不带 --pure 的默认路径"
             "会真实调用判定模型（≈ 每要求 1 次 × 组数 × 轮数，50 组 ≈ 1215 次，"
             "吃共享配额）；**测量用途请用 --pure**（口径 ③ 后两路径分数逐位相同）——"
             "只有「门槛 2 稳定性」这类必须量模型路径的场合才加本旗放行。",
    )
    args = parser.parse_args()

    if args.pure:
        # 与 `stability_rig.py` 同一套做法 ✓ ✓ —— 改的是 settings 对象，
        # 它在 `run_analysis` 里是**调用时**读的 ✓ ✓
        from app.services import analysis as analysis_mod
        analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False
    elif not args.allow_model_calls:
        # Task B 超支教训（2026-12-13）：测量跑批误走模型路径，烧了 1215 次判定调用。
        # gate2 与 caliber_probe 不同——它不强制关判定调用，跑之前必须显式认账。
        print("拒绝执行：默认（模型）路径会真实调用判定模型 ——")
        print("  组数 × 轮数 × 每组要求数 ≈ 上千次调用，吃共享配额（MiniMax）。")
        print("  · 只是给 anchor_metrics 备 runs / 测分数？请加 --pure（零调用，两路径同判）。")
        print("  · 确实要量门槛 2 的模型路径稳定性？加 --allow-model-calls 放行。")
        return 2

    manifest = json.loads(_read(args.manifest))
    manifest_dir = Path(args.manifest).resolve().parent
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            print("找不到 admin 用户")
            return 1
        index = load_index(db, with_vectors=False)

        items = manifest["inputs"]
        if args.limit:
            items = items[: args.limit]

        results: List[Dict[str, Any]] = []
        for it in items:
            name = it["name"]
            # ⚠️ **文件名要洗一遍** ✓ ✓ ——
            # 组名里带 `/`（例：`UI/UX设计_01_same_12_uiux`）⇒ Windows 写文件直接炸 ✓ ✗
            # ⇒ 一组失败就带塌整轮 ✓ ✗ ⇒ 洗掉路径非法字符 ✓ ✓
            safe = "".join(
                ("-" if ch in '/\\:*?"<>|' else ch) for ch in name
            ).strip(". ")
            done_path = out_dir / f"{safe}.json"
            if done_path.exists():
                print(f"[{name}] 已有结果 ⇒ 跳过 ✓（续跑）")
                results.append(json.loads(done_path.read_text(encoding="utf-8")))
                continue
            jd_text = _read(_resolve(manifest_dir, it["jd"]))
            resume_text = _read(_resolve(manifest_dir, it["resume"]))
            try:
                res = run_one_input(
                    name, jd_text, resume_text, index,
                    runs=args.runs,
                    stability_enabled=args.with_stability and not args.no_stability,
                    write_cache=not args.no_cache,
                )
            except Exception as exc:  # noqa: BLE001 —— 一组失败不许带塌整轮 ✓ ✓
                print(f"[{name}] ⚠️ 失败：{exc}")
                traceback.print_exc()
                res = {"name": name, "error": str(exc), "scores": [],
                       "真值极差": None, "达标": False}
            done_path.write_text(
                json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            results.append(res)

        ok = [r for r in results if r.get("真值极差") is not None]
        passed = [r for r in ok if r.get("达标")]
        na = [r for r in results if r.get("不适用")]
        ratio = (len(passed) / len(ok)) if ok else 0.0
        calls = sum(r.get("调用合计", 0) for r in results)

        print("\n=== 门槛 2 汇总 ===")
        for r in results:
            rng = r.get("真值极差")
            if r.get("不适用"):
                print(f"  ➖ {r['name']:<28} 不适用（不出分）"
                      f" 分数={r.get('scores')} 调用={r.get('调用合计')}")
                continue
            mark = "✅" if r.get("达标") else "❌"
            print(f"  {mark} {r['name']:<28} 极差={rng} "
                  f"分数={r.get('scores')} 调用={r.get('调用合计')}")
            if r.get("失败原因"):
                print(f"      ↳ {r['失败原因']}")
        print(f"\n达标比例 = {len(passed)}/{len(ok)} = {ratio:.1%}"
              f"（门槛 ≥{TARGET_RATIO:.0%}）")
        if na:
            print(f"⚠️ 不适用 {len(na)} 组（三次跑都没出分 ⇒ 覆盖度不足 ⇒ 按 PRD 不出分）"
                  f" ⇒ 不计入分母 ✓ ✓")
        print(f"总模型调用 = {calls}")

        summary = {
            "组数": len(ok),
            "达标数": len(passed),
            "达标比例": ratio,
            "门槛比例": TARGET_RATIO,
            "极差阈值": THRESHOLD,
            "连跑次数": args.runs,
            "内建采样": args.with_stability and not args.no_stability,
            "上游缓存": not args.no_cache,
            "纯计算路径": args.pure,
            "不适用组数": len(na),
            "总模型调用": calls,
            "逐组": [
                {"name": r["name"], "极差": r.get("真值极差"),
                 "达标": r.get("达标"), "不适用": r.get("不适用"),
                 "scores": r.get("scores")}
                for r in results
            ],
        }
        (out_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"汇总已写入 {out_dir / 'summary.json'}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
