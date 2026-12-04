"""误判体检 —— 把 U2（走查 20 组）里「**找问题**」这一步做完

## 这脚本干什么 ✓ ✓

人工走查 20 组判定，要花 ≈1 小时**找**哪里不合理 ⇒ 然后才轮到「认/不认」。

⚠️ **「找」这一步是机械的** ✓ ✓ —— 判定包里已经有逐条的
`hit_signal_count`（命中几项信号）、`cited`（引用的证据原文）、`state`、`score`
⇒ ⇒ **四种最常见的误判都能机算出来** ✓ ✓：

| # | 误判 | 机算判据 |
|---|---|---|
| **A** | **单信号要求被判「部分满足/1」** | `hit_signal_count == 1` 且 `state == 部分满足` 且 `score == 1` ⇒ 命中数够 1 就该「满足」却卡在 1 分 ⇒ ⚠️ **门槛项（学历/专业）全中** ⇒ 根因是「时效锚点」 |
| **B** | **同一份证据，一条说满足、另一条说没找到** | 某行判「简历未证明」，但**别的行引用的证据原文里出现了这条要求的关键词**（最长公共子串 ≥4 字）⇒ ⇒ 说明证据明明在，是这条挂错标签/信号没匹配上 |
| **C** | **引用的证据跟这条要求根本无关** | 某行判「满足/部分满足」，但它引用的证据原文里**没有这条要求的任何关键词** ⇒ ⇒ 「蹭命中」（泛用信号顶上去的） |
| **D** | **年限要求被判「满足」** | 要求原文含「N 年以上」却判「满足」⇒ ⇒ 年限被当普通能力判了 ⇒ 假阳性 |

⇒ 输出：**一张待确认的疑点表**（每条给出组、要求、状态、证据原文、根因、建议）
⇒ ⇒ 主理人只需**逐条认/不认** ⇒ 从「找 1 小时」变成「认 15 分钟」✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/judgement_audit.py
```

⚠️ **它只标「可疑」，不下结论** ✓ ✓ —— 最终判断仍归人 ✓ ✓。
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_PACK = os.path.join(os.path.dirname(__file__), "packs", "判定包_20261203.json")

#: 年限要求的判据 ✓ ✓
YEAR_RE = re.compile(r"[0-9０-９]+\s*年\s*(以上|以上或|及以上|\+|plus)", re.I)

#: 拉丁词（如 Java / Redis / Spring）✓ ✓
_LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#.]*")


def _related(requirement: str, quote: str) -> bool:
    """这条要求与这段证据**有没有关系** ✓ ✓。

    ⚠️ **不用词项集合交集** ✓ ✓ —— 词项切分会把「订单系统后端开发」切成碎片
    ⇒ 交集非空却毫无意义 ⇒ 满屏假阳性 ✓ ✗；
    ⇒ 也**不用「整句包含」** ⇒ 「精通 Java」的证据原文就是 "Java" ⇒ 整句不包含 ⇒ 也会误判 ✓ ✗。

    ⇒ ⇒ **两段式** ✓ ✓：
    1. **中文 2-gram**：要求的原文里任何**连续两个汉字**出现在证据里 ⇒ 就算相关
       （「本科及以上学历」⇒「本科」出现在「…软件工程 本科」⇒ 相关 ✓ ✓）
    2. **拉丁词**：要求里的拉丁词（不区分大小写）出现在证据里 ⇒ 算相关
       （「精通 Java」⇒ "java" 出现在 "Java" ⇒ 相关 ✓ ✓）
    """
    if not requirement or not quote:
        return False
    rq = requirement.lower()
    qq = quote.lower()
    for w in _LATIN_RE.findall(rq):
        if len(w) >= 2 and w in qq:
            return True
    cjk = [ch for ch in rq if "一" <= ch <= "鿿"]
    for i in range(len(cjk) - 1):
        if (cjk[i] + cjk[i + 1]) in qq:
            return True
    return False


def _lcs_len(a: str, b: str, cap: int = 8) -> int:
    """**最长公共子串**长度 ✓ ✓（B 类用；要够长才算「同一件事」）。

    ⚠️ 不用词项集合 ⇒ 同上：碎片交集没有意义 ✓ ✓。
    """
    if not a or not b:
        return 0
    b = b.lower()
    best = 0
    prev = [0] * (len(b) + 1)
    for ch in a.lower():
        cur = [0] * (len(b) + 1)
        for j, bj in enumerate(b, start=1):
            if ch == bj:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
        if best >= cap:
            return best
    return best


def audit(pack_path: str) -> Dict[str, Any]:
    with open(pack_path, encoding="utf-8") as f:
        groups: List[Dict[str, Any]] = json.load(f)

    findings: List[Dict[str, Any]] = []
    stat = Counter()

    for g in groups:
        rows = g.get("rows") or []
        # **本组所有被引用过的证据原文** ⇒ 供 B 类查「证据明明在」✓ ✓
        all_quotes: List[Tuple[str, str]] = []
        for r in rows:
            for c in (r.get("cited") or []):
                all_quotes.append((c.get("ev_code", ""), c.get("quote", "")))

        for r in rows:
            state = r.get("state") or ""
            score = r.get("score")
            text = r.get("text") or ""
            code = r.get("req_code")
            hit = r.get("hit_signal_count")
            cited = r.get("cited") or []
            quotes = [c.get("quote", "") for c in cited]

            # ---- A：单信号要求被判「部分满足/1」✓ ✓
            if state == "部分满足" and score == 1 and hit == 1:
                stat["A"] += 1
                findings.append({
                    "类": "A", "组": g.get("name"), "req_code": code,
                    "要求": text, "级别": r.get("level"),
                    "状态": state, "分数": score, "命中信号数": hit,
                    "门槛": r.get("gate_state"),
                    "证据": quotes,
                    "根因": "命中数只有 1 却卡在 s=1 ⇒ 根因是「时效锚点」："
                            "证据全是 5 年前（学历 2018 年毕业）⇒ 判「不新鲜」"
                            " ⇒ 学历永不过期却按时效扣分",
                    "建议": "学历/学位/专业类要求不适用时效锚点"
                            "（实测见《V3.1-判定层缺陷清单.md》§3.3）",
                })

            # ---- B：判「简历未证明」，但证据原文里明明有这条要求的关键词 ✓ ✓
            if state == "简历未证明":
                best = ("", 0)
                for ev_code, q in all_quotes:
                    ov = _lcs_len(text, q)
                    if ov > best[1]:
                        best = (f"{ev_code}: {q}", ov)
                if best[1] >= 4:
                    stat["B"] += 1
                    findings.append({
                        "类": "B", "组": g.get("name"), "req_code": code,
                        "要求": text, "级别": r.get("level"),
                        "状态": state, "分数": score, "命中信号数": hit,
                        "门槛": r.get("gate_state"),
                        "证据": [best[0]],
                        "根因": f"本组别的条目引用的证据里出现了本条要求的关键词"
                                f"（公共片段 {best[1]} 字）⇒ **证据在，却说没找到**"
                                f" ⇒ 挂靠到了信号对不上的标签",
                        "建议": "查这条挂到了哪个标签、靠哪个信号挂上去的"
                                "（`exp/vocab_signal_audit.py` 有毒标签榜）",
                    })

            # ---- C：判「满足/部分满足」，但引用的证据跟这条要求无关 ✓ ✓
            if state in ("满足", "部分满足") and quotes:
                if not any(_related(text, q) for q in quotes):
                    stat["C"] += 1
                    findings.append({
                        "类": "C", "组": g.get("name"), "req_code": code,
                        "要求": text, "级别": r.get("level"),
                        "状态": state, "分数": score, "命中信号数": hit,
                        "门槛": r.get("gate_state"),
                        "证据": quotes,
                        "根因": "引用的证据原文里**没有这条要求的任何关键词**"
                                " ⇒ 「蹭命中」：命中的是**泛用信号**，不是这条要求本身",
                        "建议": "查这条挂到了哪个标签、命中的是哪条泛用信号"
                                "⇒ 泛用信号要从 `required_signals` 里剔掉",
                    })

            # ---- D：年限要求被判「满足」⇒ 假阳性 ✓ ✓
            if state == "满足" and YEAR_RE.search(text):
                stat["D"] += 1
                findings.append({
                    "类": "D", "组": g.get("name"), "req_code": code,
                    "要求": text, "级别": r.get("level"),
                    "状态": state, "分数": score, "命中信号数": hit,
                    "门槛": r.get("gate_state"),
                    "证据": quotes,
                    "根因": "**年限要求被判「满足」** ⇒ 但年限没法靠关键词命中"
                            " ⇒ 它是靠**别的信号**蹭到的 ⇒ 假阳性",
                    "建议": "年限要「抽取工作年限 + 数值比较」单独判"
                            "（这条债已经记在案：年限门槛坏着）",
                })

    # **按要求原文聚合** ⇒ 同一类错误往往在每一组都出现 ✓ ✓
    by_text: Dict[Tuple[str, str], int] = Counter()
    for f in findings:
        by_text[(f["类"], f["要求"])] += 1

    # ⇒ ⇒ **强/弱分级** ✓ ✓ ——
    # A/B/D 的判据是**机算可判的**（命中数、字面重叠、年限模式）⇒ 强 ✓ ✓
    # C 的判据是「字面无重叠」⇒ 但**语义相关也可能是对的**
    # （「计算机相关专业」vs 证据「软件工程 本科」⇒ 语义对、字面不重叠）⇒ 弱 ✓ ✓
    strong = [f for f in findings if f["类"] in ("A", "B", "D")]
    weak = [f for f in findings if f["类"] == "C"]

    return {
        "组数": len(groups),
        "疑点总数": len(findings),
        "强疑点数": len(strong),
        "弱疑点数": len(weak),
        "按类": dict(stat),
        "findings": findings,
        "聚合": [{"类": k[0], "要求": k[1], "出现组数": v}
                 for k, v in by_text.most_common()],
    }


def _write_markdown(res: Dict[str, Any], path: str) -> None:
    """**给主理人看的那份：markdown 表** ✓ ✓ ⇒ 逐条「认 / 不认」即可 ✓ ✓"""
    strong = [f for f in res["findings"] if f["类"] in ("A", "B", "D")]
    weak = [f for f in res["findings"] if f["类"] == "C"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("# 判定走查 —— 待确认的疑点表（U2）\n\n")
        f.write(f"> 判定包 20 组　强疑点 **{len(strong)}** 条"
                f"　弱疑点 **{len(weak)}** 条\n")
        f.write("> ⇒ **强疑点**（A/B/D）：判据机算 ⇒ 大概率是真缺陷 ⇒ **逐条认/不认**\n")
        f.write("> ⇒ **弱疑点**（C）：字面无重叠 ⇒ 语义可能仍对 ⇒ **只标可疑，不必逐条看**\n\n")
        f.write("| # | 类 | 组 | 条 | 要求 | 级别 | 判定 | 命中 | 根因 | 证据 |\n")
        f.write("|---|---|---|---|---|---|---|---|---|---|\n")
        for i, x in enumerate(strong, 1):
            ev = "；".join((x["证据"] or [])[:2]).replace("|", "/")[:120]
            f.write(
                f"| {i} | **{x['类']}** | {x['组']} | {x['req_code']} "
                f"| {x['要求']} | {x['级别']} | {x['状态']}/{x['分数']} "
                f"| {x['命中信号数']} | {x['根因'][:70]} | {ev} |\n"
            )
        f.write("\n---\n\n## 弱疑点（只标可疑，不必逐条看）\n\n")
        f.write("| # | 类 | 组 | 条 | 要求 | 判定 | 引用的证据 |\n")
        f.write("|---|---|---|---|---|---|---|\n")
        for i, x in enumerate(weak, 1):
            ev = "；".join((x["证据"] or [])[:2]).replace("|", "/")[:100]
            f.write(f"| {i} | C | {x['组']} | {x['req_code']} | {x['要求']} "
                    f"| {x['状态']}/{x['分数']} | {ev} |\n")


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PACK
    res = audit(path)
    print(f"判定包：{path}")
    print(f"组数 {res['组数']}　疑点合计 {res['疑点总数']}")
    print(f"**强疑点 {res['强疑点数']} 条**（A/B/D：判据机算 ⇒ 大概率是真缺陷）"
          f"　**弱疑点 {res['弱疑点数']} 条**（C：字面无重叠 ⇒ 语义可能仍对 ⇒ 只标可疑）")
    print(f"按类：{res['按类']}")
    print()
    print("=== 聚合（同一类错误在多少组里出现）===")
    for a in res["聚合"][:30]:
        print(f"  [{a['类']}] {a['出现组数']:>2} 组　{a['要求']}")
    print()
    print("=== 明细（前 40 条）===")
    for f in res["findings"][:40]:
        print(f"[{f['类']}] {f['组']} / {f['req_code']}　「{f['要求']}」"
              f"（{f['级别']}｜{f['状态']}/{f['分数']}｜命中 {f['命中信号数']} 项"
              f"｜门槛 {f['门槛']}）")
        print(f"      根因：{f['根因']}")
        for q in (f["证据"] or [])[:2]:
            print(f"      证据：{q[:80]}")
        print(f"      建议：{f['建议']}")
        print()

    out_dir = os.path.dirname(path)
    out = os.path.join(out_dir, "误判体检_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f"明细已写入 {out}")

    md = os.path.join(out_dir, "误判体检_20261204.md")
    _write_markdown(res, md)
    print(f"待确认表已写入 {md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
