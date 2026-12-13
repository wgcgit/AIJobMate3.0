#!/usr/bin/env python
"""把《文件2》Markdown 标注结果表解析并校验为标准 labels JSON。

校验（任一失败 exit 2）：
  1. 表格行数 = 50；
  2. 组名与 manifest_anchor50.json 逐字一致（双向：多一行/少一行/错一字都报）；
  3. 档位 ∈ {优秀,良好,一般,不匹配}；把握 ∈ {high,medium,low}；
  4. 见过产品分 ∈ {false,true}。

输出：与 anchor50_model_side.json 同构的 labels JSON（说明/标注者/labels[name,band,level,
confidence,seen_score,why]），可直接喂 anchor_metrics.py 的 --labels / --labels-b。

用法：
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/parse_label_md.py \
      <文件2.md> <输出.json> <标注者名>
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "samples", "manifest_anchor50.json")
BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}
CONF = {"high", "medium", "low"}


def fail(msg: str) -> "NoReturn":
    print(f"FAIL: {msg}")
    sys.exit(2)


def main(argv: "list[str]") -> int:
    if len(argv) != 4:
        print(__doc__)
        return 2
    src, out, annotator = argv[1], argv[2], argv[3]

    with io.open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    expected = [g["name"] for g in manifest["inputs"]]

    text = io.open(src, encoding="utf-8").read()
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) != 5 or cells[0] in ("组名", "") or set(cells[0]) <= {"-", " "}:
            continue
        rows.append(cells)
    if not rows:
        fail("没找到标注表格（| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |）")

    seen = [r[0] for r in rows]
    dup = {n for n in seen if seen.count(n) > 1}
    if dup:
        fail(f"组名重复: {sorted(dup)}")
    if sorted(seen) != sorted(expected):
        extra = sorted(set(seen) - set(expected))
        missing = sorted(set(expected) - set(seen))
        fail(f"组名与 manifest 不一致——多: {extra} 缺: {missing}")

    labels = []
    problems = []
    for cells in rows:
        name, band, conf, seen_flag, why = cells
        if band not in BAND_LEVEL:
            problems.append(f"{name}: 档位「{band}」不在四档枚举")
            continue
        if conf not in CONF:
            problems.append(f"{name}: 把握「{conf}」不在 high/medium/low")
            continue
        if seen_flag not in ("false", "true"):
            problems.append(f"{name}: 见过产品分「{seen_flag}」应为 false/true")
            continue
        labels.append({
            "name": name,
            "band": band,
            "level": BAND_LEVEL[band],
            "confidence": conf,
            "seen_score": seen_flag == "true",
            "why": why,
        })
    if problems:
        fail("；".join(problems))

    doc = {
        "说明": f"门槛 1 人工标注（双人独立人工之一）。由 {os.path.basename(src)} 经 exp/parse_label_md.py 校验转换。",
        "标注者": annotator,
        "标注来源": os.path.relpath(src, os.path.dirname(HERE)),
        "labels": labels,
    }
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    n_seen = sum(1 for x in labels if x["seen_score"])
    print(f"OK: {len(labels)} 条 → {out}（标注者={annotator}，见过产品分={n_seen} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
