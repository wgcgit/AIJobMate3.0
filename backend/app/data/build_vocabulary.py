r"""词表构建 —— V2.0 种子 → V3.1 受控能力词表 + 同义词

设计要点（与《C2-词表形态可行性核对》一致）：

1. **按行建模**：词表条目是「族 × 名字」的组合，不是「名字」。
   `抗压能力` 横跨 9 个族，各族 desc 不同，别名也必须各自派生。
   V2.0 用 `WHERE standard_name = 'X'` 写同义词，于是别名被灌进全部同名行；
   名字写错时静默插 0 行。

2. **显式 id 绑定**：词表 SQL 写出确定的 `id`，同义词 SQL 直接引用这个 id，
   不再靠名字反查 —— 从根上消除「插 0 行 / 插多行」两种失败模式。

3. **反斜杠归一**（14 条）：MySQL 存的是字面反斜杠，模型输出不是，精确匹配永不相等。

4. **同名跨域消歧**：`canonical_id` 指向规范条目。检索时先按 `family_id` 粗筛，
   族内靠 canonical_id 唯一。

用法：
    python -m app.data.build_vocabulary --source <seed_standard_tags.sql> --out-dir <dir>
"""

import argparse
import collections
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple

sys.stdout.reconfigure(encoding="utf-8")

# 与 app/data/standard_tags_seed.py 相同的分隔符规则
SIGNAL_SPLIT = re.compile(r"[、，,；;/]")
_MYSQL_ESC = re.compile(r"\\(['\"\\])")

# 名称后缀（去掉后得到核心词）
NAME_SUFFIX = re.compile(
    r"(开发|框架|技术|工具|能力|经验|方案|设计|管理|测试|优化|部署|应用|分析|"
    r"运营|策划|监控|治理|集成|建模|训练|推理|服务|体系|规范|引擎|组件|库|语言|"
    r"平台|系统|架构|算法|网络|安全|数据|产品|策略|流程|建设|支持|营销)$"
)

# 技术 token 提取
TECH_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-_/]{1,30}")

# 派生别名时要剔除的通用词
GENERIC_TOKENS = {
    "api", "web", "io", "ui", "ux", "qa", "it", "ai", "ml", "dl", "nlp", "llm",
    "saas", "paas", "iaas", "erp", "crm", "hr", "bi", "etl", "olap", "cdn", "mvc",
    "http", "https", "tcp", "ip", "nosql", "tdd", "sso", "rpc", "orm", "sdk", "ide",
    "json", "xml", "yaml", "csv", "pdf", "excel", "ppt", "word", "3d", "2d",
    "vr", "ar", "iot", "5g", "ci", "cd", "os", "pc",
}


# ---------------------------------------------------------------- 解析与归一


def parse_seed_sql(path: str) -> List[Dict]:
    """解析 seed_standard_tags.sql，返回 [{cat,dom,name,desc,prio,enable}]"""
    content = open(path, encoding="utf-8").read()
    pattern = re.compile(
        r"\('([^']*)',\s*'([^']*)',\s*'((?:[^'\\]|\\.)*)',\s*'((?:[^'\\]|\\.)*)',\s*'(\w+)',\s*(\d)\)"
    )
    rows = []
    for cat, dom, name, desc, prio, enable in pattern.findall(content):
        rows.append({
            "cat": cat,
            "dom": dom,
            "name": mysql_unescape(name),
            "desc": mysql_unescape(desc),
            "prio": prio,
            "enable": int(enable),
        })
    return rows


def mysql_unescape(value: str) -> str:
    r"""MySQL 字符串字面量反转义：`\\` → `\`，`\'` → `'`"""
    return _MYSQL_ESC.sub(r"\1", value).replace("\\\\", "\\")


def mysql_escape(value: str) -> str:
    """MySQL 字符串字面量转义（写回 SQL 时用）"""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def normalize_name(name: str) -> str:
    """标准名归一：去掉 markdown 转义残留。

    `Node\\.js后端开发` → `Node.js后端开发`
    `CSS\\-in\\-JS方案` → `CSS-in-JS方案`
    `C\\#/\\.NET后端开发` → `C#/.NET后端开发`
    """
    return name.replace("\\", "").strip()


def clean_rows(rows: List[Dict]) -> List[Dict]:
    """反斜杠归一 + 补 family_id/canonical_id + 分配确定 id"""
    for r in rows:
        r["name"] = normalize_name(r["name"])
        r["desc"] = (r["desc"] or "").replace("\\", "")
        # 岗位族 = 二级领域。C2 核对结论：45 个二级领域就是 45 个岗位族，
        # 不必另造一套族划分（PRD 原先的「3–5 族」上限可以放开）。
        r["family_id"] = r["dom"]

    by_name: Dict[str, List[int]] = collections.defaultdict(list)
    for i, r in enumerate(rows):
        by_name[r["name"]].append(i)

    for name, idxs in by_name.items():
        best = sorted(
            idxs,
            key=lambda i: (0 if rows[i]["prio"] == "core" else 1, 0 if rows[i]["enable"] else 1, i),
        )[0]
        for i in idxs:
            rows[i]["canonical_id"] = best + 1

    for i, r in enumerate(rows):
        r["id"] = i + 1
    return rows


# ---------------------------------------------------------------- 信号与别名


def derive_signals(desc: str, limit: int = 6) -> List[str]:
    """由 tag_desc 派生证据信号。

    tag_desc 是「使用X进行Y、Z、W」句式，本身就是信号短语串。
    """
    parts = []
    for raw in SIGNAL_SPLIT.split(desc or ""):
        p = raw.strip().strip("。；;，,、")
        if not p:
            continue
        if len(p) > 30:
            p = p[-30:]
        if p and p not in parts:
            parts.append(p)
    return parts[:limit]


def derive_aliases(row: Dict) -> List[str]:
    """从一条（族 × 名字）记录派生别名。

    三个来源，按质量排序：
    1. `desc` 里的拉丁技术词（`基于FastAPI构建…` → fastapi）—— 最准确
    2. 名称去掉中文后缀后的核心词（`MySQL数据库开发` → mysql数据库）
    3. 名称本身的小写形式

    对中文软技能条目（无拉丁词、无可去后缀的核心词），
    改用 `desc` 的信号短语本身（`领导力` → 团队引领 / 目标感召 / 激励赋能）——
    这些短语就是 JD 里会出现的实际写法。
    """
    name = row["name"]
    desc = row.get("desc", "") or ""
    out: List[str] = []

    # 1. 拉丁技术词
    latin: List[str] = []
    for tok in TECH_TOKEN.findall(desc):
        t = tok.strip("._-/").lower()
        if not t or len(t) < 2 or t in GENERIC_TOKENS:
            continue
        latin.append(t)
    out.extend(latin)

    # 2. 名称去掉中文后缀后的核心词
    m = NAME_SUFFIX.search(name)
    core = ""
    if m and m.start() > 0:
        core = name[: m.start()].lower()
        if len(core) >= 2:
            out.append(core)

    # 3. 中文条目兜底：desc 的信号短语就是别名
    #    判据是「有没有**可用**的拉丁别名」，而不是「desc 里有没有拉丁字母」——
    #    `PageObject设计模式` 的 desc 只有 'UI'，属于通用词会被过滤，
    #    若按有无拉丁字母判断就会漏掉它的信号短语。
    if not latin and not core:
        for frag in SIGNAL_SPLIT.split(desc):
            frag = frag.strip().strip("。；;，,、")
            if 2 <= len(frag) <= 10:
                out.append(frag.lower())

    # 名字本身不作为别名 —— 检索时按标准名精确匹配即可，
    # 同义词表只承担「写法不同但意思相同」的职责。
    seen = set()
    clean = []
    for s in out:
        s = s.strip().lower()
        if not s or s == name.lower() or s in seen:
            continue
        seen.add(s)
        clean.append(s)
    return clean


# ---------------------------------------------------------------- 输出


def build_vocabulary_sql(rows: List[Dict]) -> str:
    """生成标准词表 SQL（含新增字段），id 显式写出"""
    families = collections.Counter(r["dom"] for r in rows)

    out = [
        "-- V3.1 受控能力词表（由 V2.0 种子清洗生成）",
        f"-- 共 {len(rows)} 条，{len(families)} 个岗位族",
        "-- 新增字段：family_id（岗位族）、canonical_id（同名跨域消歧）、",
        "--           required_signals（证据信号，自动派生）、negative_signals（否定式，人工补）",
        "-- id 显式写出，同义词表直接引用，不靠名字反查。",
        "",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS = 0;",
        "",
        "DELETE FROM `standard_ability_tags`;",
        "",
    ]

    batch_size = 100
    flat = sorted(rows, key=lambda r: (r["dom"], r["id"]))
    for i in range(0, len(flat), batch_size):
        chunk = flat[i:i + batch_size]
        values = []
        for r in chunk:
            signals = json.dumps(derive_signals(r["desc"]), ensure_ascii=False)
            values.append(
                "({id}, '{cat}', '{dom}', '{fam}', '{name}', '{desc}', {canon}, '{sig}', '[]', '{prio}', {en})".format(
                    id=r["id"],
                    cat=mysql_escape(r["cat"]),
                    dom=mysql_escape(r["dom"]),
                    fam=mysql_escape(r["dom"]),
                    name=mysql_escape(r["name"]),
                    desc=mysql_escape(r["desc"][:500]),
                    canon=r["canonical_id"],
                    sig=mysql_escape(signals),
                    prio=r["prio"],
                    en=r["enable"],
                )
            )
        out.append(
            f"-- Batch {i // batch_size + 1}: {len(chunk)} rows\n"
            "INSERT INTO `standard_ability_tags`\n"
            " (`id`, `level1_category`, `level2_domain`, `family_id`, `standard_name`, `tag_desc`,\n"
            "  `canonical_id`, `required_signals`, `negative_signals`, `default_priority`, `enable`)\n"
            " VALUES\n" + ",\n".join(values) + ";"
        )

    out.append("")
    out.append("SET FOREIGN_KEY_CHECKS = 1;")
    out.append(f"\nSELECT '{len(flat)} tags in {len(families)} families' AS status;")
    return "\n".join(out)


def build_synonyms_sql(rows: List[Dict], extra: Dict[int, List[str]] | None = None) -> Tuple[str, int, Dict[str, List[str]]]:
    """生成同义词 SQL，按 (tag_id, synonym) 显式写入。

    extra: 人工补充别名，键为 tag_id。
    """
    extra = extra or {}
    pairs: List[Tuple[int, str]] = []
    per_tag: Dict[str, List[str]] = {}

    for r in rows:
        aliases = derive_aliases(r)
        aliases += extra.get(r["id"], [])
        seen = set()
        clean = []
        for s in aliases:
            s = s.strip().lower()
            if not s or s == r["name"].lower() or s in seen:
                continue
            seen.add(s)
            clean.append(s)
        per_tag.setdefault(r["name"], []).extend(clean)
        for s in clean:
            pairs.append((r["id"], s))

    out = [
        "-- V3.1 同义词种子",
        f"-- 共 {len(pairs)} 条",
        "-- 直接写 tag_id，不靠 standard_name 反查 —— 消除 V2.0 的「插 0 行 / 插多行」两种失败模式",
        "",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS = 0;",
        "",
        "DELETE FROM `tag_synonyms`;",
        "",
    ]
    for tid, syn in pairs:
        out.append(
            "INSERT IGNORE INTO `tag_synonyms` (`tag_id`, `synonym`) VALUES ({tid}, '{syn}');".format(
                tid=tid, syn=mysql_escape(syn),
            )
        )
    out.append("")
    out.append("SET FOREIGN_KEY_CHECKS = 1;")
    out.append(f"\nSELECT '{len(pairs)} synonyms seeded' AS status;")
    return "\n".join(out), len(pairs), per_tag


# ---------------------------------------------------------------- 统计


def report(rows: List[Dict]) -> None:
    names = collections.Counter(r["name"] for r in rows)
    dup_names = {k: v for k, v in names.items() if v > 1}
    families = collections.Counter(r["dom"] for r in rows)

    sig_counts = [len(derive_signals(r["desc"])) for r in rows]
    ge2 = sum(1 for n in sig_counts if n >= 2)
    ge3 = sum(1 for n in sig_counts if n >= 3)

    print("=== 词表统计 ===")
    print(f"  条目数             : {len(rows)}")
    print(f"  唯一名             : {len(names)}")
    print(f"  岗位族             : {len(families)}")
    print(f"  同名跨域组         : {len(dup_names)}（涉及 {sum(dup_names.values())} 条）")
    print(f"  归一后仍含反斜杠   : {sum(1 for r in rows if '\\\\' in r['name'])}")
    print(f"  可派生 ≥2 信号     : {ge2} / {len(rows)} ({ge2 / len(rows) * 100:.1f}%)")
    print(f"  可派生 ≥3 信号     : {ge3} / {len(rows)} ({ge3 / len(rows) * 100:.1f}%)")
    print()
    print("  岗位族规模（前 12）:")
    for fam, cnt in families.most_common(12):
        print(f"    {fam:<14} {cnt}")


# ---------------------------------------------------------------- CLI


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 V3.1 受控能力词表与同义词")
    parser.add_argument("--source", required=True, help="V2.0 seed_standard_tags.sql 路径")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    args = parser.parse_args()

    rows = clean_rows(parse_seed_sql(args.source))
    report(rows)

    os.makedirs(args.out_dir, exist_ok=True)

    vocab_path = os.path.join(args.out_dir, "seed_vocabulary.sql")
    with open(vocab_path, "w", encoding="utf-8") as f:
        f.write(build_vocabulary_sql(rows))
    print(f"\n已写出: {vocab_path}")

    syn_sql, n_pairs, per_tag = build_synonyms_sql(rows)
    syn_path = os.path.join(args.out_dir, "seed_synonyms_v31.sql")
    with open(syn_path, "w", encoding="utf-8") as f:
        f.write(syn_sql)
    print(f"已写出: {syn_path}（{n_pairs} 条）")

    # 覆盖率（按行计，因为条目是族 × 名字的组合）
    rows_with_alias = {r["id"] for r in rows if derive_aliases(r)}
    print(f"  有别名的条目       : {len(rows_with_alias)} / {len(rows)}")

    fam_rows = collections.defaultdict(list)
    for r in rows:
        fam_rows[r["dom"]].append(r)
    below = []
    for fam, sub in fam_rows.items():
        rate = sum(1 for r in sub if r["id"] in rows_with_alias) / len(sub)
        if rate < 0.60:
            below.append((rate, fam))
    print(f"  岗位族覆盖率 <60%  : {len(below)} / {len(fam_rows)}")
    for rate, fam in sorted(below)[:8]:
        print(f"      {fam}: {rate * 100:.0f}%")


if __name__ == "__main__":
    main()
