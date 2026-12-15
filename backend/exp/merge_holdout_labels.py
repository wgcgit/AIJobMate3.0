# -*- coding: utf-8 -*-
"""**留出集盲标合并** —— 两份提交 ⇒ 正本 JSON（`exp/labels/holdout81_human.json`）✓✓

## 为什么要有这个脚本 ✓✓

留出集 81 组的标注包（`docs/V3.2-留出集-标注包.md`）§2 已经规定好交付格式
（**表格**或 **JSON**）✓✓ ⇒ 但**合并那一步没有工具**：
`exp/merge_human_labels.py` 写死了 50 组那份（R1/R2 两个文件名 + 锚定集专属的裁决表）✓✗
⇒ ⇒ **盲标回来时，最后一公里要靠手工敲 JSON** ⇒ **容易转录错、也容易悄悄少几组** ✓ ✗
⇒ 本脚本补上这一公里 ✓✓

## 合并规则（**与 50 组合并版同款**，不另立口径）✓✓

1. **共识行**（两份 band 相同）⇒
   档位取共识；`confidence` 取两人**较高**者（独立一致 ⇒ 更有信心）；
   `why` 取**标注员 A** 的一句；`seen_score` 取两人**或**值（任一人看过产品侧就算看过）✓✓
2. **分歧行** ⇒ **一律不擅自决定** ✓✓
   - **相邻档**（|Δlevel| = 1）⇒ 列入**待裁决清单**（打印 + 写 `--adjudications` 文件）
     ⇒ 由主理人依据 JD/简历原文裁决（与 50 组那版的裁决机制同款）✓✓
   - **非相邻档**（|Δlevel| ≥ 2）⇒ **直接停下报错** ⇒ 口径冲突，不能自动合 ✓✗
3. **只交一份** ⇒ 直接用该份（标注者数记 1，并在输出里标明）✓✓

## ⚠️ 口径纪律 ✓✓

* **不猜、不补、不默认** ✓✓ —— 缺组、非法档位、非法 level 一律 **报错停下** ✓✓
  （宁可停下让人来看，也不把「猜出来的档」喂给评估脚本）✓✓
* **不碰判据**（`exp/holdout_eval.py::CRITERIA` 不动）✓✓
* **纯离线**：不调模型、不连库、不写产品数据 ✓✓
* ⚠️ **只搬运标注人的判断**，裁决只写进 `--adjudications` 文件（**由主理人填**），
  填好后重跑本脚本并带 `--adjudications` ⇒ 那时分歧行才被裁决值覆盖 ✓✓

## 用法 ✓✓

```bash
cd backend
# ① 两份都是 JSON
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_holdout_labels.py \
  --a exp/labels/inbox/holdout81_A.json --b exp/labels/inbox/holdout81_B.json \
  --adjudications exp/labels/inbox/holdout81_adjudications.json \
  --out exp/labels/holdout81_human.json

# ② 交的是表格（标注包 §3 的模板）⇒ 直接喂 Markdown 也认
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_holdout_labels.py \
  --a exp/labels/inbox/holdout81_A.md --out exp/labels/holdout81_human.json
#    ⇒ **整份结果模板原样发回来也认** ✓✓（只读标注员自己填的那一节：§1 或 §2）
#    ⇒ §3 合并表 / §4 裁决记录 / §5 汇总 一律不读（那是主理人用的）✓✓

# ③ 合并完 ⇒ 跑判据（阈值一个字没动过）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_eval.py --eval
```

## 退出码（**与派发说明写的一致**）✓✓

| 码 | 意思 |
|---|---|
| `0` | 已落盘正本 ✓ |
| `2` | **数据不对**（缺组 / 多组 / 非法档位 / 格式不对 / 提交里混了 §1 与 §2 / 两人档位不相邻）⇒ **不落盘** ✓✓ |
| `3` | 落盘了待裁决清单，但**有相邻档分歧** ⇒ 主理人裁决后带 `--adjudications` 重跑 ✓✓ |
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
ROOT = os.path.dirname(BACKEND)

#: 四档 ↔ level ✓✓
BAND_LEVEL = {"不匹配": 0, "一般": 1, "良好": 2, "优秀": 3}
LEVEL_BAND = {v: k for k, v in BAND_LEVEL.items()}
CONF_ORDER = {"low": 1, "medium": 2, "high": 3}
#: 留出集的组名（`留出_01` … `留出_81`）✓✓
NAME_RE = re.compile(r"^留出_(\d{2})$")
#: 结果模板里的小节标题（`## §1 标注员 A 的提交` …）✓✓
SECTION_RE = re.compile(r"^#{1,6}\s*(?:§\s*)?(\d+)\b")
#: **只有这两节是「提交」**（§3 是合并表、§4 是裁决记录、§5 是汇总 ⇒ 一律不读）✓✓
SUBMIT_SECTIONS = {1, 2}


def _read(path: str) -> str:
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _fail(msg: str, code: int = 2) -> None:
    """**数据不对 ⇒ 打印原因 + 退出码 2** ✓✓

    ⚠️ 退出码契约（与 `docs/V3.2-留出集-标注-派发说明.md` 一致）✓✓：
      * `0` = 已落盘 ✓
      * `2` = **数据不对**（缺组 / 非法档位 / 格式不对 / 两人档位不相邻 / 提交里混了两节）✓✓
      * `3` = 落盘了，但**有相邻档分歧待主理人裁决** ✓✓
    ⇒ 以前这些「数据不对」是 `SystemExit(消息)` ⇒ 退出码 **1** ⇒ 与写好的文档对不上 ✓✗
    ⇒ 现在统一成 2 ⇒ **文档与行为一致**，脚本化调用才不会被坑 ✓✓
    """
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def parse_json_submission(text: str) -> List[Dict[str, Any]]:
    """JSON 交付（标注包 §2 的形状）✓✓

    ⚠️ **空档位 = 没标** ⇒ 跳过（不是报错）✓✓
    —— 这条对 **HTML 工具导出**尤其关键：工具**永远导出全部 81 行**，
    没标的那几行 `band` 是空字符串 ⇒ 若当错误处理 ⇒ 标注员一交就被打回，
    而报的错是「留出_02 的档位非法：''」⇒ **完全误导** ✓ ✗
    ⇒ 真正「缺组」由 `--expect` 闸去抓（消息直说缺哪几组）✓✓
    """
    data = json.loads(text)
    rows = data.get("labels")
    if not isinstance(rows, list):
        _fail("!! JSON 里没有 labels 数组 ⇒ 停下")
    labelled = [r for r in rows if str(r.get("band") or "").strip()]
    if not labelled:
        left = data.get("未标注组数")
        extra = f"（工具报「未标注组数：{left}」）" if left is not None else ""
        _fail(f"!! 这份 JSON 里**一格档位都没填**{extra} ⇒ 是不是还没标完就导出了？"
              "⇒ 请标完再导出 ⇒ 停下")
    if len(labelled) < len(rows):
        skipped = len(rows) - len(labelled)
        print(f"⇒ 这份里有 {skipped} 组没标档位 ⇒ 已跳过"
              f"（缺组由 --expect 闸去抓）✓✓")
    return labelled


def parse_markdown_submission(text: str) -> List[Dict[str, Any]]:
    """表格交付（标注包 §3 的模板）✓✓

    表格列：`| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |` ✓✓
    ⇒ **允许标注员用 `是/否` 写见过产品分** ✓✓

    ⚠️ **按小节读** ✓✓（2026-12-15 夜修）—— 标注员交回的是**整份结果模板** ✓✓
    ⇒ 里面同时有 §1（A 的表）、§2（B 的表）、§3（合并表）、§4、§5 ⇒
    **只读 §1/§2**（提交小节）⇒ §3/§4/§5 一律跳过 ✓✓
    ⇒ 否则：① §2 的空行会让合并在**第一行**就报「档位非法：''」✓✗
    ⇒ ② §3 填好后会被**静默覆盖** §1/§2 的行（同名后写覆盖）✓✗ ⇒ 现在都不会了 ✓✓
    ⇒ 没有小节标题的**裸表**（只贴一张表回来）也算提交 ✓✓
    """
    out: List[Dict[str, Any]] = []
    section = 0
    for line in text.splitlines():
        line = line.strip()
        m = SECTION_RE.match(line)
        if m:
            section = int(m.group(1))
            continue
        if not line.startswith("|"):
            continue
        if section and section not in SUBMIT_SECTIONS:
            continue          # §3/§4/§5 ⇒ 不是「提交」⇒ 跳过 ✓✓
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 5:
            continue
        name = cells[0]
        if not NAME_RE.match(name):
            continue          # 表头/分隔行/别的表 ⇒ 跳过 ✓✓
        band = cells[1]
        conf = cells[2] or "medium"
        seen = cells[3].strip().lower() in ("true", "是", "yes", "y", "1")
        why = cells[4] if len(cells) > 4 else ""
        out.append({"name": name, "band": band, "confidence": conf,
                    "seen_score": seen, "why": why, "section": section})
    return out


def _pick_markdown_section(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """从整份模板里挑出**标注员真正填的那一节** ✓✓

    * 填了档位的小节 ⇒ 候选 ✓✓
    * **只有一节有内容** ⇒ 用它（最常见：各自一份模板、只填自己那节）✓✓
    * **两节都有内容** ⇒ 停下报错（这一份里混了两个人的表）✓✓
    * **一节都没填** ⇒ 停下报错 ✓✓
    * 同一小节里**同名组出现两次且档位不同** ⇒ 停下报错（防手滑重复行）✓✓
    """
    if not rows:
        _fail("!! 没读到任何 `留出_XX` 行 ⇒ 文件格式不对？⇒ 停下")
    filled = {r.get("section", 0) for r in rows if str(r.get("band") or "").strip()}
    if not filled:
        _fail("!! 读到表了，但**没一格档位是填的** ⇒ 停下"
                         "（检查是不是填在了 §3 合并表里 —— 那是给主理人用的）")
    if len(filled) > 1:
        _fail(
            f"!! 这一份里 §{sorted(filled)} 都填了内容 ⇒ 一份里混了两个人的表 ⇒ 停下。\n"
            f"   ⇒ 请让 A、B 各自发回**自己那一份**（只含自己填的那节）⇒ "
            f"或把两节拆成两个文件再交 ✓✓")
    sec = next(iter(filled))
    picked = [r for r in rows if r.get("section", 0) == sec]
    # ⚠️ 空档位 = **没填**（模板里留白）⇒ 跳过；**但缺组由 expect 闸去抓** ✓✓
    picked = [r for r in picked if str(r.get("band") or "").strip()]
    seen: Dict[str, str] = {}
    for r in picked:
        n, b = r["name"], str(r["band"]).strip()
        if n in seen and seen[n] != b:
            _fail(f"!! {n} 在同一份里出现两次且档位不同"
                             f"（{seen[n]} vs {b}）⇒ 停下")
        seen[n] = b
    if not picked:
        _fail("!! 挑中的小节里没有填了档位的行 ⇒ 停下")
    return picked


def _check_dup_json(rows: List[Dict[str, Any]]) -> None:
    """JSON 提交里同名组出现两次且内容不同 ⇒ 停下 ✓✓"""
    seen: Dict[str, str] = {}
    for r in rows:
        n = str(r.get("name", "")).strip()
        b = str(r.get("band") or "").strip()
        if n in seen and seen[n] != b:
            _fail(f"!! {n} 在同一份里出现两次且档位不同"
                             f"（{seen[n]} vs {b}）⇒ 停下")
        seen[n] = b



def load_submission(path: str) -> Tuple[str, List[Dict[str, Any]]]:
    """按内容判格式（JSON 还是表格）✓✓ ⇒ 返回 (标注者, 行)"""
    text = _read(path)
    who = ""
    if text.lstrip().startswith("{"):
        data = json.loads(text)
        who = str(data.get("标注者") or data.get("标注者名") or
                   os.path.splitext(os.path.basename(path))[0])
        rows = parse_json_submission(text)
        _check_dup_json(rows)
    else:
        who = os.path.splitext(os.path.basename(path))[0]
        rows = _pick_markdown_section(parse_markdown_submission(text))
    return who, rows


def norm_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """校验 + 补 level ✓✓（band 与 level 不一致 ⇒ 报错）✓"""
    name = str(row.get("name", "")).strip()
    band = str(row.get("band", "")).strip()
    if band not in BAND_LEVEL:
        _fail(f"!! {name} 的档位非法：{band!r} ⇒ 停下")
    lvl = row.get("level")
    if lvl is None or str(lvl).strip() == "":
        lvl = BAND_LEVEL[band]
    try:
        lvl = int(lvl)
    except (TypeError, ValueError):
        _fail(f"!! {name} 的 level 非法：{lvl!r} ⇒ 停下")
    if lvl not in LEVEL_BAND or LEVEL_BAND[lvl] != band:
        _fail(f"!! {name} 的 band/level 不一致："
                         f"{band!r} vs {lvl!r} ⇒ 停下")
    conf = str(row.get("confidence") or "medium").strip().lower()
    if conf not in CONF_ORDER:
        conf = "medium"
    seen = row.get("seen_score")
    if isinstance(seen, str):
        seen = seen.strip().lower() in ("true", "是", "yes", "y", "1")
    return {
        "name": name,
        "band": band,
        "level": lvl,
        "confidence": conf,
        "seen_score": bool(seen),
        "why": str(row.get("why") or "").strip(),
    }


def merge(a_rows: List[Dict[str, Any]],
          b_rows: Optional[List[Dict[str, Any]]],
          adjudications: Dict[str, Dict[str, Any]],
          ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """合并 + 统计 ✓✓"""
    a_map = {r["name"]: r for r in (norm_row(r) for r in a_rows)}
    b_map: Dict[str, Dict[str, Any]] = {}
    if b_rows:
        b_map = {r["name"]: r for r in (norm_row(r) for r in b_rows)}

    names = sorted(set(a_map) | set(b_map))
    if not names:
        _fail("!! 一行都没读到 ⇒ 停下（文件格式不对？）")

    merged: List[Dict[str, Any]] = []
    stats = {"共识": 0, "单人": 0, "相邻档待裁决": 0, "已裁决": 0}
    pending: Dict[str, Dict[str, Any]] = {}
    for n in names:
        ra = a_map.get(n)
        rb = b_map.get(n)
        if ra and rb:
            if ra["band"] == rb["band"]:
                stats["共识"] += 1
                band = ra["band"]
                conf = (ra["confidence"] if CONF_ORDER[ra["confidence"]]
                        >= CONF_ORDER[rb["confidence"]] else rb["confidence"])
                why = ra["why"] or rb["why"]
                seen = ra["seen_score"] or rb["seen_score"]
            else:
                da = abs(ra["level"] - rb["level"])
                adj = adjudications.get(n)
                adj_band = str((adj or {}).get("band") or "").strip()
                if adj and adj_band in BAND_LEVEL:
                    stats["已裁决"] += 1
                    band = adj_band
                    why = f"【裁决】{adj.get('why', '')}".strip()
                    conf = "high"
                    seen = ra["seen_score"] or rb["seen_score"]
                elif adj:
                    # ⚠️ 裁决表里这一行**还没填 band**（或填了非法值）⇒ 仍算「待裁决」✓✓
                    # ⇒ 否则会把**空档位**写进正本 ⇒ 评估脚本拿到一个空 band ⇒ 静默算错 ✓ ✗
                    stats["相邻档待裁决"] += 1
                    pending[n] = {
                        "A": ra["band"], "B": rb["band"],
                        "A理由": ra["why"], "B理由": rb["why"],
                        "档距": da,
                        "裁决模板": {"band": "", "why": ""},
                    }
                    continue
                elif da == 1:
                    stats["相邻档待裁决"] += 1
                    pending[n] = {
                        "A": ra["band"], "B": rb["band"],
                        "A理由": ra["why"], "B理由": rb["why"],
                        "档距": da,
                        "裁决模板": {"band": "", "why": ""},
                    }
                    continue
                else:
                    _fail(
                        f"!! {n} 两人档位不相邻（{ra['band']} vs {rb['band']}）"
                        f"⇒ 口径冲突，停下")
        else:
            stats["单人"] += 1
            only = ra or rb
            band, conf = only["band"], only["confidence"]
            why, seen = only["why"], only["seen_score"]
        merged.append({
            "name": n, "band": band, "level": BAND_LEVEL[band],
            "confidence": conf, "seen_score": bool(seen), "why": why,
        })
    return merged, {"统计": stats, "待裁决": pending}


def _build_merged_md(merged: List[Dict[str, Any]],
                     info: Dict[str, Any],
                     who_a: str,
                     who_b: str,
                     n_expect: int) -> str:
    """**合并版 Markdown 表** ✓✓ —— 与「门槛 1 · 标注结果-合并.md」**同规格** ✓✓

    * 理由列前缀：**【共识】** / **【裁决】** / **【单人】** ✓✓
    * 末尾附**汇总**（组数 / 共识 / 分歧 / 待裁决 / `seen_score=true` 数）✓✓
    """
    L: List[str] = []
    A = L.append
    A("# 留出集 · 人工标注结果（合并版）")
    A("")
    A(f"> 合并规则：两份独立盲标**共识直接合并**；**相邻档分歧按 JD 原文证据裁决**"
      f"（裁决理由在理由列，主理人可逐行推翻 ⇒ 改 `--adjudications` 文件后重跑即可再生成）。")
    A(">")
    A(f"> 标注员：{who_a}" + (f" + {who_b}" if who_b else "（单人）")
      + f" · 组数：**{n_expect}**")
    A(">")
    A("> **怎么生成这份表**（收到两份提交后，主理人跑）：")
    A(">")
    A("> ```bash")
    A("> cd backend")
    A("> PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_holdout_labels.py \\")
    A(">   --a \"<标注员 A 的提交>\" --b \"<标注员 B 的提交>\" \\")
    A(">   --expect 81 --out exp/labels/holdout81_human.json \\")
    A(">   --md-out ../docs/V3.2-留出集-标注结果-合并.md")
    A("> # exit 0 = 已合并 · exit 3 = 有相邻档分歧待裁决（裁决后带 --adjudications 重跑）")
    A("> #        · exit 2 = 数据不对（缺组/多组/非法档位/格式不对）")
    A("> ```")
    A(">")
    A("> **裁决**：相邻档分歧由主理人依据 JD 原文与简历原文逐组定档，写进 "
      "`--adjudications` 文件（`{\"组名\": {\"band\": \"良好\", \"why\": \"证据句\"}}`）"
      "⇒ 再跑一次同一条命令 ⇒ 分歧行变成【裁决】✓✓")
    A("")
    A("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|")
    adj_names = set(info.get("已裁决", []) or [])
    for r in merged:
        why = r.get("why") or ""
        if not why:
            why = "（无理由）"
        if not why.startswith("【"):
            why = ("【共识】" if len(why) and r["name"] not in adj_names
                   else "【单人】") + why
        A(f"| {r['name']} | {r['band']} | {r['confidence']} | "
          f"{str(bool(r.get('seen_score'))).lower()} | {why} |")
    A("")
    A("## 汇总")
    A("")
    A("| 指标 | 值 |")
    A("|---|---|")
    A(f"| 标注组数 | {len(merged)} |")
    A(f"| 双人共识组数 | {info['统计'].get('共识', 0)} |")
    A(f"| 双人分歧组数 | {info['统计'].get('相邻档待裁决', 0) + info['统计'].get('已裁决', 0)} |")
    A(f"| 已裁决组数 | {info['统计'].get('已裁决', 0)} |")
    A(f"| 仍待裁决组数 | {len(info.get('待裁决', {}))} |")
    A(f"| 单人提交组数 | {info['统计'].get('单人', 0)} |")
    A(f"| `seen_score=true` 的组数 | {sum(1 for r in merged if r.get('seen_score'))} |")
    A(f"| 纯盲子集组数（`seen_score=false`） | {sum(1 for r in merged if not r.get('seen_score'))} |")
    A("")
    return "\n".join(L) + "\n"


def _write_pending(path: str, pending: Dict[str, Any]) -> None:
    """**把待裁决清单写成「主理人填 band/why」就能用的文件** ✓✓

    ⚠️ 2026-12-15 深夜发现：**这个文件从来没被写过** ✓ ✗
    —— 脚本 docstring 与合并版 Markdown 都写着「写 `--adjudications` 文件」，
    而代码只**读**不写 ⇒ 待裁决清单只在 stdout 里 ⇒ 主理人得**手抄**一份 JSON
    ⇒ 文档承诺与行为不符 ⇒ 照文档办事会卡住 ✓ ✗

    ⇒ 现在：有相邻档分歧且**没给裁决表**时 ⇒ 把清单落盘（模板里 band/why 留空）✓✓
    ⇒ 填好 band/why 后**原样重跑**同一命令 ⇒ 分歧行才被裁决值覆盖 ✓✓
    """
    if not path:
        print("    ⇒ 提示：加 `--adjudications <路径>` 可让这份清单自动落盘"
              "（本次没给路径 ⇒ 只打印在下面）")
        print("    ⇒ 清单 JSON（填 band/why 后原样重跑本命令）：")
        print(json.dumps({n: {"band": "", "why": "",
                              "A": d.get("A"), "B": d.get("B")}
                          for n, d in pending.items()},
                         ensure_ascii=False, indent=2))
        return
    existing: Dict[str, Any] = {}
    if os.path.exists(path):
        try:
            existing = json.loads(_read(path))
        except Exception:
            existing = {}
    doc: Dict[str, Any] = {}
    for n, d in pending.items():
        old = existing.get(n) if isinstance(existing, dict) else None
        old = old if isinstance(old, dict) else {}
        doc[n] = {"band": str(old.get("band") or ""),
                  "why": str(old.get("why") or ""),
                  "A": d.get("A"), "B": d.get("B"), "档距": d.get("档距")}
    # ⇒ 已经填好的裁决（本次没分歧的组）**原样保留** ⇒ 别把主理人填的抹掉 ✓✓
    if isinstance(existing, dict):
        for n, v in existing.items():
            if n not in doc and isinstance(v, dict):
                doc[n] = v
    abs_path = os.path.abspath(path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with io.open(abs_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(f"[写出] {abs_path}（待裁决 {len(doc)} 组）")
    print("    ⇒ 填每行的 `band`（优秀/良好/一般/不匹配）与 `why`（一句话理由）")
    print("    ⇒ 填好后**原样重跑本命令**（带上同一个 --adjudications）⇒ 分歧行被裁决值覆盖 ✓✓")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="留出集盲标合并 ⇒ exp/labels/holdout81_human.json（正本）")
    ap.add_argument("--a", required=True, help="标注员 A 的提交（JSON 或表格）")
    ap.add_argument("--b", default="", help="标注员 B 的提交（可选）")
    ap.add_argument("--adjudications", default="",
                    help="主理人裁决表 JSON（{'组名': {'band': '良好', 'why': '证据句'}}）")
    ap.add_argument("--out", default=os.path.join(HERE, "labels",
                                                  "holdout81_human.json"))
    ap.add_argument("--expect", type=int, default=81,
                    help="应有的组数（缺组 ⇒ 报错停下；当前标注包 = 81 组）")
    ap.add_argument("--manifest", default="",
                    help="**组名清单**（给了就用清单里的组名当「应有组名」⇒ 别的样本用同款机制）✓✓")
    ap.add_argument("--md-out", default="",
                    help="**合并版 Markdown 表**的输出路径（与 50 组那轮同规格）✓✓")
    args = ap.parse_args()

    who_a, a_rows = load_submission(args.a)
    who_b, b_rows = ("", [])
    if args.b:
        who_b, b_rows = load_submission(args.b)
        if not b_rows:
            _fail("!! 标注员 B 的文件读到 0 行 ⇒ 停下")

    adjudications: Dict[str, Dict[str, Any]] = {}
    if args.adjudications and os.path.exists(args.adjudications):
        adjudications = json.loads(_read(args.adjudications))

    merged, info = merge(a_rows, b_rows or None, adjudications)

    got = {r["name"] for r in merged}
    pending_names = set(info["待裁决"])
    # ⚠️ **应有组名清单** ✓✓ ——
    #   默认 = 留出集的 `留出_01`…`留出_<expect>`；
    #   给了 `--manifest` ⇒ **清单里的组名就是应有组名**（别的样本用同款机制）✓✓
    if args.manifest:
        _man = json.loads(_read(args.manifest))
        expected = [i["name"] for i in _man.get("inputs", [])]
    else:
        expected = [f"留出_{i:02d}" for i in range(1, args.expect + 1)]
    if args.expect and len(expected) != args.expect:
        print(f"[组数] 清单里有 {len(expected)} 组，但 --expect={args.expect} ⇒ 停下")
        return 2
    exp_set = set(expected)
    missing = [n for n in expected if n not in got and n not in pending_names]
    # ⚠️ **多出来的组**（提交里有、但超出应有组名清单）⇒ 停下 ✓✓
    # ⇒ 否则「只标了前 60 组」会**假装完整**地写出一份「81 组正本」⇒ 评估脚本照样能跑 ⇒ **静默半份** ⚠️
    extra = sorted(n for n in got if n not in pending_names and n not in exp_set)
    if extra:
        print(f"[多组] 提交里有 {len(extra)} 组超出 --expect={args.expect} 的范围："
              f"{', '.join(extra[:12])}" + (" …" if len(extra) > 12 else ""))
        print("    ⇒ 说明 --expect 与这批标注包对不上 ⇒ 停下（别把半份当正本）")
        return 2
    print(f"[读入] A={who_a}（{len(a_rows)} 行）"
          + (f" · B={who_b}（{len(b_rows)} 行）" if who_b else " · B=（无）"))
    print(f"[合并] {info['统计']}")
    if info["待裁决"]:
        print(f"[待裁决] {len(info['待裁决'])} 组（相邻档分歧 ⇒ 要主理人裁决）")
        for n, d in info["待裁决"].items():
            print(f"    {n}: A={d['A']} / B={d['B']} —— {d['A理由']} || {d['B理由']}")
    if missing:
        print(f"[缺组] {len(missing)} 组没标：{', '.join(missing[:12])}"
              + (" …" if len(missing) > 12 else ""))
        print("    ⇒ 缺组就不写正本（宁可不写，也不要喂半份给评估脚本）")
        return 2
    if info["待裁决"]:
        # ⚠️ **只要还有待裁决 ⇒ 一律不落正本** ✓✓
        # ⇒ 哪怕「给了裁决文件」也一样：文件里可能**有组还没填 band**（或填了非法值）
        # ⇒ 以前写成 `and not adjudications` ⇒ 那种情况下会**默默写出一份少了几组的正本** ✓ ✗
        # ⇒ 而 `--expect` 的缺组闸**不算**待裁决组（它们是分歧，不是缺）⇒ 闸放行 ⇒ 半份正本流到评估脚本 ⚠️
        print("    ⇒ 还有相邻档分歧没裁决 ⇒ 正本先不落盘"
              "（宁可不写，也不要喂半份给评估脚本）")
        _write_pending(args.adjudications, info["待裁决"])
        return 3

    out_doc = {
        "说明": f"盲标正本（{args.expect} 组）"
                f"：标注员 {who_a}" + (f" + {who_b}" if who_b else "（单人）")
                + (" + 主理人裁决" if adjudications else ""),
        "标注者": who_a + (f" + {who_b}" if who_b else ""),
        "合并规则": "共识取 A 的理由 + 较高把握 + seen_score 取或；"
                    "相邻档分歧走主理人裁决；不相邻档直接停下",
        "labels": merged,
    }
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with io.open(out_path, "w", encoding="utf-8") as f:
        json.dump(out_doc, f, ensure_ascii=False, indent=1)
    print(f"[写出] {out_path}（{len(merged)} 组）")
    if args.md_out:
        md_path = os.path.abspath(args.md_out)
        os.makedirs(os.path.dirname(md_path), exist_ok=True)
        with io.open(md_path, "w", encoding="utf-8") as f:
            f.write(_build_merged_md(merged, info, who_a, who_b, args.expect))
        print(f"[写出] {md_path}（合并版表格，与 50 组那版同规格）")
    print(f"[下一步] PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe "
          f"exp/holdout_eval.py --eval --labels {out_path} "
          f"--freeze-file exp/holdout/holdout81_product_scores_final.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
