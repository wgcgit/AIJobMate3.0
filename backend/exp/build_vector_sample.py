"""with_vectors 采纳路径探针的**样本构建** —— 离线、零模型调用、只读库缓存

## 为什么要有这个脚本 ✓ ✓

采纳路径（`docs/V3.2-拍板执行-20261213.md` §二·附）第一步要实测
「打开向量检索」的收益/损害。**成本先算**：锚定集 50 组共 1215 条要求
⇒ 全量 = **225 个唯一检索查询**（跨组去重后）> 200 次 embedding ⇒
按纪律走**抽样方案** —— 本脚本把「向量最可能起作用/最可能坏事」的
要求挑出来，产出 `--vector-sample` JSON 给 `exp/caliber_probe.py --with-vectors`。

## 抽样面（四个来源，取并集）

| 来源 | 挑法 | 为什么 |
|---|---|---|
| **触发面（Task B 11 条）** | `retrieval_query` 整串回退生效、且在 Task B 爆炸半径清单里 | capability 丢具名 token 的那批 —— 向量检索宣称要救的正是它们 |
| **B 类 8 靶** | `exp/recheck_b_class.py` 的 `B_ITEMS` | 「证据在却判未证明」的靶子 —— 换锚能否翻正 |
| **挂靠并列 top-20** | 离线对齐后 top1/top2 分差最小（并列=分差 0 优先，按分差升序取 20） | tie-break 实证治不了（立项卡 α）—— 向量分是**第三把**破并列的刀 |
| **挂不上（全部）** | 现制探针产物里 `挂上词表=False` 的全部要求 | 向量分支一开，`candidates[0].score>0` 恒成立 ⇒ **这批全体变挂上** —— 这是开关最大的单一效应，必须全数实测、逐条审计语义 |

⇒ 并集去重后逐条算检索串（`retrieval_query` 同款公式）⇒ `queries` 去重。
embedding 在探针跑的时候才发生（**本脚本零调用** ✓ ✓）。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_vector_sample.py \
    --out <样本 JSON 路径>
```

⚠️ `--reqs` 缺省 = `%TEMP%/aijm_caliber/aijm_caliber_reqs.json`（现制探针的权威产物）
⇒ 没有就先跑一遍 `exp/caliber_probe.py`（默认旗）✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.services.alignment import align_requirements  # noqa: E402
from app.services.input_cache import load_jd_requirements  # noqa: E402
from app.services.structuring import jd_hash  # noqa: E402
from app.services.vocabulary import retrieval_query  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

#: **触发面（Task B 爆炸半径 11 条）** —— (JD 文件名, req_code)。
#: 出处：波 2.5 Task B 的 `taskB_trigger_scan.json`（progress.md L1690「爆炸半径
#: 11 条要求/6 个 JD」）；JD 文件名 ↔ 组名经 manifest 映射。
#: ⚠️ 现制触发面全量 55 条（同一公式在全部 50 组上现算），本表只取其中
#: **有 Task B 实测行为的 11 条**进样本；其余 44 条低风险（现制已挂上、
#: 锚已在 Task B 逐条核过语义），**抽样外推**如实标注 ✓ ✓。
TASKB_TRIGGER_PAIRS: List[Tuple[str, str]] = [
    ("jd_01_trade.txt", "R05"),
    ("jd_02_ecom.txt", "R08"),
    ("jd_02_ecom.txt", "R24"),
    ("jd_03_data.txt", "R17"),
    ("jd_04_frontend.txt", "R14"),
    ("jd_04_frontend.txt", "R15"),
    ("jd_04_frontend.txt", "R17"),
    ("jd_04_frontend.txt", "R20"),
    ("jd_05_qa.txt", "R12"),
    ("jd_08_uiux.txt", "R16"),
    ("jd_10_operation.txt", "R14"),
]

#: 挂靠并列取多少条 ✓ ✓（采纳路径给的配额）
N_TIES = 20


def _resolve(manifest_dir: Path, path: str) -> str:
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


def main() -> int:
    ap = argparse.ArgumentParser(description="with_vectors 探针的抽样构建（零模型调用）")
    ap.add_argument("--manifest", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "samples", "manifest_anchor50.json"))
    ap.add_argument("--reqs", default="", help="现制探针产物 reqs JSON（缺省 %TEMP%/aijm_caliber）")
    ap.add_argument("--out", required=True, help="样本 JSON 输出路径")
    args = ap.parse_args()

    reqs_path = args.reqs or os.path.join(
        tempfile.gettempdir(), "aijm_caliber", "aijm_caliber_reqs.json")
    reqs_dump = json.loads(Path(reqs_path).read_text(encoding="utf-8"))

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    manifest_dir = Path(args.manifest).resolve().parent
    jd_to_group = {}
    for item in manifest["inputs"]:
        jd_to_group[Path(item["jd"]).name] = item["name"]

    # ---- ① 挂不上（现制产物）----
    unaligned: Dict[Tuple[str, str], List[str]] = {}
    for r in reqs_dump:
        if not r.get("挂上词表"):
            unaligned[(r["组"], r["req_code"])] = ["挂不上"]
    print(f"① 挂不上（现制产物）：{len(unaligned)} 条")

    # ---- ② B 类 8 靶 ----
    from exp.recheck_b_class import B_ITEMS  # noqa: PLC0415  单一事实源
    b_map = {(g, rc): ["B类靶"] for g, rc in B_ITEMS}
    print(f"② B 类 8 靶：{len(b_map)} 条")

    # ---- ③ 触发面（Task B 11 条）+ 触发面全量计数 ----
    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
        per_group: Dict[str, List] = {}
        n_trigger_all = 0
        for item in manifest["inputs"]:
            g = item["name"]
            jd_text = Path(_resolve(manifest_dir, item["jd"])).read_text(encoding="utf-8")
            reqs = load_jd_requirements(db, jd_hash(jd_text))
            if not reqs:
                continue
            per_group[g] = reqs
            for r in reqs:
                cap, txt = r.capability or "", r.text or ""
                q = retrieval_query(cap, txt)
                if cap.strip() and txt.strip() and q == txt and q != cap:
                    n_trigger_all += 1
        taskb = {}
        for jd_name, rc in TASKB_TRIGGER_PAIRS:
            g = jd_to_group.get(jd_name)
            if g:
                taskb[(g, rc)] = ["触发面TaskB11"]
        print(f"③ 触发面：现制全量 {n_trigger_all} 条，进样本的 Task B 11 条："
              f"{len(taskb)} 条")

        # ---- ④ 挂靠并列 top-20（离线对齐，纯计算）----
        ties: List[Dict] = []
        for item in manifest["inputs"]:
            g = item["name"]
            reqs = per_group.get(g)
            if not reqs:
                continue
            res = align_requirements(reqs, index)
            for r in reqs:
                cands = (res.traces.get(r.req_code) or {}).get("candidates") or []
                if len(cands) < 2:
                    continue
                s1, s2 = cands[0]["score"], cands[1]["score"]
                ties.append({
                    "组": g, "req_code": r.req_code, "margin": round(s1 - s2, 9),
                    "top1": s1, "top2": s2,
                    "n_tied": sum(1 for c in cands
                                  if abs(c["score"] - s1) < 1e-9),
                    "top1_tag": cands[0]["tag_name"], "top2_tag": cands[1]["tag_name"],
                })
        # 并列最多的优先：分差升序 ⇒ 并列条数降序 ⇒ 并列里 top1 分高的优先
        ties.sort(key=lambda t: (t["margin"], -t["n_tied"], -t["top1"]))
        tie_sel: Dict[Tuple[str, str], Dict] = {}
        for t in ties[:N_TIES]:
            tie_sel[(t["组"], t["req_code"])] = t
        print(f"④ 有≥2候选的要求 {len(ties)} 条，其中并列（分差 0）"
              f" {sum(1 for t in ties if t['margin'] == 0)} 条；"
              f"按分差升序取 {len(tie_sel)} 条进样本")
    finally:
        db.close()

    # ---- 合并四源（按组配检索串）----
    sample_reqs: Dict[Tuple[str, str], Dict] = {}
    missing_reqs = []
    for source_map, tag in ((unaligned, "挂不上"), (b_map, "B类靶"),
                            (taskb, "触发面TaskB11"), (tie_sel, "并列top20")):
        for key, extra in source_map.items():
            g, rc = key
            row = sample_reqs.get(key)
            if row is None:
                # 检索串要从缓存要求现算 —— 组里找 req_code
                req = next((r for r in per_group.get(g, [])
                            if r.req_code == rc), None)
                if req is None:
                    missing_reqs.append(key)
                    continue
                row = {
                    "组": g, "req_code": rc,
                    "text": req.text or "",
                    "query": retrieval_query(req.capability or "", req.text or ""),
                    "来源": [],
                }
                sample_reqs[key] = row
            if tag not in row["来源"]:
                row["来源"].append(tag)
            # 并列条目带上并列信息（分差/并列数/竞争双方），供逐条语义审计
            if tag == "并列top20" and isinstance(extra, dict):
                row["并列"] = extra

    queries = sorted({row["query"] for row in sample_reqs.values() if row["query"]})
    out = {
        "说明": "with_vectors 探针样本 —— 四源并集（挂不上全部 / B类8靶 / "
                "触发面TaskB11 / 挂靠并列top20）；queries 去重后逐条 1 次 embedding 请求",
        "现制触发面全量": n_trigger_all,
        "样本要求数": len(sample_reqs),
        "唯一查询数": len(queries),
        "缺失（不在缓存里）": [list(k) for k in missing_reqs],
        "requirements": sorted(
            (r for r in sample_reqs.values()),
            key=lambda r: (r["组"], r["req_code"]),
        ),
        "queries": queries,
    }
    Path(args.out).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n样本要求数 {len(sample_reqs)}（缺失 {len(missing_reqs)}）"
          f"　唯一查询数 {len(queries)}（= 全量 embedding 请求数，单批 1 条）")
    if missing_reqs:
        print(f"⚠️ 缺失键（不在 50 组缓存里）：{missing_reqs}")
    print(f"已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
