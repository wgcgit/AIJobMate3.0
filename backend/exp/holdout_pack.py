# -*- coding: utf-8 -*-
"""留出集盲标包生成器 —— 产出两份文件 ✓✓

1. `docs/V3.2-留出集-标注包.md`（**给标注员**）
   每组：**JD 全文 + 简历全文**（**与「门槛 1 · 50 组标注包」同规格** ✓✓）
2. `docs/V3.2-留出集-标注包-结果模板.md`（**两栏并排的共识/分歧裁决表**）

⚠️ **2026-12-15 夜：按 50 组那轮的规格把「产品侧内容」撤出标注包** ✓✓ ——
之前每组还带 **① JD 的逐条要求表**（级别/权重/硬性门槛 = **产品的分类与权重**）
与 **【可选附录】产品逐要求判定与证据**（满足/部分满足/未满足 + 挂靠依据）⇒
⚠️ **附录等于把答案摊在桌上** ⇒ 标注会被产品带跑 ⇒
⚠️ 而且**看过附录就要把该组 `seen_score` 填 true** ⇒ 81 组几乎全变 true
⇒ **「纯盲子集」直接清零** ⇒ 评测里那条「纯盲子集占比 ≥ 0.70」必然不过 ⇒ 留出集白测 ✓✗
⇒ **50 组那轮本来就没有这些**（只有 JD 全文 + 简历全文）⇒ 现在对齐 ✓✓
⇒ **产品侧材料一律留在仓库里给主理人看**（`exp/holdout/*`）⇒ **绝不发标注员** ✓✓

⇒ 想要逐条要求表/产品附录时用 `--req-table` / `--appendix` 单独开（默认全关）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_pack.py \
  --reqs <重放产出的 aijm_caliber_reqs.json 的绝对路径>
```

⚠️ `--reqs` **必须显式给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, HERE)

SAMPLES = os.path.join(BACKEND, "exp", "samples")

LEVEL_CN = {
    "must": "must（硬性要求）",
    "core": "core（核心职责）",
    "nice": "nice（加分项）",
    "plus": "plus（加分项·优选）",
}


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def _esc(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def _req_table(rows: List[Dict[str, Any]]) -> str:
    out = ["| 编号 | 要求原文 | 级别 | 权重 | 硬性门槛 |",
           "|---|---|---|---|---|"]
    for r in rows:
        out.append(
            f"| {r.get('req_code','')} | {_esc(r.get('text',''))} "
            f"| {LEVEL_CN.get(r.get('level'), r.get('level') or '-')} "
            f"| {(r.get('weight') or 0):.4f} "
            f"| {'是' if r.get('is_gate') else '否'} |")
    return "\n".join(out)


def _appendix_table(rows: List[Dict[str, Any]]) -> str:
    out = ["| 编号 | 产品判定 | 挂靠依据 | 检索用词 | 命中信号 |",
           "|---|---|---|---|---|"]
    for r in rows:
        sig = "、".join((r.get("tag_signals") or [])[:5])
        out.append(
            f"| {r.get('req_code','')} | {r.get('state') or '-'} "
            f"| {_esc(r.get('挂靠依据') or '-')} "
            f"| {_esc(r.get('检索用词') or '-')} | {_esc(sig) or '-'} |")
    return "\n".join(out)


def build_pack(manifest: Dict[str, Any],
               groups: Dict[str, List[Dict[str, Any]]],
               with_appendix: bool = False,
               with_req_table: bool = False) -> str:
    inputs = manifest["inputs"]
    L: List[str] = []
    A = L.append
    N = len(inputs)
    A(f"# 留出集 · 人工标注包（盲标 · {N} 组）")
    A("")
    A("> **这份包是给标注员看的作业书** —— 标什么、在哪看、怎么判、交什么格式。")
    A("> 与「门槛 1 · 50 组标注包」**同规格**，但**换了一批从没标过的组**：")
    A("> 这批组的价值在于——**它们的标注结果没参与任何阈值拟合**，")
    A("> 所以能真正回答「0.820 是不是样本内的乐观偏置」。")
    A(">")
    A("> **本包组成**：原留出 60 组（留出**组合**：JD/简历文本来自既有语料，但配对是新的）")
    A("> + 扩样 21 组（其中 **6 份 JD 是全新文本**，与既有语料零重叠）。")
    A(">")
    A(f"> 生成时间：2026-12-15 · 组数：**{N}** · 抽样种子：`{manifest.get('seed')}`")
    A(">")
    A("> ⚠️ **盲标纪律**：标注前**不要**看本产品对这几组的分数/档位/判定包，")
    A("> **不要**打开 `backend/exp/labels/` 下任何标注文件。")
    A("")
    A("---")
    A("")
    A("## §1 标注规范")
    A("")
    A("### 1.1 你要标什么")
    A("")
    A("对**每一组「这份简历配这个 JD」**给一个**总体档位**（四选一），")
    A("外加**一句话理由**。判据是给统一语言的参照——**最终以你的判断为准**：")
    A("是产品要向人的判断校准，不是反过来。")
    A("")
    A("### 1.2 四档定义")
    A("")
    A("| 档位 | level | 判据参照 |")
    A("|---|---|---|")
    A("| **优秀** | 3 | 核心栈逐条被证明 + 硬性门槛（年限/学历）全满足 + 有量化结果。"
      "**「这个人我立刻约面」** |")
    A("| **良好** | 2 | 核心栈大多被证明、门槛满足，少量次要项缺证或偏弱。"
      "**「值得约，重点面几个点」** |")
    A("| **一般** | 1 | 有相关背景但核心要求缺证明显 / 资深度差一截。"
      "**「背景沾边，匹配度存疑」** |")
    A("| **不匹配** | 0 | 族都对不上，或硬性门槛明显不满足。**「明显不合适」**"
      "——这是兜底档，该打就打，**不要把不相干的说成「一般」**（那是最伤校准的错误） |")
    A("")
    A("**两个自检问题**（标注时心里过一遍）：")
    A("")
    A("1. 这份简历的**最强证据**能不能直接支撑 JD 的**核心要求**？（支撑 ⇒ 至少良好）")
    A("2. JD 的**硬性门槛**（年限/学历/证书）简历过不过？（不过 ⇒ 至少一般以下）")
    A("")
    A("`confidence`（high/medium/low）：对这档有多确定，顺手选；拿不准就 medium/low。")
    A("")
    A("### 1.3 盲标纪律（红线）")
    A("")
    A("1. **标注期间与标注之前**，不要看本产品对这批组的任何**分数、档位、报告、判定包**；")
    A("2. **这份包里没有任何产品侧的东西** —— 没有分数、没有档位、没有逐条要求表、"
      "没有产品判定（**与「门槛 1 · 50 组标注包」同规格**）✓✓")
    A("   ⇒ 所以你的判断**天然独立** ⇒ 这批组的标注才是**有效的独立复核** ✓✓")
    A("   ⇒ 若你**从别处**看到了产品对这 81 组的分数/档位/判定（含别的渠道），"
      "**必须**把该组 `seen_score` 填 `true`（哪怕只是瞄了一眼）—— 不诚实标记会让整批结论失真 ✓✓")
    A("3. **不要参考 `backend/exp/labels/` 下任何标注文件**（含 50 组的人工正本与模型标注）；")
    A("4. 一组一档，不反复横跳；凭整体印象 + 上面两个自检问题，"
      "**不要逐条数 JD 要求凑分**；")
    A(f"5. **全部 {N} 组都标**（包括明显不合适的）——「没标」不是保守，「不匹配」才是。")
    A("")
    A("### 1.4 把握度与诚实标记")
    A("")
    A("| 字段 | 取值 | 说明 |")
    A("|---|---|---|")
    A("| `band` | 优秀 / 良好 / 一般 / 不匹配 | 你的总体档位 |")
    A("| `level` | 3 / 2 / 1 / 0 | 与 band 对应 |")
    A("| `confidence` | high / medium / low | 对这档有多确定 |")
    A("| `seen_score` | true / false | "
      "**是否见过本产品对这组的分数/档位/判定**（本包里没有 ⇒ 正常都填 `false`） |")
    A("| `why` | 一句话 | 写给未来的自己核对用，不用长 |")
    A("")
    A("### 1.5 盲标声明（交回时附在文件2 末尾）")
    A("")
    A("```text")
    A("盲标声明")
    A("- 标注人：____________")
    A("- 标注日期：____________")
    A(f"- 我确认：标注期间我没有查看本产品对这 {N} 组的分数、档位或判定；")
    A("  若从任何渠道看过，我已在文件2 里逐组标记 seen_score = true。")
    A("- 我确认：我没有打开 backend/exp/labels/ 下任何既有标注文件作为参考。")
    A(f"- 我确认：{N} 组全部标完，每组一档，没有反复横跳。")
    A("```")
    A("")
    A("---")
    A("")
    A("## §2 文件2（你的标注结果）格式定义")
    A("")
    A("**你要交的是一个 Markdown 文件**（叫「文件2」）——"
      "里面是 §3 那张 81 行表格的**填写版** ✓✓")
    A("")
    A("三种交付方式，**任选一种**（都收）：")
    A("")
    A("**(a) 表格**（§3 的模板）——复制 §3 整段，逐行填写 ⇒ **最省事，推荐** ✓✓")
    A("")
    A("**(b) HTML 标注工具**（更省事：自动存进度、快捷键定档、导出 JSON）——")
    A("")
    A("> 双击打开 `backend/exp/label_tool/holdout81.html` ⇒ 标完点「导出 JSON」⇒")
    A("> 得到的 `holdout81_human_side.json` 直接发回即可（格式见下面的 (c)）✓✓")
    A("")
    A("**(c) JSON**（脚本读的形状）——")
    A("")
    A("```json")
    A("{")
    A(f'  "说明": "留出集人工盲标（{N} 组），2026-12-XX",')
    A('  "标注者": "你的名字",')
    A('  "标注日期": "2026-12-XX",')
    A('  "labels": [')
    A("    {")
    A(f'      "name": "{inputs[0]["name"]}",')
    A('      "band": "优秀",')
    A('      "level": 3,')
    A('      "confidence": "high",')
    A('      "seen_score": false,')
    A('      "why": "一句话理由"')
    A("    }")
    A("  ]")
    A("}")
    A("```")
    A("")
    A("| 字段 | 必填 | 约束 |")
    A("|---|---|---|")
    A(f"| `name` | ✅ | **必须与 §3 模板里的组名逐字一致**（`{inputs[0]['name']}` … `{inputs[-1]['name']}`） |")
    A("| `band` | ✅ | 四选一：`优秀` / `良好` / `一般` / `不匹配` |")
    A("| `level` | ✅ | 与 band 对应：3 / 2 / 1 / 0 |")
    A("| `confidence` | 建议 | `high` / `medium` / `low` |")
    A("| `seen_score` | ✅ | **见过任何产品分数/档位/判定就填 `true`**（本包里没有 ⇒ 正常都 `false`）|")
    A("| `why` | 建议 | 一句话理由 |")
    A("")
    A("**(a) 表格的列定义**（= §3 模板的表头，**逐字照抄，别改列名**）✓✓：")
    A("")
    A("| 列 | 必填 | 取值 | 说明 |")
    A("|---|---|---|---|")
    A(f"| 组名 | ✅ | §3 模板预填的 {N} 个组名（`{inputs[0]['name']}` … `{inputs[-1]['name']}`） | **逐字保留**，不许改、不许加组、不许删组 |")
    A("| 档位 | ✅ | `优秀` / `良好` / `一般` / `不匹配` | 只能填这四个词（填别的 = 这行作废） |")
    A("| 把握 | ✅ | `high` / `medium` / `low` | 拿不准就 medium / low；**留空当 medium** |")
    A("| 见过产品分 | ✅ | `true` / `false` | **留空当 false**；**只要你见过任何产品分数/档位/判定，就必须填 `true`** |")
    A("| 一句话理由 | 建议 | 自由文本 | 给这档一个理由，写给未来的自己 |")
    A("")
    A("**合格标准**（我这边会逐行解析：先跑名单/枚举校验，再进指标）✓✓：")
    A("")
    A(f"- {N} 行**全有档位**、无空值；组名与 §3 模板**逐字一致**（顺序可以打乱）✓✓")
    A("- 表头行可以保留（会被跳过）；文件头可以随便加说明（表格前的内容我都会跳过）；")
    A("- **表格后面不要再附别的表**（合并表、裁决表会被当成你的标注读进来 ⇒ 会被挡住）✓✓")
    A("- 交回时把**整个文件**发回即可（整份发回我也认）✓✓")
    A("")
    A("---")
    A("")
    A("## §3 文件2 模板（复制以下整段，逐行填写）")
    A("")
    A("```markdown")
    A("# 留出集 · 人工标注结果（文件2）")
    A("")
    A("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |")
    A("```")
    A("")
    A("> ⚠️ **「见过产品分」这一列：留空 = false**；**见过任何产品分数/档位/判定 ⇒ 必须填 `true`**")
    A("> ⇒ 这一列会进「纯盲子集占比」那条判据 ⇒ **别一律当没看过** ✓✓")
    A(">")
    A("> 📌 标完后把**这个文件整份发回**即可（末尾可附 §1.5 的盲标声明）✓✓")
    A(">")
    A("> 💡 **不想自己复制？** 现成的空白版已备好：")
    A("> `docs/V3.2-留出集-标注结果1.md`（**标注员 A**）/ `标注结果2.md`（**标注员 B**）")
    A("> —— 各一份，直接填、交回即可 ✓✓")
    A("")
    A("---")
    A("")
    A(f"## §4 标注材料：{len(inputs)} 组 JD 与简历原文")
    A("")
    A("每组只给**两样**：**① JD 全文**、**② 简历全文** ——")
    A("**与「门槛 1 · 50 组标注包」完全同规格** ✓✓")
    A("（⚠️ 这里**没有**产品侧的逐条要求表、**没有**产品判定附录 ⇒ "
      "你的判断不会被产品带跑 ✓✓）")
    A("")
    for it in inputs:
        name = it["name"]
        rows = groups.get(name, [])
        jd_text = _read(os.path.join(SAMPLES, it["jd"]))
        rs_text = _read(os.path.join(SAMPLES, it["resume"]))
        A(f"### {name}")
        A("")
        idx = 1
        if with_req_table:
            A(f"**{'①②③'[idx-1]} JD 的逐条要求（{len(rows)} 条）**")
            A("")
            A(_req_table(rows))
            A("")
            idx += 1
        A(f"**{'①②③'[idx-1]} JD 全文**")
        A("")
        A("```text")
        A(jd_text.strip())
        A("```")
        A("")
        idx += 1
        A(f"**{'①②③'[idx-1]} 简历全文**")
        A("")
        A("```text")
        A(rs_text.strip())
        A("```")
        A("")
        if with_appendix:
            A("**可选附录：产品逐要求判定与证据**（⚠️ **没有分数、没有档位、没有聚合结果**；"
              "看过就把该组 `seen_score` 填 `true`）")
            A("")
            A(_appendix_table(rows))
            A("")
    return "\n".join(L) + "\n"


def build_template(manifest: Dict[str, Any]) -> str:
    inputs = manifest["inputs"]
    L: List[str] = []
    A = L.append
    A("# 留出集 · 人工标注结果（两栏并排 · 共识/分歧裁决）")
    A("")
    A("> **合并规则**（与 50 组合并版同款）：")
    A("> 两名标注员**档位相同** ⇒ 取该档位，`confidence` 取两人较高者，"
      "理由取标注员 A 的一句，`seen_score` 取两人**或**值；")
    A("> **档位不同** ⇒ 进入裁决（由主理人依据 JD 原文与简历原文裁决），"
      "理由列前缀 `【裁决】`，`confidence` 记 `high`。")
    A("")
    A(f"组数：**{len(inputs)}** · 抽样种子：`{manifest.get('seed')}`")
    A("")
    A("---")
    A("")
    A("## §1 标注员 A 的提交")
    A("")
    A("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |")
    A("")
    A("## §2 标注员 B 的提交")
    A("")
    A("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |")
    A("")
    A("## §3 合并表（共识/分歧裁决）")
    A("")
    A("`档位` 列填合并后的档位；共识填档位本身，分歧裁决后填档位并在理由列前缀 `【裁决】`；"
      "理由列前缀 `【共识】` 表示两人一致。")
    A("")
    A("| 组名 | A 档位 | B 档位 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |  |  |")
    A("")
    A("## §4 裁决记录（只填分歧组）")
    A("")
    A("| 组名 | A 档位 | B 档位 | 裁决档位 | 裁决依据 |")
    A("|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |")
    A("")
    A("## §5 汇总（复核时填）")
    A("")
    A("| 指标 | 值 |")
    A("|---|---|")
    A("| 标注组数 |  |")
    A("| 双人共识组数 |  |")
    A("| 双人分歧组数 |  |")
    A("| 分歧率 |  |")
    A("| `seen_score=true` 的组数 |  |")
    A("| 纯盲子集组数（`seen_score=false`） |  |")
    A("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集盲标包生成器")
    ap.add_argument("--manifest", default=os.path.join(
        BACKEND, "exp", "samples", "manifest_holdout60.json"))
    ap.add_argument("--reqs", default="",
                    help="重放产出的 aijm_caliber_reqs.json 绝对路径"
                         "（**只有要逐条要求表/产品附录时才需要**）✓✓")
    ap.add_argument("--out", default=os.path.join(
        ROOT, "docs", "V3.2-留出集-标注包.md"))
    ap.add_argument("--template-out", default="",
                    help="⚠️ **默认不生成**「结果模板」—— 已被**两份独立答案纸**取代"
                         "（`docs/V3.2-留出集-标注结果1.md` / `标注结果2.md`）⇒ "
                         "与 50 组那轮同规格 ✓✓（真要再生成就显式给路径）")
    ap.add_argument("--appendix", action="store_true",
                    help="**加回**产品逐要求判定附录（⚠️ 会污染盲标 ⇒ 默认不加）")
    ap.add_argument("--req-table", action="store_true",
                    help="**加回**JD 逐条要求表（含产品侧的级别/权重 ⇒ 默认不加）")
    ap.add_argument("--selection", default="",
                    help="选点映射 JSON（留出名 → 宇宙普查名）；给了就从普查名取行")
    args = ap.parse_args()

    manifest = json.loads(_read(args.manifest))
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    if args.reqs:
        rows = json.loads(_read(args.reqs))
        for r in rows:
            groups[r.get("组")].append(r)
        for k in groups:
            groups[k].sort(key=lambda r: r.get("req_code") or "")
    elif args.appendix or args.req_table:
        print("!! --appendix / --req-table 需要 --reqs ⇒ 停下。")
        return 2

    # 留出名 → 重放里的组名（默认同名；给了映射就换名）✓✓
    alias: Dict[str, str] = {}
    if args.selection:
        sel = json.loads(_read(args.selection))["selection"]
        alias = {it["name"]: it["census_name"] for it in sel}

    names = [it["name"] for it in manifest["inputs"]]
    if args.reqs:
        missing = [n for n in names if alias.get(n, n) not in groups]
        if missing:
            print(f"!! 重放产物里缺 {len(missing)} 组：{missing[:5]} ⇒ 停下。")
            return 2
        if alias:
            groups = {n: groups[alias.get(n, n)] for n in names}
    else:
        print("⇒ 不带 --reqs ⇒ **不生成逐条要求表/产品附录** ⇒ 标注包里只有 JD 全文 + 简历全文 ✓✓")

    pack = build_pack(manifest, groups, with_appendix=args.appendix,
                      with_req_table=args.req_table)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(pack)
    print(f"标注包已生成：{args.out}（{len(names)} 组，{len(pack)} 字符）")
    if args.template_out:
        tpl = build_template(manifest)
        with open(args.template_out, "w", encoding="utf-8") as fh:
            fh.write(tpl)
        print(f"结果模板已生成：{args.template_out}（{len(tpl)} 字符）")
    else:
        print("⇒ 未生成「结果模板」⇒ 请用**两份独立答案纸**"
              "（docs/V3.2-留出集-标注结果1.md / 标注结果2.md）✓✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
