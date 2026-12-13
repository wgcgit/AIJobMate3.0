#!/usr/bin/env python
"""生成《门槛 1 · 人工标注包》（文件1）—— 主理人 2026-12-13 指定的 MD 全包：

  文件1 = 标注规范 + 全部 50 组 JD/简历原文 + 文件2（标注结果）格式定义与模板
  文件2 = 主理人填写的 Markdown 标注结果表（格式定义在文件1 §2/§3）

只读 samples/ 与 manifest，零模型调用；输出写 docs/。可重复运行（幂等覆盖）。
用法： cd backend && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/generate_labeling_pack.py
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # backend/
SAMPLES = os.path.join(ROOT, "exp", "samples")
MANIFEST = os.path.join(SAMPLES, "manifest_anchor50.json")
OUT = os.path.join(os.path.dirname(ROOT), "docs", "V3.2-门槛1-标注包.md")

BANDS = "优秀 / 良好 / 一般 / 不匹配"


def read_text(path: str) -> str:
    with io.open(path, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n").strip()


def main() -> int:
    with io.open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    groups = manifest["inputs"]
    assert len(groups) == 50, f"manifest 组数 {len(groups)} != 50"

    # 按 family 聚合（保持 manifest 顺序）
    fams: "dict[str, list[dict]]" = {}
    for g in groups:
        fams.setdefault(g["family"], []).append(g)

    L: list[str] = []
    ap = L.append

    ap("# 门槛 1 · 人工标注包（文件1）")
    ap("")
    ap("> 生成于 2026-12-13（`exp/generate_labeling_pack.py`，可重复生成）。")
    ap("> 本文件自包含：**标注规范（§1）+ 文件2 格式定义与模板（§2/§3）+ 全部 50 组 JD 与简历原文（§4）**。")
    ap("> 你只需要：通读 §1 → 复制 §3 模板成文件2 → 对照 §4 逐组填 §3 表格 → 把文件2 交回。")
    ap("")
    ap("## §1 标注规范")
    ap("")
    ap("### 1.1 你要标什么")
    ap("")
    ap("对每组「JD × 简历」给一个**总体匹配档位**（四档），外加把握度与一句话理由。")
    ap("这是门槛 1 的**人工标注**——现有的两份标注（MiniMax-2.7 与 GLM-5.3-Flash）都是模型标注，")
    ap("只有你这份能回答「产品 vs 人」的正式口径。**最终以你的判断为准：是产品向人校准，不是反向。**")
    ap("")
    ap("### 1.2 四档定义")
    ap("")
    ap("| 档位（文件2 里填的词） | level | 判据参照 | 一句话画像 |")
    ap("|---|---|---|---|")
    ap("| 优秀 | 3 | 核心栈逐条被证明 + 硬性门槛（年限/学历）全满足 + 有量化结果 | 这个人我立刻约面 |")
    ap("| 良好 | 2 | 核心栈大多被证明、门槛满足，少量次要项缺证或偏弱 | 值得约，重点面几个点 |")
    ap("| 一般 | 1 | 有相关背景但核心要求缺证明显，或资深度差一截 | 背景沾边，匹配存疑 |")
    ap("| 不匹配 | 0 | 岗位族对不上，或硬性门槛明显不满足 | 明显不合适 |")
    ap("")
    ap("**两个自检问题**（每组心里过一遍）：")
    ap("")
    ap("1. 简历的**最强证据**能不能直接支撑 JD 的**核心要求**？（能 ⇒ 至少「良好」）")
    ap("2. JD 的**硬性门槛**（年限/学历/证书）简历过不过？（不过 ⇒ 至少「一般」以下）")
    ap("")
    ap("⚠️ **「不匹配」是兜底档，该打就打**——把不相干的简历说成「一般」是最伤校准的错误。")
    ap("")
    ap("### 1.3 盲标纪律（红线）")
    ap("")
    ap("1. 标注前与标注期间，**不要看本产品对这 50 组的任何分数、档位、报告**（报告页 / `exp/packs/判定包*.md` / 走查文档）。")
    ap("2. **不要看两份模型标注**（`backend/exp/labels/` 下两个 json）——人机不一致恰恰是有效信息，不是你的错误。")
    ap("3. 组名里的 `same` / `cross` 是**造样设计标签，不是答案**——跨族组里可能有个别真匹配，同族组里也可能有伪匹配；")
    ap("   按你看到的 JD/简历**实际内容**打，组名不要影响判断。（组名可见是为了与两份模型标注同一协议，保证人机可比。）")
    ap("4. 一组一档不横跳；凭整体印象 + 自检问题，不要逐字数 JD 要求凑分。")
    ap("5. 全部 50 组都标（包括明显不合适的）——「没标」不是保守，「不匹配」才是。")
    ap("")
    ap("### 1.4 把握度与诚实标记")
    ap("")
    ap("- **把握**：high / medium / low 三选；拿不准就 medium/low，犹豫本身是数据。")
    ap("- **见过产品分**：如果你碰巧见过某组的产品分数或报告（哪怕一眼），该行填 `true`——这些组会被单独分桶，不进干净口径。")
    ap("")
    ap("## §2 文件2（你的标注结果）格式定义")
    ap("")
    ap("- **形式**：Markdown 文件，主体是 §3 那张 50 行表格的**填写版**（组名列已预填，不许改；行序可以打乱）。")
    ap("- **文件名/路径**：随意（建议 `docs/V3.2-门槛1-标注结果.md`），存好告诉我路径即可。")
    ap("- **表格列**（管道表，与 §3 模板同构）：")
    ap("")
    ap("| 列 | 必填 | 取值 |")
    ap("|---|---|---|---|")
    ap("| 组名 | ✅ | §3 模板预填的 50 个组名，**逐字保留** |")
    ap(f"| 档位 | ✅ | 四选一：{BANDS} |")
    ap("| 把握 | ✅ | high / medium / low |")
    ap("| 见过产品分 | ✅ | false（默认）/ true |")
    ap("| 一句话理由 | 建议 | 给这档一个理由，写给未来的自己 |")
    ap("")
    ap("- **合格标准**：50 行全有档位、无空值、组名与模板逐字一致。我会逐行解析（按 `|` 切列）并先跑名单/枚举校验，再进指标。")
    ap("- 文件头可以随意加说明（我会跳过表格前的所有内容）；表格后不要再附别的内容。")
    ap("")
    ap("## §3 文件2 模板（复制以下整段，逐行填写）")
    ap("")
    ap("```markdown")
    ap("# 门槛 1 · 人工标注结果（文件2）")
    ap("")
    ap("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    ap("|---|---|---|---|---|")
    for g in groups:
        ap(f"| {g['name']} |  |  | false |  |")
    ap("```")
    ap("")
    ap("## §4 标注材料：50 组 JD 与简历原文")
    ap("")
    for fam, gs in fams.items():
        ap(f"### 族：{fam}（{len(gs)} 组）")
        ap("")
        for g in gs:
            kind = "同族" if g["slot"] == "same" else "跨族"
            ap(f"#### {g['name']}（{kind} · JD: {g['jd']} · 简历: {g['resume']}）")
            ap("")
            ap("**JD**")
            ap("")
            ap("```text")
            ap(read_text(os.path.join(SAMPLES, g["jd"])))
            ap("```")
            ap("")
            ap("**简历**")
            ap("")
            ap("```text")
            ap(read_text(os.path.join(SAMPLES, g["resume"])))
            ap("```")
            ap("")

    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    print(f"wrote {OUT}: {len(L)} lines, {os.path.getsize(OUT)} bytes, {len(groups)} groups, {len(fams)} families")
    return 0


if __name__ == "__main__":
    sys.exit(main())
