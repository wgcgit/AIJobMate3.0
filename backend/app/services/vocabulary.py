"""检索层 —— 把「自由文本」映射到受控词表的候选标签

这是 C2 核对识别出的**真正阻塞点**：
V2.0 的词表从来没有进过提示词（`llm.py` 只写「匹配标准能力标签库」却不给库），
模型自由发挥产出标签名，再靠字符串匹配回词表 —— 命中不了就是命中不了。

V3.1 的做法是**两段检索**：
1. **粗筛**：按岗位族（family_id）限定候选范围，族不匹配的直接排除
2. **细排**：族内用「精确名 → 同义词 → 信号命中 → 向量余弦」四级打分

每一级都留下 trace，报告里能看到「这条要求为什么落到这个标签上」。

关键约束：
- 检索失败**不得**静默降级为「全零向量」—— V2.0 那样会让整个检索塌成空结果
- 每个候选必须能说出命中理由
"""

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.core.config import settings

# 同义词查表用的归一化：小写 + 去空格
_NORMALIZE = re.compile(r"[\s　]+")


def normalize_text(text: str) -> str:
    """检索用的文本归一：小写、去空白、全角括号转半角、去字面反斜杠。

    去反斜杠是防御性的：建表阶段已经把标准名里的反斜杠洗掉了，
    但模型输出、用户粘贴的 JD 文本都可能带 `Node\\.js` 这种写法。
    """
    if not text:
        return ""
    t = text.lower()
    t = t.replace("（", "(").replace("）", ")")
    t = t.replace("\\", "")
    t = _NORMALIZE.sub("", t)
    return t.strip()


def normalize_for_match(text: str) -> str:
    """匹配用的文本归一：小写、空白折叠成单个空格、括号转半角、去反斜杠。

    与 `normalize_text` 的区别是**保留空格**。
    空格不是可有可无的：拉丁文本的词边界就靠它。
    去掉空格后 `Spring Cloud` 变成 `springcloud`，
    于是「Spring」不再是「Spring Cloud」的词边界内命中，
    信号匹配会莫名其妙地少一条 —— 判定层直接掉档。
    """
    if not text:
        return ""
    t = text.lower()
    t = t.replace("（", "(").replace("）", ")")
    t = t.replace("\\", "")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _compact(text: str) -> str:
    """去掉所有空白 —— 中文信号比对用这个"""
    return _NORMALIZE.sub("", text or "")


_ASCII_ONLY = re.compile(r"^[\x00-\x7f]+$")

# 检索用：查询串里的拉丁通用词
_GENERIC_LATIN = {
    "api", "web", "io", "ui", "ux", "qa", "it", "ai", "ml", "dl", "nlp", "llm",
    "saas", "paas", "iaas", "erp", "crm", "hr", "bi", "etl", "olap", "cdn", "mvc",
    "http", "https", "tcp", "ip", "nosql", "tdd", "sso", "rpc", "orm", "sdk", "ide",
    "json", "xml", "yaml", "csv", "pdf", "excel", "ppt", "word", "vr", "ar",
    "iot", "os", "pc", "app", "the", "and", "for",
}

# 检索用：查询串里的中文通用词 —— 岗位族筛选已经管住了族，
# 这些词在族内没有区分度，留着只会制造噪声命中。
_GENERIC_CJK = {
    "开发", "设计", "后端", "前端", "全栈", "系统", "服务", "数据", "架构",
    "平台", "工具", "技术", "能力", "经验", "相关", "使用", "基于", "进行",
    "主导", "负责", "参与", "熟悉", "精通", "具备", "能够", "工作", "项目",
    "团队", "业务", "需求", "功能", "性能", "优化", "分析", "管理", "建设",
    "方案", "产品", "运营", "维护", "落地", "集成", "部署", "运行", "组件",
    "模块", "内容", "以上", "优先", "深入", "全面", "独立", "良好",
    "优秀", "丰富", "实际", "深刻", "理解", "具有", "有", "并", "以及",
    "代码", "编写", "完成", "支持", "实现", "构建", "搭建", "整合", "驱动",
    "支撑", "大型", "小型", "多个", "若干", "各种", "其他", "级",
}


def query_terms(query: str) -> List[str]:
    """把查询串切成有区分度的词项。

    「Java后端开发」要能命中「Java程序开发」——
    信号「Java语言」并不整段出现在查询里，只靠整串包含匹配不上。
    所以查询要先切词，再拿词去和信号比对。

    切法：
    - 拉丁词整体保留（`spring cloud` → `spring cloud`）
    - 中文串整体 + 2–4 字子词
    - 通用词剔除（族筛选已经管住的那批）
    """
    nq = normalize_for_match(query)
    if not nq:
        return []

    terms: List[str] = []
    seen = set()

    def add(t: str):
        t = t.strip()
        if len(t) < 2 or t in seen:
            return
        if _ASCII_ONLY.match(t):
            if t in _GENERIC_LATIN:
                return
        else:
            if t in _GENERIC_CJK:
                return
        seen.add(t)
        terms.append(t)

    # 拉丁词（含多词短语）
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9+#]*(?:[ .\-_/][A-Za-z0-9+#.]+)*", nq):
        add(m.group(0).strip().lower())

    # 中文串：整体 + 3–4 字子词。
    # 只取 3 字以上：2 字子词（`端开`、`发开`）是切碎片，噪声大于信号。
    for m in re.finditer(r"[一-鿿]{2,}", nq):
        run = m.group(0)
        add(run)
        for size in (4, 3):
            for i in range(len(run) - size + 1):
                add(run[i:i + size])

    return terms


def covered_ratio(nq: str, evidence: str, terms: Sequence[str]) -> float:
    """evidence 覆盖了查询串的多少比例（按字符位置去重）。

    「Redis缓存」→ 核心词 `redis缓存` 覆盖 7/7 = 1.0；
    同义词 `redis` 只覆盖 5/7 = 0.71。
    覆盖率是跨候选可比���量，所以它能决定排序。

    按位置去重很重要：查询切出来的词项会重叠
    （`redis缓存` 的 `redis` 与 `缓存`），不去重会算出超过 1 的覆盖率。
    """
    if not nq or not evidence:
        return 0.0
    covered = set()
    for t in terms:
        if not t:
            continue
        if not (contains_signal(evidence, t) or contains_signal(t, evidence)):
            continue
        for m in re.finditer(re.escape(t), nq):
            for i in range(m.start(), m.end()):
                covered.add(i)
    return len(covered) / len(nq)


# 名称尾缀 —— 剥掉得到核心词（`Java程序开发` → `java程序`）
# 「使用」是波2 Task6b 实测补进来的（R16 归因）：名称尾缀的纯泛词
# 不该进核心词当匹配实体 —— 「BI工具使用」凭「工具使用」的泛词重叠
# 就能 name 路径 0.850 压住族内真候选。全表名称含「使用」的只有
# 工具类库使用/大数据平台使用/BI工具使用×2/运营工具使用 5 条（同形尾缀）。
_NAME_SUFFIX = re.compile(
    r"(开发|框架|技术|工具|能力|经验|方案|设计|管理|测试|优化|部署|应用|分析|"
    r"运营|策划|监控|治理|集成|建模|训练|推理|服务|体系|规范|引擎|组件|库|语言|"
    r"平台|系统|架构|算法|网络|安全|数据|产品|策略|流程|建设|支持|营销|使用)$"
)


def name_core(name: str) -> str:
    """剥掉名称尾缀，得到核心词。

    核心词是**名称级**的匹配依据：
    查询「Java后端开发」要优先挂到「Java程序开发」而不是「SpringBoot框架开发」，
    靠的就是核心词 `java程序` 命中了查询里的 `java`，
    而 `springboot` 一个都没命中。
    """
    n = normalize_for_match(name)
    m = _NAME_SUFFIX.search(n)
    if m and m.start() > 0:
        return n[: m.start()]
    return n


def contains_signal(haystack: str, needle: str) -> bool:
    """信号命中判定。

    纯 ASCII 的信号必须按**词边界**匹配，纯中文的信号按子串匹配。

    原因：子串匹配下 `ai` 会命中 `email`、`main`、`detail`；
    `go` 会命中 `google`、`django`。这类误命中会让判定层的
    「命中信号数」虚高，s 档位整体上浮 —— 而用户看不出任何异常。

    比对前两边都走 `normalize_for_match`（保留空格），
    否则 `Spring` 匹配不上 `Spring Cloud`。
    """
    if not haystack or not needle:
        return False
    if len(needle) < 2:
        # 单字符信号不参与命中判定
        return False
    if _ASCII_ONLY.match(needle):
        h = normalize_for_match(haystack)
        n = normalize_for_match(needle)
        # 词边界：前后不能紧邻字母数字
        pattern = r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])"
        return re.search(pattern, h) is not None
    # 中文信号：去空白后按子串匹配
    return _compact(needle) in _compact(haystack)


def signal_matches(query: str, signal: str, terms: Optional[Sequence[str]] = None) -> bool:
    """查询串是否命中某个信号。

    三条路径，任一成立即算命中：
    1. 整串包含：查询包含信号，或信号包含查询
    2. 词项包含：查询的某个词项包含信号
    3. 信号包含词项：信号包含查询的某个词项
       （`Java后端开发` 的词项 `java` 落在信号 `Java语言` 里）
    """
    if not query or not signal:
        return False
    if contains_signal(query, signal) or contains_signal(signal, query):
        return True
    if terms is None:
        terms = query_terms(query)
    for t in terms:
        if contains_signal(t, signal) or contains_signal(signal, t):
            return True
    return False


def retrieval_query(capability: Optional[str], text: str) -> str:
    """对齐与相似召回共用的检索查询串 —— 「capability 或 text」加一条兜底。

    基本规则仍是 `capability or text`：能力名是结构化层提炼出的检索实体，
    比整句要求原文更聚焦。

    ⚠️ 但结构化改写有一个实测的丢失模式（波 2.5 Task 6b 的 R16 归因，
    正确性内容批 Task B 修）：**capability 把要求原文里的具名 token
    （Figma、Redis、React 这类拉丁词产品/工具名）改写没了** ——
    「熟练使用 Figma 或 Sketch 进行界面设计」被提炼成「设计工具使用」，
    拿后者去检索，词面上够不着任何以具名做信号的标签
    （设计协作工具/Figma设计工具），于是挂错锚、判「未证明」。

    ⇒ capability 存在、但 text 里的拉丁词项没有全部保留时，
    **整串回退到要求原文** —— 原文是信号命中与覆盖率打分的可靠下界。

    三个口径决策：

    - 只看**拉丁词项**：具名 token 都是拉丁词（产品/工具名），
      结构化改写丢的就是它们；中文差异（「设计工具」vs「界面设计」）
      是提炼的正常粒度差，交给族内打分，不触发回退。
      且拉丁词项沿用 `query_terms` 的通用词过滤（web/ui/ai 这类
      泛词不算「具名」）⇒ capability 只丢了泛词时不回退。
    - **整串回退**而不是拼接：回退后的查询形状与「无 capability」
      分支完全一致，不给覆盖率打分引入第三种查询形状。
    - 只换查询串，检索的其余环节（族粗筛、打分、轨迹）一概不动。
    """
    cap = capability or ""
    txt = text or ""
    if not cap.strip():
        return txt
    if not txt.strip():
        return cap
    cap_terms = {t for t in query_terms(cap) if t.isascii()}
    txt_terms = {t for t in query_terms(txt) if t.isascii()}
    if txt_terms and not txt_terms.issubset(cap_terms):
        return txt
    return cap


# ---------------------------------------------------------------- 对齐打分变体（立项卡 α）

# **名称侧两条检索路径**（name + synonym）打分口径的变体预设 ——
# 只改 `0.55 + 0.45 × ratio` / `0.50 + 0.45 × ratio` 里的 ratio；
# signal / exact / vector 路径与判定层一字不动。
#
# 出处：立项卡 α（`docs/V3.2-拍板执行-20261213.md` §二）。根因：
# `covered_ratio` 的词项命中是**双向包含**（`contains_signal(evidence, t)
# or contains_signal(t, evidence)`），而覆盖记账按**词项在查询里的全部位置**算
# —— 词项（整段中文串/拉丁短语）只要**包含**证据串，词项的每个字都记覆盖。
# ⇒ 长要求对短核心词/同义词天然 1.000（「熟悉跨端开发技术」整段吞掉核心词
#   「跨端」⇒ 8/8 = 1.0；「…react native…」里 5 字同义词 `react` 吞并 12/24），
#   分辨率在并列处塌零（595 条精确并列 / 290 条并列在 1.000）。
#
# ⚠️ **name 与 synonym 两条一起盖**：怪癖是同一个 `covered_ratio` 的，
# 只治 name 路径 ⇒ 怪癖整体迁移到 synonym 路径
# （离线实测：R20 的 #134「React框架开发」凭同义词 react 的吞并覆盖率 0.5
#   拿 0.725，压过 #1347 跨端开发的信号 0.70 —— R20 接管被 synonym 侧挡死）。
#
# 三族修法（立项卡候选 ①②）+ 一族联合：
# - `f1`   词项 F1：查询命中词项比 p × 核心词命中词项比 r 的调和均值
#          ——「整段吞并」只算**一个**词项命中，p 掉下去 ⇒ 1.000 塌回真实重叠。
# - `lenpen` 长度不对称惩罚：ratio × min(1, len(core)/len(nq))^k
#          —— 查询长、核心词短 ⇒ 降分（立项卡 ① 的惩罚项）。
# - `tovl` 词项重叠比：命中词项数 / 查询词项数（p 本身，立项卡 ① 的前半）。
# - `f1_len` F1 × 长度惩罚（两修法叠加）。
ALIGN_SCORE_PRESETS: Dict[str, Dict[str, float]] = {
    # —— 族 F：词项 F1（重叠词项/两串词项数的调和均值）——
    "f1":        {"family": "f1", "pow": 1.0},
    "f1_15":     {"family": "f1", "pow": 1.5},
    "f1_sq":     {"family": "f1", "pow": 2.0},
    # —— 族 L：长度不对称惩罚 ——
    "lenpen_k05": {"family": "lenpen", "k": 0.5},
    "lenpen_k1":  {"family": "lenpen", "k": 1.0},
    "lenpen_k2":  {"family": "lenpen", "k": 2.0},
    # —— 族 T：覆盖率换词项重叠比（overlap/query_terms）——
    "tovl":      {"family": "tovl", "pow": 1.0},
    "tovl_sq":   {"family": "tovl", "pow": 2.0},
    # —— 联合：F1 × 长度惩罚 ——
    "f1_len_k1": {"family": "f1_len", "k": 1.0},
    "f1_len_k2": {"family": "f1_len", "k": 2.0},
}


def resolve_align_variant(name: Optional[str]) -> Optional[Dict[str, float]]:
    """旗名 → 变体规格。None/空 = 现制；未知旗名**直接抛错**（不静默回退）。"""
    if not name:
        return None
    spec = ALIGN_SCORE_PRESETS.get(name)
    if spec is None:
        raise ValueError(
            f"未知的 ALIGN_SCORE_VARIANT 旗名：{name!r}"
            f"（合法取值：{sorted(ALIGN_SCORE_PRESETS)}）"
        )
    return dict(spec)


# ---------------------------------------------------------------- 对齐族先验变体（立项卡 β）

# **族先验 / 族内优先检索**的变体预设 ——
# 只改「**候选池怎么取**」与「**同族候选怎么排**」；
# name / synonym / signal / vector 四条打分路径与判定层一字不动。
#
# 出处：立项卡 β（`docs/V3.2-拍板执行-20261213.md` §二；2026-12-14 离线穷举，
#   `exp/align_beta_experiment.py` + `exp/packs/β族先验_变体穷举_20261214.md`）。
# 假设：要求的「族」先验（族内候选优先 / 异族降权）能不能消掉跨族毒标签、
# 并让 R20「跨端开发」回满。
#
# ⚠️ **结构就位、语义待补** —— 变体作用在**需求侧族**上，而现制下
#   `StructuredRequirement.family_id` **恒为 None**（结构化层从不填它；
#   `align_requirements` 挂靠后才把它**覆写**成 best.family_id
#   ⇒ 族是**产物**不是**输入**）⇒ ⇒ **旗开着也逐位空转**（无族可先验）。
#   真正落地前必须先补需求侧族信息 —— 见交付包 §3「最小补法方案」。
#
# ⚠️ **三档语义各不相同，别混** ——
# | 旗名 | 候选池 | 同族候选的地位 |
# |---|---|---|
# | `same_family_only` | **只留同族**（异族候选直接出局） | 唯一的候选 |
# | `same_family_first` | 全表 | 同族**排前面**（异族保留，只是靠后） |
# | `family_prior_15` / `family_prior_20` | 全表 | 同族**分数乘 1.5 / 2.0** |
#
# ⚠️ `same_family_only` 与现制的一个**实质差别**：现制「族内无命中 ⇒ 回退全表」
#   （`search()` 里的 fallback）—— 那条回退**正是跨族毒标签的入口**。
#   本变体**关掉那条回退**（族内没命中就是没命中，不许去全表捡）。
ALIGN_FAMILY_PRESETS: Dict[str, Dict[str, object]] = {
    # —— 族内限定：异族候选直接出局 ——
    "same_family_only": {"kind": "only"},
    # —— 族内优先：同族排前，异族保留但靠后 ——
    "same_family_first": {"kind": "first"},
    # —— 族先验（分数乘子）：同族加分，异族不加 ——
    "family_prior_15": {"kind": "prior", "boost": 1.5},
    "family_prior_20": {"kind": "prior", "boost": 2.0},
    # —— 同义写法（主理人口语简称 ⇒ 免得因为叫法不同就抛错）——
    "prior_1.5": {"kind": "prior", "boost": 1.5},
    "prior_2.0": {"kind": "prior", "boost": 2.0},
}


def resolve_family_variant(name: Optional[str]) -> Optional[Dict[str, object]]:
    """旗名 → 变体规格。None/空 = 现制；未知旗名**直接抛错**（不静默回退）。"""
    if not name:
        return None
    spec = ALIGN_FAMILY_PRESETS.get(name)
    if spec is None:
        raise ValueError(
            f"未知的 ALIGN_FAMILY_VARIANT 旗名：{name!r}"
            f"（合法取值：{sorted(ALIGN_FAMILY_PRESETS)}）"
        )
    return dict(spec)


def _term_overlap_counts(
    nq: str, evidence: str, terms: Sequence[str],
) -> Tuple[int, int, int, int]:
    """词项级双向命中计数（命中判定与 `covered_ratio` 同款 contains_signal）。

    返回 (查询命中词项数, 查询词项数, 核心词命中词项数, 核心词词项数)。
    """
    matched_q = sum(
        1 for t in terms
        if t and (contains_signal(evidence, t) or contains_signal(t, evidence))
    )
    c_terms = query_terms(evidence)
    matched_c = sum(
        1 for t in c_terms
        if t and (contains_signal(nq, t) or contains_signal(t, nq))
    )
    return matched_q, len(terms), matched_c, len(c_terms)


def apply_align_variant(
    spec: Dict[str, float],
    nq: str,
    evidence: str,
    terms: Sequence[str],
    base_ratio: float,
) -> float:
    """按变体规格重算名称侧（name/synonym）路径的覆盖率（输入输出都是 0..1）。

    退化输入（查询/证据串没有词项可数）⇒ 原样返回 base_ratio：
    变体只在「有词项可数」的场上改口径，不给退化场发明分数。
    """
    family = spec.get("family", "")
    if family == "lenpen":
        if not nq:
            return base_ratio
        return base_ratio * min(1.0, len(evidence) / len(nq)) ** spec.get("k", 1.0)

    mq, nq_n, mc, nc = _term_overlap_counts(nq, evidence, terms)
    if not nq_n or not nc:
        return base_ratio
    p, r = mq / nq_n, mc / nc
    if family == "tovl":
        ratio = p
    elif family == "f1":
        ratio = 2.0 * p * r / (p + r) if (p + r) > 0 else 0.0
    elif family == "f1_len":
        f1 = 2.0 * p * r / (p + r) if (p + r) > 0 else 0.0
        ratio = (f1 * min(1.0, len(evidence) / len(nq)) ** spec.get("k", 1.0)
                 if nq else f1)
    else:
        # 预设表与这里是同一份真相；走到else说明预设表被人改坏了 ⇒ 不静默
        raise ValueError(f"未知的对齐变体族：{family!r}")
    pw = spec.get("pow", 1.0)
    if pw != 1.0:
        ratio = ratio ** pw
    return ratio




@dataclass
class TagEntry:
    """词表条目（内存态，供检索使用）"""
    id: int
    name: str
    family_id: str
    level1: str = ""
    desc: str = ""
    canonical_id: int = 0
    required_signals: List[str] = field(default_factory=list)
    negative_signals: List[str] = field(default_factory=list)
    synonyms: List[str] = field(default_factory=list)
    vector: Optional[List[float]] = None

    # 归一化缓存
    norm_name: str = field(init=False)
    norm_synonyms: List[str] = field(init=False)
    norm_signals: List[str] = field(init=False)
    norm_core: str = field(init=False)

    def __post_init__(self):
        self.norm_name = normalize_for_match(self.name)
        self.norm_synonyms = [normalize_for_match(s) for s in self.synonyms if s]
        self.norm_signals = [normalize_for_match(s) for s in self.required_signals if s]
        self.norm_core = name_core(self.name)


@dataclass
class Candidate:
    """检索候选"""
    tag_id: int
    tag_name: str
    family_id: str
    score: float = 0.0
    match_type: str = "none"      # exact / synonym / signal / vector
    matched_on: str = ""
    detail: str = ""
    # 同义词检索轨迹：查了哪几个同义词、其中哪几个命中了。
    # PRD §三态判定：「查了哪些同义词、哪些等价路径、命中几条」。
    synonyms_checked: List[str] = field(default_factory=list)
    synonym_hits: List[str] = field(default_factory=list)


@dataclass
class SearchTrace:
    """检索轨迹，写进 Judgement.search_trace，供报告展示与排障"""
    query: str
    family_filter: Optional[str]
    candidates: List[Candidate] = field(default_factory=list)
    total_in_family: int = 0
    total_in_table: int = 0
    fallback_used: bool = False
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "family_filter": self.family_filter,
            "total_in_family": self.total_in_family,
            "total_in_table": self.total_in_table,
            "fallback_used": self.fallback_used,
            "notes": self.notes,
            "candidates": [
                {
                    "tag_id": c.tag_id,
                    "tag_name": c.tag_name,
                    "score": round(c.score, 4),
                    "match_type": c.match_type,
                    "matched_on": c.matched_on,
                    "detail": c.detail,
                    "synonyms_checked": c.synonyms_checked,
                    "synonym_hits": c.synonym_hits,
                }
                for c in self.candidates
            ],
        }


# ---------------------------------------------------------------- 相似度


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """余弦相似度。任一为空或长度不等时返回 0.0（不抛错、不返回 1.0）。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# ---------------------------------------------------------------- 索引


class VocabularyIndex:
    """词表索引。载入全部条目到内存，按需检索。

    规模是 1346 条 / 45 族，内存索引完全够用，不必上向量库。
    """

    def __init__(self, entries: Sequence[TagEntry]):
        self.entries: List[TagEntry] = list(entries)
        self.by_id: Dict[int, TagEntry] = {e.id: e for e in self.entries}
        self.by_family: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            self.by_family.setdefault(e.family_id, []).append(e)
        # 同义词 → 条目（一个同义词可能对应多个条目）
        self.synonym_map: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            for s in e.norm_synonyms:
                self.synonym_map.setdefault(s, []).append(e)
        self.by_name: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            self.by_name.setdefault(e.norm_name, []).append(e)

    def __len__(self) -> int:
        return len(self.entries)

    @property
    def families(self) -> List[str]:
        return sorted(self.by_family)

    # ------------------------------------------------------------ 检索

    def search(
        self,
        query: str,
        family: Optional[str] = None,
        top_k: int = 8,
        vector: Optional[List[float]] = None,
        min_score: float = 0.30,
    ) -> Tuple[List[Candidate], SearchTrace]:
        """检索候选标签。

        打分（同一标签取最高分；公式以 `_score_pool` 现实现为准，
        2026-12-13 终审按代码校正此 docstring）：
        - exact  : 标准名精确匹配        1.00
        - name   : 名称核心词命中        0.55 + 0.45 × 核心词覆盖率
        - synonym: 同义词匹配            0.50 + 0.45 × 同义词覆盖率
        - signal : 证据信号命中          min(0.95, 0.45 + 0.30 × 最佳信号覆盖率
                                            + 0.05 × min(命中条数, 3))；
                                           命中条数 < SIGNAL_ALIGNMENT_MIN_HITS
                                           时整条不成立（波1 Task2 旋钮）
        - vector : 向量余弦              cosine 值

        family 给定时只在族内检索；族内无命中时**回退全表**并在 trace 里标注，
        但回退结果不得低于同级的族内结果排序 —— 回退是补充，不是替换。

        ⚠️ **立项卡 β（族先验变体）**：旗 `ALIGN_FAMILY_VARIANT` 开着时，
        候选池与排序按变体规格走（`ALIGN_FAMILY_PRESETS`）：
        - `same_family_only`：候选池**只留同族**，且**关掉「族内无命中回退全表」**
          （那条回退正是跨族毒标签的入口）；
        - `same_family_first`：候选池走全表，**同族排前面**（异族保留、靠后）；
        - `family_prior_15` / `family_prior_20`：候选池走全表，
          **同族候选分数乘 1.5 / 2.0** 再按现制排序键排。

        ⚠️ **需求侧无族 ⇒ 变体逐位空转**：`family` 为 None 时（现制下
        `StructuredRequirement.family_id` 恒 None ⇒ 族是**产物**不是**输入**），
        三档变体**一律退回现制行为**（全表池 + 现制排序键）——
        不是「变体没生效」，是**没有族可先验**。见
        `exp/packs/β族先验_变体穷举_20261214.md` §3「最小补法方案」。
        """
        nq = normalize_for_match(query)
        trace = SearchTrace(
            query=query,
            family_filter=family,
            total_in_table=len(self.entries),
        )

        # 立项卡 β：族先验变体规格（旗默认 None ⇒ 现制逐位不变；未知旗名抛错）。
        family_spec = resolve_family_variant(
            getattr(settings, "ALIGN_FAMILY_VARIANT", None)
        )
        # ⚠️ **需求侧无族 ⇒ 变体空转**：变体作用在「同族」上，
        # 没有族可比 ⇒ 三档一律退回现制（不是静默失效，是前提不成立）。
        if family_spec is not None and not family:
            family_spec = None
            trace.notes.append(
                "族先验变体未生效：需求侧无族信息（family_id 为空）"
                "⇒ 退回现制检索（族是产物不是输入，见 β 交付包 §3）"
            )

        kind = family_spec.get("kind") if family_spec else None

        if kind == "only":
            # 族内限定：**只留同族**，且**不回退全表**。
            pool = self.by_family.get(family, [])
            trace.total_in_family = len(pool)
            scored = self._score_pool(nq, pool, vector)
            if not scored:
                trace.notes.append(
                    f"岗位族「{family}」内无命中 —— 同族限定变体**不回退全表**"
                )
        elif kind == "first":
            # 族内优先：候选池全表，同族排前（异族保留、靠后）。
            pool = self.entries
            trace.total_in_family = len(self.by_family.get(family, []))
            scored = self._score_pool(nq, pool, vector)
        elif kind == "prior":
            # 族先验：候选池全表，同族分数乘子（异族不加）。
            pool = self.entries
            trace.total_in_family = len(self.by_family.get(family, []))
            scored = self._score_pool(nq, pool, vector)
            boost = float(family_spec.get("boost") or 1.0)
            if boost != 1.0:
                for c in scored:
                    if c.family_id == family:
                        c.score = c.score * boost
                trace.notes.append(
                    f"族先验：同族候选分数 ×{boost}（异族不加）"
                )
        else:
            pool = self.by_family.get(family, []) if family else self.entries
            trace.total_in_family = len(pool)

            scored = self._score_pool(nq, pool, vector)
            if not scored and family:
                # 族内检索为空 → 回退全表，但明确标注
                trace.fallback_used = True
                trace.notes.append(f"岗位族「{family}」内无命中，回退全表检索")
                scored = self._score_pool(nq, self.entries, vector)
                pool = self.entries

        if kind == "first" and family:
            # 同族优先排序：**同族一块排前**，块内仍是现制排序键 (-score, tag_id)；
            # 异族一块排后，块内同样现制排序键。
            same = [c for c in scored if c.family_id == family]
            other = [c for c in scored if c.family_id != family]
            key = lambda c: (-c.score, c.tag_id)  # noqa: E731
            same.sort(key=key)
            other.sort(key=key)
            scored = same + other
            trace.notes.append(
                f"族内优先：同族 {len(same)} 条排前，异族 {len(other)} 条靠后"
            )
        else:
            scored.sort(key=lambda c: (-c.score, c.tag_id))
        top = scored[:top_k]
        trace.candidates = top
        if not top:
            trace.notes.append("全表检索无命中 —— 该要求将不挂靠任何标准标签")
        return top, trace

    def _score_pool(
        self,
        nq: str,
        pool: Sequence[TagEntry],
        vector: Optional[List[float]],
    ) -> List[Candidate]:
        """在给定候选池内打分"""
        best: Dict[int, Candidate] = {}
        terms = query_terms(nq)
        # 立项卡 α：名称侧（name/synonym）口径变体。旗默认 None ⇒ resolve 返回
        # None ⇒ 下面的变体分支整段不进（现制逐位不变）；旗开着只换名称侧的
        # 覆盖率口径（signal / exact / vector 不动）。
        align_spec = resolve_align_variant(
            getattr(settings, "ALIGN_SCORE_VARIANT", None)
        )

        def offer(c: Candidate):
            cur = best.get(c.tag_id)
            if cur is None or c.score > cur.score:
                best[c.tag_id] = c

        for e in pool:
            # 查过的同义词记进候选 —— 用户要能看到「查了哪些等价路径」。
            # 只记这个词表条目自己的同义词，不记全表 —— 1346 条全记下来没法看。
            checked = list(e.synonyms)

            # exact
            if nq and nq == e.norm_name:
                offer(Candidate(e.id, e.name, e.family_id, 1.00, "exact", e.name,
                                "标准名精确匹配",
                                synonyms_checked=checked))
                continue

            # 三类证据，各自算覆盖率，取最高的那个
            #   名称核心词 —— 名称层面就对得上
            #   同义词     —— 写法不同但意思相同
            #   证据信号   —— 「什么算证明了这条要求」
            #
            # 分数 = 覆盖率 × 证据权重 + 基础分。
            # 覆盖率是跨候选可比的量，所以它能决定排序：
            # `Redis缓存` 命中核心词 `redis缓存` 覆盖 7/7，
            # 而命中同义词 `redis` 只覆盖 5/7 —— 前者该排前面。
            core = e.norm_core
            core_ratio = covered_ratio(nq, core, terms) if core else 0.0
            # 立项卡 α：旗开着时**名称侧两条路径**（name + synonym）的覆盖率按
            # 变体口径重算（整段包含不再白拿 1.000）；signal / exact / vector
            # 一概不动。synonym 也要盖到：同一条怪癖在同义词路径同样成立
            # （「react」5 字同义词凭整段词项吞并拿满 12/24 覆盖 ⇒ 0.725），
            # 只治 name 路径的话怪癖会整体迁移到 synonym 路径继续压信号候选。
            name_ratio = (
                apply_align_variant(align_spec, nq, core, terms, core_ratio)
                if (align_spec is not None and core_ratio > 0) else core_ratio
            )

            top_syn = ""
            syn_ratio = 0.0
            syn_hits: List[str] = []
            for s in e.norm_synonyms:
                if not s:
                    continue
                if contains_signal(nq, s):
                    syn_hits.append(s)
                    r = covered_ratio(nq, s, terms)
                    if align_spec is not None and r > 0:
                        r = apply_align_variant(align_spec, nq, s, terms, r)
                    if r > syn_ratio:
                        syn_ratio, top_syn = r, s

            sig_hits: List[str] = []
            best_sig_ratio = 0.0
            for sig in e.norm_signals:
                if not sig:
                    continue
                if signal_matches(nq, sig, terms):
                    sig_hits.append(sig)
                    best_sig_ratio = max(best_sig_ratio, covered_ratio(nq, sig, terms))

            cands: List[Tuple[float, str, str, str]] = []
            # 名称核心词权重最高 —— 名字对得上是最强的证据
            if name_ratio > 0:
                cands.append((0.55 + 0.45 * name_ratio, "name", core,
                              f"名称核心词命中：{core}"))
            if syn_ratio > 0:
                cands.append((0.50 + 0.45 * syn_ratio, "synonym", top_syn,
                              f"同义词匹配：{top_syn}"))
            if len(sig_hits) >= settings.SIGNAL_ALIGNMENT_MIN_HITS:
                # 信号命中按**条数**累加：命中多条说明证据面宽
                base = 0.45 + 0.30 * best_sig_ratio + 0.05 * min(len(sig_hits), 3)
                cands.append((min(0.95, base), "signal", sig_hits[0],
                              f"证据信号命中 {len(sig_hits)} 条：{'、'.join(sig_hits[:3])}"))

            # 查过的同义词记进候选 —— 用户要能看到「查了哪些等价路径」。
            # 只记这个词表条目自己的同义词，不记全表 —— 1346 条全记下来没法看。

            for score, match_type, matched_on, detail in cands:
                offer(Candidate(e.id, e.name, e.family_id, score, match_type,
                                matched_on, detail,
                                synonyms_checked=checked,
                                synonym_hits=syn_hits))

            # vector
            if vector is not None and e.vector:
                sim = cosine(vector, e.vector)
                if sim > 0:
                    offer(Candidate(e.id, e.name, e.family_id, sim, "vector", "",
                                    f"向量余弦 {sim:.3f}"))

        out = [c for c in best.values() if c.score >= 0.0]
        return out

    # ------------------------------------------------------------ 按名反查

    def by_name_exact(self, name: str, family: Optional[str] = None) -> List[TagEntry]:
        """按标准名精确反查。同名跨域时用 family 消歧。"""
        entries = self.by_name.get(normalize_text(name), [])
        if family:
            entries = [e for e in entries if e.family_id == family]
        return entries

    def by_synonym_exact(self, syn: str, family: Optional[str] = None) -> List[TagEntry]:
        """按同义词精确反查。"""
        entries = self.synonym_map.get(normalize_text(syn), [])
        if family:
            entries = [e for e in entries if e.family_id == family]
        return entries

    def resolve(self, name: str, family: Optional[str] = None) -> List[TagEntry]:
        """名称反查：先精确名，后同义词。"""
        hits = self.by_name_exact(name, family)
        if hits:
            return hits
        return self.by_synonym_exact(name, family)
