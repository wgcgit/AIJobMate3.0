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

#: ⚠️ **stdout 编码不在 import 期改** ✓✓ ——
#: 判定层会 import 本模块（读「要求侧信号」保留段）⇒ import 期的副作用
#: 会把整个进程的 stdout 编码改掉 ⇒ 只在 `main()` 里改 ✓✓。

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

# 信号派生用的动词表
_VERB_PREFIX = re.compile(
    r"^(使用|基于|通过|采用|利用|运用|借助|依据|围绕|针对|面向|结合|依托|"
    r"进行|实现|构建|搭建|开发|设计|完成|熟悉|掌握|了解|具备|负责|参与|主导|"
    r"使用于|应用于)"
)
# 片段中间出现的动词 —— 在这里切一刀。
# 只保留「拆开之后两边都是完整名词」的动词。
# 不能收 集成/优化/分析/管理/开发/设计：它们常是术语的一部分
# （`持续集成持续部署流水线`、`SQL优化`），切开会得到残缺的信号。
_VERB_SPLIT = re.compile(
    r"(?:进行|实现|构建|搭建|整合|驱动|支撑|支持|基于|使用)"
)
# 结尾的通用动词 —— 作为后缀剥掉（`JMS消息队列开发` → `JMS消息队列`）
_TRAILING_VERB = re.compile(r"(开发|设计|运用|应用|实现)$")
# 首尾连接词
_TRIM_CHARS = "。；;，,、/（）()【】[]「」\"' 　\t"
# 连接词切分
_CONNECTIVE_SPLIT = re.compile(r"(?:或|和|与|及|等|以及)")
# 拉丁短语（允许内部空格/点/斜杠/连字符）
_LATIN_PHRASE = re.compile(
    r"[A-Za-z][A-Za-z0-9+#]*(?:[ .\-_/][A-Za-z0-9+#.]+)*"
)


def _strip_leading_verbs(text: str) -> str:
    """剥掉片段开头的动词（可能连着好几个：`使用基于…`）"""
    prev = None
    cur = text
    while prev != cur:
        prev = cur
        cur = _VERB_PREFIX.sub("", cur, count=1).strip()
    return cur


def _strip_edge_connectives(text: str) -> str:
    """剥掉片段首尾的连接词（`或Kong` / `JMS消息队列开发。`）"""
    t = text.strip(_TRIM_CHARS)
    # 开头：`或Kong`、`和Redis`
    t = re.sub(r"^(或|和|与|及|等|以及|并且)\s*", "", t)
    # 结尾：孤立的一个连接词
    t = re.sub(r"\s*(或|和|与|及|等)$", "", t)
    return t.strip(_TRIM_CHARS)


def _latin_phrases(text: str) -> List[str]:
    """抽取片段里的拉丁短语（保留 `Spring Cloud Gateway` 这样的整体）

    词数超过 3 的短语按空格拆开 —— 那是并列的概念清单
    （`why what when where who how how much`），不是一个术语。
    """
    out = []
    for m in _LATIN_PHRASE.finditer(text):
        t = m.group(0).strip(" .-_/").lower()
        if len(t) < 2 or t in GENERIC_TOKENS:
            continue
        words = t.split()
        if len(words) > 3:
            out.extend(w for w in words if len(w) >= 2 and w not in GENERIC_TOKENS)
        else:
            out.append(t)
    return out


def _merge_short_ascii(frags: List[str]) -> List[str]:
    """把被斜杠切碎的短 ASCII 片段接回去。

    `A/B测试` 按斜杠切成 `A` + `B测试` —— 单字符 `A` 会被丢掉，
    结果信号变成 `B测试`，语义就错了。
    """
    out: List[str] = []
    i = 0
    while i < len(frags):
        f = frags[i]
        is_ascii = f.isascii()
        if is_ascii and len(f) < 3 and len(f) >= 1 and i + 1 < len(frags):
            out.append(f + "/" + frags[i + 1])
            i += 2
            continue
        out.append(f)
        i += 1
    return out


# 派生别名时要剔除的通用词
GENERIC_TOKENS = {
    "api", "web", "io", "ui", "ux", "qa", "it", "ai", "ml", "dl", "nlp", "llm",
    "saas", "paas", "iaas", "erp", "crm", "hr", "bi", "etl", "olap", "cdn", "mvc",
    "http", "https", "tcp", "ip", "nosql", "tdd", "sso", "rpc", "orm", "sdk", "ide",
    "json", "xml", "yaml", "csv", "pdf", "excel", "ppt", "word", "3d", "2d",
    "vr", "ar", "iot", "5g", "ci", "cd", "os", "pc",
}

# 不能当信号的通用词。
#
# 原因：判定层靠「命中信号数」区分「沾边」与「实打实」，
# 而 `开发` / `服务` 这种词几乎出现在每一条简历里 ——
# 留着它们等于给每条要求都白送一个命中信号，s 档位整体上浮。
# 同理，检索层会因为 `AWS云服务开发` 的尾词 `开发` 而把任何含「开发」的
# 查询都命中到它身上。
SIGNAL_STOPWORDS = {
    "开发", "设计", "服务", "使用", "应用", "管理", "支持", "系统", "平台",
    "工具", "技术", "能力", "经验", "项目", "团队", "公司", "工作", "业务",
    "需求", "功能", "性能", "建设", "实现", "进行", "构建", "搭建", "整合",
    "驱动", "支撑", "优化", "分析", "管理", "运营", "维护", "完成", "落地",
    "集成", "部署", "运行", "上线", "产品", "方案", "架构", "组件", "模块",
    "功能点", "相关内容", "相关内容", "等", "以及", "相关", "以上", "优先",
    "熟练", "熟练掌握", "深入", "全面", "独立", "良好", "优秀", "丰富",
    "实际", "经验", "深刻", "理解", "并有", "具有", "具备", "熟悉",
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


def derive_signals(desc: str, limit: int = 8, min_len: int = 2) -> List[str]:
    """由 tag_desc 派生证据信号。

    tag_desc 是「使用X进行Y、Z、W」句式。信号必须是**简历里会出现的原子短语**，
    而不是整句 —— 因为判定层靠「命中信号数」区分「沾边」与「实打实」，
    整句信号会让命中数恒为 1，三态判定退化成二态。

    派生策略：
    1. 按顿号/逗号/分号/斜杠切成片段
    2. 剥掉片段开头的动词（使用/基于/通过/采用/…）
    3. 按嵌在片段中间的动词再切一次
       （`ActiveMQ进行JMS消息队列开发` → `ActiveMQ` + `JMS消息队列开发`）
    4. 剥掉连接词首尾（或/和/与/等）
    5. 仍过长时取拉丁技术词
    """
    parts: List[str] = []
    seen = set()

    def push(p: str):
        p = p.strip().strip(_TRIM_CHARS)
        if len(p) < min_len or p in seen:
            return
        # 通用词不能当信号
        if p.lower() in SIGNAL_STOPWORDS or p in SIGNAL_STOPWORDS:
            return
        seen.add(p)
        parts.append(p)

    frags = _merge_short_ascii(SIGNAL_SPLIT.split(desc or ""))

    for raw in frags:
        frag = _strip_leading_verbs(raw.strip())
        for piece in _VERB_SPLIT.split(frag):
            sub = _strip_edge_connectives(piece)
            if not sub:
                continue
            # 连接词切分只在「长片段」上做：
            # `主题与队列模式`、`C#和.NET平台` 里的「与/和」是术语内部的一部分，
            # 切开会得到 `主题` / `队列模式` 这种残缺信号。
            if len(sub) > 12:
                for piece2 in _CONNECTIVE_SPLIT.split(sub):
                    piece2 = _strip_edge_connectives(piece2)
                    if piece2:
                        _emit_signal(piece2, push)
            else:
                _emit_signal(sub, push)

    return parts[:limit]


def _emit_signal(sub: str, push) -> None:
    """单个片段 → 信号（剥后缀、过长时转拉丁短语）"""
    # 剥掉结尾的通用动词后缀
    stripped = _TRAILING_VERB.sub("", sub).strip(_TRIM_CHARS)
    if len(stripped) >= 2:
        sub = stripped
    if len(sub) > 20:
        latin = _latin_phrases(sub)
        if latin:
            for t in latin:
                push(t)
            return
        sub = sub[:20]
    push(sub)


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


# ---------------------------------------------------------------- 泛用信号

# ⚠️ **阈值** ✓ ✓
#
# 一个信号被几个标签共享 ⇒ 它就不再能区分能力 ✓ ✗
# ⇒ 简历里出现一次「数据」就把 21 个能力同时点亮 ✓ ✗
# ⇒ 判定层按「命中信号数 ≥2 判满足」⇒ **泛用信号直接顶穿那条线** ✓ ✗
# ⇒ 这是**词表内容**的问题，**计数口径救不了它** ✓ ✓
# （口径只管「同一能力只算一项」⇒ 管不了「一个词点亮不同能力」✓ ✗）。
#
# 确凿一例：**tag 104「正则表达式」**的细项里混进了 `性能优化` ✓ ✓
# ⇒ 它是 R03「优化核心链路性能」错挂到「正则表达式」的推手 ✓ ✓。
OVER_GENERAL_SIGNAL_MIN_TAGS = 6

# ⚠️ **同名跨域的标签不算「不同能力」** ✓ ✓
#
# 「抗压能力」在 6 个族里各有一条 ⇒ 那是**同一个能力**的 6 份拷贝 ✓ ✓
# ⇒ 它们共享的信号（如「不推诿」）是**这个能力的专属信号** ✓ ✓
# ⇒ 照样保留 ✓ ✓ —— 否则会把 6 个族的能力一起掏空 ✓ ✗。
#
# ⚠️ **阈值取 3 而不是 2** ✓ ✓ ——
# 只按「名字完全一样」判同能力会漏掉**同一个能力的两种写法** ✓ ✗
# （「责任心」与「责任心与ownership」、「抗压能力」与「设计抗压能力」
#   ⇒ 名字 2 个、能力 1 个 ✓ ✓）
# ⇒ 按 2 判会把它们的专属信号（不推诿 / 多项目并行 / 情绪稳定）一起剔掉 ✓ ✗
# ⇒ 实测：阈值 2 剔 54 个、阈值 3 剔 49 个 ✓ ✓
# ⇒ 差的那 5 个正是上面这批「同一能力两种写法」的专属信号 ✓ ✓。
OVER_GENERAL_SIGNAL_MIN_NAMES = 3


def derive_all_signals(
    rows: List[Dict],
    signals_by_id: Optional[Dict[int, List[str]]] = None,
) -> Tuple[Dict[int, List[str]], Dict[str, List[int]]]:
    """两遍派生 ✓ ✓ —— 第二遍把「泛用信号」剔掉 ✓ ✓

    返回 (每条目的信号, 被剔掉的信号 → 持有它的条目 id) ✓ ✓。

    ⚠️ **`signals_by_id` 是给测试用的入参** ✓ ✓ ——
    传了就用它当第一遍的结果 ⇒ 用例可以把信号**控死** ✓ ✓
    ⇒ 测的是**规则本身**，不测信号怎么派生的 ✓ ✓
    （派生是另一件事，另一处测 ✓ ✓）。

    ⚠️ **剔掉 ≠ 词表里没有这个词** ✓ ✓ ——
    泛用词仍留在**同义词**里（`derive_aliases` 从同一句 desc 派生）✓ ✓
    ⇒ 检索照样能按名字找到这个能力 ✓ ✓
    ⇒ 但它**不再计入命中信号数** ✓ ✓ ⇒ 不再顶穿「≥2 判满足」那条线 ✓ ✓。
    """
    if signals_by_id is None:
        signals_by_id = {r["id"]: derive_signals(r["desc"]) for r in rows}

    sharers: Dict[str, List[int]] = collections.defaultdict(list)
    for r in rows:
        for sig in signals_by_id[r["id"]]:
            sharers[sig].append(r["id"])

    name_by_id = {r["id"]: r["name"] for r in rows}

    over_general: Dict[str, List[int]] = {}
    for sig, ids in sharers.items():
        if len(ids) < OVER_GENERAL_SIGNAL_MIN_TAGS:
            continue
        names = {name_by_id[i] for i in ids}
        if len(names) < OVER_GENERAL_SIGNAL_MIN_NAMES:
            # 同一个能力的跨域拷贝 ⇒ 这个信号是**它的专属信号** ⇒ 保留 ✓ ✓
            continue
        over_general[sig] = ids

    kept: Dict[int, List[str]] = {
        rid: [s for s in sigs if s not in over_general]
        for rid, sigs in signals_by_id.items()
    }
    return kept, over_general


# ---------------------------------------------------------------- 信号覆盖层

DEFAULT_OVERRIDES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tag_signal_overrides.json")

#: 覆盖文件里的**保留段**：**要求侧信号**（立项卡 D §2.3）✓✓
#:
#: ⚠️ **保留段不是标签覆盖** —— 它的键是「要求侧语义名」，
#: 值是 `{要求侧信号: [...], 证据侧信号: [...]}` ⇒ **不是字符串数组** ⇒
#: 标签覆盖的读取器必须**跳过它**（否则 `(s or '').strip()` 会在 dict 上裸崩）✓✓。
#: ⇒ 判定层用它做「要求侧语义绑定」：**要求要的语义不在证据里 ⇒ 抽掉那条证据** ✓✓。
#: ⇒ ⚠️ **它不进词表、不改 schema** ⇒ 词表层逐位不变（基线可复现）✓✓。
REQUIREMENT_SIGNALS_KEY = "@requirement_signals"


def _clean_strings(values) -> List[str]:
    """去空白/去空串/去重（覆盖层与要求侧信号段共用一份清洗）✓✓。"""
    out: List[str] = []
    if not isinstance(values, (list, tuple)):
        return out
    for v in values:
        s = (v or "").strip() if isinstance(v, str) else ""
        if s and s not in out:
            out.append(s)
    return out


def load_signal_overrides(path: str) -> Dict[str, List[str]]:
    """读覆盖文件；文件不存在 ⇒ 空覆盖（不报错，方便第一次跑）。

    ⚠️ **保留段（`@requirement_signals`）在这里被跳过** ✓✓ ——
    它不是标签覆盖（值不是字符串数组），由 `load_requirement_signal_overrides`
    单独读 ⇒ 标签覆盖层与词表生成**逐位不变** ✓✓。
    """
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    out: Dict[str, List[str]] = {}
    for name, sigs in raw.items():
        if name.startswith("@"):
            # 保留段（要求侧信号等）⇒ 不是标签覆盖，跳过 ✓✓
            continue
        cleaned = _clean_strings(sigs)
        if cleaned:
            out[name] = cleaned
    return out


def load_requirement_signal_overrides(
    path: str = DEFAULT_OVERRIDES_PATH,
) -> Dict[str, Dict[str, List[str]]]:
    """读覆盖文件里的**要求侧信号**保留段（立项卡 D §2.3）✓✓。

    结构 ✓✓：

        {"@requirement_signals": {
            "设计栅格": {"口径": "证据级",
                        "触发信号": ["设计栅格"],
                        "要求侧信号": ["栅格系统", "栅格规范"],
                        "证据侧信号": ["栅格", "布局规范"]},
            ...}}

    ⇒ 判定层按「要求文本命中哪条**触发信号**」挑绑定，
    把**要求侧信号**加进信号全集（让真证据能被检索到），
    再看证据里有没有对应的**证据侧信号** ⇒ 没有就**抽掉那条证据** ✓✓。

    **「口径」两档**（卡 §1 对四个子项的措辞不同 ⇒ 机制不一刀切）✓✓：
    - `行级`：**这一行整体**成立与否（一条命中证据都不带该语义 ⇒ 整行抽掉）
      ⇒ 用于 **A1**（「要求…方成立」）；
    - `证据级`：**逐条**证据算不算数 ⇒ 用于 **T / Q / A2r**（「证据须含…」）。

    ⚠️ 文件不存在 / 段落缺失 ⇒ 空（判定层不绑定任何要求）✓✓；
    ⚠️ 段落存在但结构不对 ⇒ **抛错**（不静默当空）✓✓ ——
    静默当空的后果是「以为治了、其实没治」，与旗名未知同款纪律 ✓✓。
    """
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    section = raw.get(REQUIREMENT_SIGNALS_KEY)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise ValueError(
            f"覆盖文件的保留段 {REQUIREMENT_SIGNALS_KEY!r} 必须是对象，实际是 "
            f"{type(section).__name__}"
        )
    out: Dict[str, Dict[str, List[str]]] = {}
    for name, spec in section.items():
        if name.startswith("@"):
            continue          # 说明行
        if not isinstance(spec, dict):
            raise ValueError(
                f"要求侧信号 {name!r} 必须是对象，实际是 {type(spec).__name__}")
        triggers = _clean_strings(spec.get("触发信号"))
        excludes = _clean_strings(spec.get("排除信号"))
        req_sigs = _clean_strings(spec.get("要求侧信号"))
        ev_sigs = _clean_strings(spec.get("证据侧信号"))
        caliber = (spec.get("口径") or "证据级").strip()
        if caliber not in ("行级", "证据级"):
            raise ValueError(
                f"要求侧信号 {name!r} 的「口径」只能是 行级/证据级，实际是 {caliber!r}")
        if not triggers:
            raise ValueError(f"要求侧信号 {name!r} 缺「触发信号」")
        if not ev_sigs:
            raise ValueError(f"要求侧信号 {name!r} 缺「证据侧信号」")
        out[name] = {
            "口径": caliber,
            "触发信号": triggers,
            "排除信号": excludes,
            "要求侧信号": req_sigs,
            "证据侧信号": ev_sigs,
        }
    return out


def apply_signal_overrides(
    signals_by_id: Dict[int, List[str]],
    rows: List[Dict],
    overrides: Dict[str, List[str]],
) -> Tuple[Dict[int, List[str]], List[str]]:
    """按**标签标准名**整体替换派生信号；名字对不上的进 unknown 列表（不崩）。

    `signals_by_id` 的键类型跟随 `rows` 里的 id（生产管线是 int；
    测试夹具用 str 键也能跑，键类型不做校验）。

    语义边界（2026-12-13 终审注记，改行为先改这里）：
    - 覆盖值必须是**字符串数组**：非字符串元素会在 ``(s or '').strip()``
      上裸 AttributeError（无上下文）；
    - 只含空白/空串的覆盖集被整体忽略 ⇒ **覆盖层不能用来「清空」
      一个标签的派生信号**（需要清空时改派生逻辑或直接动 SQL）。

    同名标签全部套用同一覆盖集：覆盖语义跟着标准名走，不能因 dict 收敛
    只改到最后一条（2026-12-12 波1 Task5 修：重名只中最后一个的旧病，
    两个「Kafka消息队列」里覆盖落到了后一条、草案目标的前一条没改到）。
    """
    name_to_ids: Dict[str, List[str]] = {}
    for r in rows:
        name_to_ids.setdefault(r["name"], []).append(r["id"])
    unknown: List[str] = []
    for name, sigs in overrides.items():
        tids = name_to_ids.get(name)
        if not tids:
            unknown.append(name)
            continue
        cleaned: List[str] = []
        for s in sigs:
            s = (s or "").strip()
            if s and s not in cleaned:
                cleaned.append(s)
        if cleaned:
            for tid in tids:
                signals_by_id[tid] = cleaned
    return signals_by_id, unknown


# ---------------------------------------------------------------- 输出


def build_vocabulary_sql(
    rows: List[Dict],
    signals_by_id: Optional[Dict[int, List[str]]] = None,
) -> str:
    """生成标准词表 SQL（含新增字段），id 显式写出"""
    families = collections.Counter(r["dom"] for r in rows)

    if signals_by_id is None:
        signals_by_id, _ = derive_all_signals(rows)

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
            signals = json.dumps(signals_by_id.get(r["id"], []), ensure_ascii=False)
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


# 波 2.5 扩批摘除的毒同义词（(tag_id, synonym) 对；详见 build_synonyms_sql 内注释）
# 蹭证治理批 2026-12-14：#840（数据运营）曾试摘名核派生同义词「数据」（数据运营→数据），
# 实测（探针 post2）会把数据分析_03/05、产品经理_04/05 五行真证打成「简历未证明」，
# 且 ρ 0.7625→0.7391（跌破治理前 0.7413）⇒ 按判据不放行，改走「覆盖层摘运营数据分析」
# 口径（同义词一字未动）。结论见 exp/packs/蹭证治理认不认清单_20261214.md §3.1 A4。
_SYNONYM_BLOCKLIST: set = {
    (758, "运营"),
    (832, "产品"),
    (1095, "推动落地"),
}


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

    # 波 2.5 扩批摘除的毒同义词（2026-12-13 主理人授权摘行；黑名单化进生成器
    # 是因为 tests/test_vocab_contamination.py 钉死「重生成 == 提交版」——
    # 只手工摘种子 SQL 行的话，下次 rebuild 三行复活、一致性测试必红）：
    # - (758, 运营) 运营设计：数据/营销简历「与产品、运营对策略方向」蹭用户运营门槛 R15；
    # - (832, 产品) 产品运营：运营简历「配合产品优化签到与任务体系」蹭 B 端产品门槛 R12；
    # - (1095, 推动落地) HRBP业务伙伴：营销简历「活动落地页优化」经词项 `动落地` 蹭 HR 门槛 R12。
    # 三行全是派生别名在跨域简历上的蹭词，不伤各标签自身语义；
    # #125/#235 名下的 `产品` 行（波 1 实测保护毒词）**不在**此黑名单。
    pairs = [(tid, syn) for tid, syn in pairs if (tid, syn) not in _SYNONYM_BLOCKLIST]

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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="生成 V3.1 受控能力词表与同义词")
    parser.add_argument("--source", required=True, help="V2.0 seed_standard_tags.sql 路径")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    args = parser.parse_args()

    rows = clean_rows(parse_seed_sql(args.source))
    report(rows)

    signals_by_id, over_general = derive_all_signals(rows)
    print(f"\n=== 泛用信号清理 ===")
    print(f"  被剔掉的信号       : {len(over_general)} 个")
    print(f"  剔掉的信号持有数   : {sum(len(v) for v in over_general.values())} 处")
    for sig, ids in sorted(over_general.items(), key=lambda kv: -len(kv[1]))[:15]:
        print(f"    {sig:<14} ×{len(ids)}")

    overrides = load_signal_overrides(DEFAULT_OVERRIDES_PATH)
    signals_by_id, unknown_overrides = apply_signal_overrides(
        signals_by_id, rows, overrides)
    if overrides:
        print(f"\n=== 信号覆盖层 ===")
        # 按**覆盖键数**计（键 = 标签标准名）；同名标签共用一覆盖集，
        # 实际改动的标签行数可能更多（如 Kafka消息队列 有 37/473 两条）。
        print(f"  覆盖标签数: {len(overrides) - len(unknown_overrides)}")
        for name in unknown_overrides:
            print(f"  ⚠️ 覆盖文件里的标签名在词表里找不到（没生效）: {name}")

    # ---- 要求侧信号保留段（立项卡 D §2.3）⇒ **不进词表** ⇒ 词表逐位不变 ✓✓
    req_signals = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
    print(f"\n=== 要求侧信号（判定层语义绑定 · 保留段）===")
    print(f"  条数: {len(req_signals)}（不进词表 / 不改 schema ⇒ 词表逐位不变）")
    for name, spec in req_signals.items():
        print(f"    {name}[{spec['口径']}]: 触发 {spec['触发信号']} ⇒ 要求侧 "
              f"{spec['要求侧信号']} ⇒ 证据侧 {spec['证据侧信号']}")

    os.makedirs(args.out_dir, exist_ok=True)

    vocab_path = os.path.join(args.out_dir, "seed_vocabulary.sql")
    with open(vocab_path, "w", encoding="utf-8") as f:
        f.write(build_vocabulary_sql(rows, signals_by_id))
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
