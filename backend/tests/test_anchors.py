"""五档锚定表 —— 纯计算的判定内核

**这里测的东西是 PRD §三态判定的规范本身。**

锚定表规定「判定落到哪一档」，不许在区间里自由取值。
模型的判断力体现在「哪些证据算数、命中了哪些信号」，
落到哪一档由本模块说了算 —— 所以这张表必须被逐档锁住。
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.anchors import (  # noqa: E402
    COUNTING_GROUPS_KEY,
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
    count_hit_signals,
    extract_counting_groups,
    scale_meets,
    select_best,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(rubric=None, signals=None):
    return StructuredRequirement(
        req_code="R01",
        text="熟悉 Java 开发",
        level="core",
        paragraph="要求段",
        wording="优先",
        count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric=rubric or {},
    )


def _ev(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统",
        role="主导", recent=True, quant=None, scale=None, tr=None):
    if tr is None:
        # 旗值从显式 end_year 推导（Task A 语义：all_before_5y = end < now-5=2021）
        # —— 不再用「not recent」间接推导（end 2025 与「5 年前」无关）。
        tr = {"start_year": 2024, "end_year": 2025, "recent_3y": recent,
              "stale_3_to_5y": False, "all_before_5y": False}
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range=tr, role=role, action="", tech="",
        scale=scale, result_quant=quant, span={"start": 0, "end": 10},
        confidence="high", verified=1,
    )


class TestUnionSignalCount:
    """命中信号数是并集，不是最大值。"""

    def test_two_evidence_one_signal_each_counts_two(self):
        """一条证据命中 1 个信号、另一条命中 1 个 → 并集是 2，不是 1。

        取最大值会算成 1，把满足判成部分满足 —— 白扣一档。
        """
        a = AcceptedEvidence(_ev("E01", quote="使用 Java 开发"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="用 Spring Boot 做服务"), ["Spring"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 2
        assert facts.hit_signals == ["Java", "Spring"]

    def test_same_signal_in_two_evidence_counts_once(self):
        a = AcceptedEvidence(_ev("E01", quote="使用 Java"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="Java 开发"), ["Java"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 1

    def test_empty_accepted_is_zero(self):
        facts = compute_anchors(_req(), [], "参与")
        assert facts.hit_signal_count == 0


class TestPrdSignalCounting:
    """命中数的计数单位 = 词表的 `required_signals`（PRD §三态判定）。

    PRD 的字面口径：「命中 required_signals ≥ 2 条」。
    信号全集里混着两类东西：

    - **细项**（`required_signals`）—— 各自算一项
    - **身份写法**（标签名 + 同义词）—— 说的是同一个能力，**合成一项**

    不分组的话，同一个 MySQL 能力（「MySQL建表 / 索引优化 / SQL编写 …」
    加「MySQL数据库开发 / mysql / sql / mysql数据库」）会被数成六七项独立命中，
    于是一条要求「命中 6 项」就判成「满足」—— 满足的门槛被自己架空了。

        命中数 = |命中 ∩ 细项| + (1 if 命中 ∩ 身份写法 else 0)
    """

    GROUPS = {
        "aspects": ["MySQL建表", "索引优化"],
        "identity": ["MySQL数据库开发", "mysql", "mysql数据库"],
    }

    def test_multiple_spellings_of_one_capability_count_as_one(self):
        """同一个能力的 4 种写法 → 只算 1 项身份。

        旧口径数成 4 项 —— 于是「命中 ≥2」这条满足线被同一个能力顶穿。
        """
        hits = ["MySQL数据库开发", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 1

    def test_one_aspect_plus_identity_counts_two(self):
        """一个细项 + 一个身份写法 = 2 项 —— 刚好够「满足」。"""
        hits = ["MySQL建表", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 2

    def test_two_distinct_aspects_count_two(self):
        """两个不同细项 → 2 项（身份写法一项都不命中就不加）。"""
        hits = ["MySQL建表", "索引优化"]
        assert count_hit_signals(hits, self.GROUPS) == 2

    def test_aspects_and_identity_are_counted_independently(self):
        """两个细项 + 三种身份写法 = 3 项，不是 5 项。"""
        hits = ["MySQL建表", "索引优化", "MySQL数据库开发", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 3

    def test_old_counting_without_groups_is_kept(self):
        """**读不到分组时退回旧口径**（命中数 = |命中|）。

        老数据、没对齐过的要求都没有分组 ——
        退回旧口径，不许崩，更不许静默算成 0。
        """
        assert count_hit_signals(["a", "b", "c"], None) == 3
        assert count_hit_signals(["a", "b", "c"], {}) == 3

    def test_groups_are_read_out_of_the_search_trace(self):
        """分组随要求带下来（`search_trace`），判定层不查库。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表", "mysql"], rubric={},
            search_trace={COUNTING_GROUPS_KEY: self.GROUPS},
        )
        groups = extract_counting_groups(req)
        assert groups is not None
        assert groups["aspects"] == ["MySQL建表", "索引优化"]
        assert groups["identity"] == ["MySQL数据库开发", "mysql", "mysql数据库"]

    def test_missing_groups_are_reported_as_missing(self):
        """没有分组 → None（不是空分组）—— 空分组会让命中数静默变 0。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表"], rubric={},
        )
        assert extract_counting_groups(req) is None

    def test_compute_anchors_counts_with_the_groups(self):
        """`compute_anchors` 用分组口径数命中 —— 两条路径都走它。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表", "mysql"], rubric={},
            search_trace={COUNTING_GROUPS_KEY: self.GROUPS},
        )
        a = AcceptedEvidence(_ev("E01", quote="使用 MySQL 建表"), ["MySQL建表"])
        b = AcceptedEvidence(_ev("E02", quote="用 mysql 做运维"), ["mysql"])
        facts = compute_anchors(req, [a, b], "主导")
        # 旧口径是 2（两项命中）；新口径是 1 项细项 + 1 项身份 = 2。
        assert facts.hit_signal_count == 2
        # 三种身份写法一起命中时**只算 1 项身份**：
        # 命中了 3 个信号（旧口径 3），实际只是 1 个细项 + 1 个身份 = 2。
        c = AcceptedEvidence(_ev("E03", quote="mysql数据库"), ["mysql数据库"])
        d = AcceptedEvidence(_ev("E04", quote="MySQL数据库开发"), ["MySQL数据库开发"])
        facts2 = compute_anchors(req, [a, c, d], "主导")
        assert len(facts2.hit_signals) == 3
        assert facts2.hit_signal_count == 2


class TestAlignmentProducesTheGroups:
    """**分组由对齐阶段产生** —— 判定层不许自己查库。

    查库就等于判定层自己认一遍词表：词表一改，两边长出两套口径，
    「降级」就变成了「换了一套口径」。
    """

    @staticmethod
    def _index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        # **同名的两份词条** —— 「SQL性能优化」在两个族里各有一份，
        # 名字相同但 `required_signals` 不同。
        # 按名字找会取错那一份（Task 12 的口径复核就是这么发现的）。
        return VocabularyIndex([
            TagEntry(id=1, name="SQL性能优化", family_id="后端开发",
                     required_signals=["SQL编写", "执行计划分析"],
                     synonyms=["sql性能"]),
            TagEntry(id=2, name="SQL性能优化", family_id="数据分析",
                     required_signals=["慢查询优化", "SQL编写"],
                     synonyms=["sql性能", "慢查询"]),
        ])

    def test_groups_follow_the_aligned_tag_id(self):
        """分组取的是**挂靠到的那一条**（按 tag_id），不是同名的另一条。"""
        from app.services.alignment import align_requirements

        req = StructuredRequirement(
            req_code="R01", text="具备慢查询治理经验", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="SQL性能优化", family_id="数据分析", rubric={},
        )
        align_requirements([req], self._index())
        assert req.capability_tag_id == 2
        groups = extract_counting_groups(req)
        assert groups is not None
        assert groups["aspects"] == ["慢查询优化", "SQL编写"]
        assert "执行计划分析" not in groups["aspects"]
        # 身份写法 = 标签名 + 同义词，合成一项
        assert groups["identity"] == ["SQL性能优化", "sql性能", "慢查询"]

    def test_unaligned_requirement_has_aspects_and_the_capability_as_identity(self):
        """挂靠不上 → 派生信号算细项，**能力名归身份**。

        ⚠️ 这条断言以前写的是「挂靠不上 → **没有身份组**」——
        那正是终审 I-1(b) 说的口径分裂：挂靠成功时能力名在身份组
        （`_counting_groups_of`），挂靠不上时能力名被当成了细项
        （`_fallback_counting_groups`），
        于是**同一条要求挂不挂词表，拿到的分数不一样**。
        断言改成与挂靠成功的分支**同构**。
        """
        from app.services.alignment import align_requirements

        req = StructuredRequirement(
            req_code="R16", text="本科及以上学历，计算机相关专业", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="本科学历", rubric={},
        )
        result = align_requirements([req], self._index())
        assert req.req_code in result.unaligned
        groups = extract_counting_groups(req)
        assert groups is not None
        # 能力名归**身份**（同一个能力的多种写法合成一项）
        assert groups["identity"] == ["本科学历"]
        assert "本科学历" not in groups["aspects"]
        assert groups["aspects"]


class TestOverlapSignalIsCountedOnce:
    """I1 —— **「既是细项又是同义词」的信号只能算 1 项。**

    词表里有 328 / 1346（历史口径——I1 修复当时的词表规模，词表随内容批增长）条条目的某个 `required_signals`
    同时也是它自己的同义词（例：「消息队列开发」的细项里有一条「消息队列」，
    同义词里也有「消息队列」）。这种信号命中时，
    旧口径把它数了两次（一次当细项、一次当身份加成）——
    「命中 ≥2 才算满足」那条线被**一个信号**顶穿。
    """

    GROUPS = {
        "aspects": ["消息队列", "异步解耦", "削峰填谷", "消息可靠投递"],
        "identity": ["消息队列开发", "消息队列"],
    }

    def test_the_overlapping_signal_alone_counts_one(self):
        """只命中那个重叠信号 → 1 项，不是 2 项。"""
        assert count_hit_signals(["消息队列"], self.GROUPS) == 1

    def test_the_overlapping_signal_does_not_add_the_identity_item(self):
        """细项与身份写法同时命中，但身份那一项就是同一个信号的重叠部分
        → 仍然只算 1 项（不额外加身份项）。"""
        assert count_hit_signals(["消息队列", "消息队列开发"], self.GROUPS) == 1

    def test_two_real_fine_items_still_count_two(self):
        """**不许把口径修成「一律不给身份项」** —— 两个不同细项仍是 2 项。"""
        assert count_hit_signals(["消息队列", "削峰填谷"], self.GROUPS) == 2

    def test_the_same_fine_item_reported_twice_counts_one(self):
        """同一个细项报两遍不算两项命中。"""
        assert count_hit_signals(["消息队列", "消息队列"], self.GROUPS) == 1

    def test_identity_only_hit_still_gives_the_identity_item(self):
        """没有命中重叠信号时，身份写法照旧合成一项
        （12-C 的口径不许被这次修复连坐）。"""
        groups = {
            "aspects": ["MySQL建表", "索引优化"],
            "identity": ["MySQL数据库开发", "mysql"],
        }
        assert count_hit_signals(["MySQL建表", "mysql"], groups) == 2


class TestTag35Example:
    """I1 —— 评审给的例子：**tag 35「消息队列开发」**。

    简历「负责消息队列的搭建与运维」——
    旧口径数成 2 项（细项「消息队列」算一次 + 身份加成再一次）→ 判「满足/4」；
    按 PRD 字面（命中 `required_signals` = 1 条）应是「部分满足/2」。
    """

    @staticmethod
    def _index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        # **词表里真实的那一条**（seed_vocabulary.sql 的 id=35）。
        return VocabularyIndex([
            TagEntry(
                id=35, name="消息队列开发", family_id="后端开发",
                required_signals=["消息队列", "异步解耦", "削峰填谷", "消息可靠投递"],
                synonyms=["消息队列"],
            ),
        ])

    @staticmethod
    def _requirement():
        return StructuredRequirement(
            req_code="R01", text="具备消息队列开发经验", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="消息队列开发", rubric={},
        )

    @staticmethod
    def _evidence():
        return EvidenceBlock(
            ev_code="E01", raw_quote="负责消息队列的搭建与运维",
            source="工作经历",
            time_range={"start_year": 2023, "end_year": 2025, "recent_3y": True,
                        "stale_3_to_5y": False, "all_before_5y": False},
            role="主导", action="", tech="", scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )

    def test_the_resume_proves_one_fine_item(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = self._requirement()
        align_requirements([req], self._index())
        out = judge_requirement(req, [self._evidence()])
        assert out.hit_signal_count == 1

    def test_the_state_is_partial_not_satisfied(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = self._requirement()
        align_requirements([req], self._index())
        out = judge_requirement(req, [self._evidence()])
        assert out.state == "部分满足"
        assert out.score == 2


# ---- 词表种子（离线解析，不连库） --------------------------------
#
# 全量词表级的断言要用真实的词表条目（当前 1348 条；
# 词表随内容批增长，数字勿写死 —— 以解析到的为准）。
# 种子就在仓库里（`backend/seed/`）—— 谁 clone 下来都能跑，不写死本机路径。
_SEED_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seed")
_VOCAB_SEED = os.path.join(_SEED_DIR, "seed_vocabulary.sql")
_SYN_SEED = os.path.join(_SEED_DIR, "seed_synonyms_v31.sql")

_VOCAB_ROW = re.compile(
    r"\(\s*(\d+),\s*'([^']*)',\s*'([^']*)',\s*'([^']*)',\s*'((?:[^'\\]|\\.)*)',\s*"
    r"'((?:[^'\\]|\\.)*)',\s*(\d+),\s*'((?:[^'\\]|\\.)*)',\s*'((?:[^'\\]|\\.)*)',\s*"
    r"'(\w+)',\s*(\d)\)"
)
_SYN_ROW = re.compile(r"\(\s*(\d+),\s*'((?:[^'\\]|\\.)*)'\s*\)")


def _load_vocabulary_seed():
    """解析仓库里的词表种子 → {tag_id: {name, aspects, synonyms}}。"""
    tags = {}
    with open(_VOCAB_SEED, encoding="utf-8") as fh:
        content = fh.read()
    for m in _VOCAB_ROW.finditer(content):
        tid = int(m.group(1))
        name = m.group(5).replace("\\\\", "\\")
        try:
            aspects = json.loads(m.group(8).replace("\\\\", "\\"))
        except ValueError:
            aspects = []
        tags[tid] = {"name": name, "aspects": list(aspects), "synonyms": []}
    with open(_SYN_SEED, encoding="utf-8") as fh:
        content = fh.read()
    for m in _SYN_ROW.finditer(content):
        tid = int(m.group(1))
        if tid in tags:
            tags[tid]["synonyms"].append(m.group(2).replace("\\\\", "\\"))
    return tags


class TestVocabularyLevelOverlapNeverCrossesTheLine:
    """I1 —— **全量词表级**：命中一次「既是细项又是同义词」的信号，
    永远跨不过「≥2 判满足」那条线。

    这条断言盯的是**词表本身**：每一条存在重叠的条目，
    命中那个重叠信号都只算 1 项。旧口径下这些条目**条条**会虚高成 2 项。
    """

    def test_no_overlapping_entry_reaches_two_from_one_signal(self):
        tags = _load_vocabulary_seed()
        assert len(tags) > 1000, "前提：词表种子解析出来了"
        checked = 0
        for tid, t in tags.items():
            aspects = set(t["aspects"])
            identity = set([t["name"]] + t["synonyms"])
            overlap = aspects & identity
            if not overlap:
                continue
            checked += 1
            groups = {"aspects": list(aspects), "identity": list(identity)}
            for sig in overlap:
                n = count_hit_signals([sig], groups)
                assert n < 2, (tid, t["name"], sig, n)
                # **生产形状**：简历里那个词同时落进标签标准名
                # （信号匹配是词项级的，「消息队列」会命中「消息队列开发」）。
                # 标签名本身也是细项时不算这一项 —— 那已经是两项细项了。
                if t["name"] not in aspects:
                    n2 = count_hit_signals([sig, t["name"]], groups)
                    assert n2 < 2, (tid, t["name"], sig, n2)
        # 前提：重叠条目 328 条（评审实测口径）。
        assert checked >= 300, f"重叠条目数异常：{checked}"

    def test_no_normalized_overlapping_entry_reaches_two_from_one_signal(self):
        """**I-A（第二轮）—— 归一化后同名也算重叠。**

        匹配层（`vocabulary.signal_matches`）比的是
        `vocabulary.normalize_for_match`，不是原字符串。
        词表里另有 **286 条**条目的细项与身份写法**归一化后同名、
        字面不同**（`Python` 细项 ↔ `python` 同义词）。

        旧口径（按原字符串判重叠）会把这两条当成两个信号 → 数成两项独立命中
        → 「命中 ≥2 才算满足」那条线被**同一个词**顶穿。

        前提（控制器独立复核，历史口径——当时词表 1346 条，词表随内容批增长）：
        词表 1346 条，精确字面重叠 326 条，仅归一化后重叠 275 条，合计 **601 条**。

        ⚠️ **614 → 601 的变化** ✓ ✓ ——
        2026-12-03 的 R-A「泛用信号清理」拿掉了 13 条**既是细项又是身份写法**
        的泛用信号 ⇒ 归一化重叠随之少了 13 条 ✓ ✓。
        ⇒ **本测试守的不变量没变** ✓ ✓：「同一个词不许顶穿成两项命中」✓ ✓。
        """
        tags = _load_vocabulary_seed()
        assert len(tags) == 1348, "前提：词表种子解析出来了（1348 条）"

        from app.services.vocabulary import normalize_for_match

        checked = 0
        exact_only = 0
        for tid, t in tags.items():
            aspects = set(t["aspects"])
            identity = set([t["name"]] + t["synonyms"])
            groups = {"aspects": list(aspects), "identity": list(identity)}

            aspect_norm = {normalize_for_match(a) for a in aspects}
            identity_norm = {normalize_for_match(i) for i in identity}
            overlap_norm = {
                (a, i) for a in aspects for i in identity
                if normalize_for_match(a) == normalize_for_match(i)
                and normalize_for_match(a)
            }
            if not overlap_norm:
                continue
            checked += 1
            if not (aspects & identity):
                exact_only += 1
            for aspect, identity_sig in sorted(overlap_norm):
                # 只命中那个归一化同名的信号 → 只算 1 项。
                n = count_hit_signals([aspect], groups)
                assert n < 2, (tid, t["name"], aspect, identity_sig, n)
                # **生产形状**：细项与身份写法两种写法同时命中（同一份证据）
                # → 仍然只算 1 项。
                n2 = count_hit_signals([aspect, identity_sig], groups)
                assert n2 < 2, (tid, t["name"], aspect, identity_sig, n2)

        # 前提：归一化后重叠 601 条（326 精确 + 275 仅归一化）。
        # ⚠️ 门槛留了余量（595 / 270）⇒ 以后词表再动，
        # **真出问题了会红** ✓ ✓，但正常的词表维护不会误报 ✓ ✓。
        assert checked >= 595, f"归一化重叠条目数异常：{checked}"
        assert exact_only >= 270, f"仅归一化重叠的条目数异常：{exact_only}"


class TestNormalizedOverlapInProductionPath:
    """**I-A（第二轮）—— 生产路径复现**：同一份证据只含一个词时，
    不该被数成「两项独立命中」→ 不该判「满足/4」。

    复审给的三条生产路径例子（真实词表、真实匹配器）：

    | 标签 | 证据 | 旧口径 | 修好后 |
    |---|---|---|---|
    | [13] Python后端开发 | 负责 Python 的搭建与运维 | 2 → 满足/4 | 1 → 部分满足/2 |
    | [5] MyBatis持久层开发 | 使用 MyBatis 搭建持久层 | 2 → 满足/4 | 1 → 部分满足/2 |
    | [9] MongoDB开发 | 基于 MongoDB 存储用户数据 | 2 → 满足/4 | 1 → 部分满足/2 |
    """

    @staticmethod
    def _index(tag_id: int):
        from app.services.vocabulary import TagEntry, VocabularyIndex

        tags = _load_vocabulary_seed()
        t = tags[tag_id]
        return VocabularyIndex([
            TagEntry(
                id=tag_id, name=t["name"], family_id="后端开发",
                required_signals=t["aspects"], synonyms=t["synonyms"],
            ),
        ])

    @staticmethod
    def _requirement(capability: str):
        return StructuredRequirement(
            req_code="R01", text=f"具备{capability}经验", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability=capability, rubric={},
        )

    @staticmethod
    def _evidence(quote: str):
        return EvidenceBlock(
            ev_code="E01", raw_quote=quote, source="工作经历",
            time_range={"start_year": 2023, "end_year": 2025, "recent_3y": True,
                        "stale_3_to_5y": False, "all_before_5y": False},
            role="主导", action="", tech="", scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )

    def _run(self, tag_id, capability, quote):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = self._requirement(capability)
        align_requirements([req], self._index(tag_id))
        out = judge_requirement(req, [self._evidence(quote)])
        return out

    def test_tag13_one_word_evidence_is_partial(self):
        """[13] Python后端开发 + 「负责 Python 的搭建与运维」
        → 命中 1 项 → 部分满足/2（旧口径是 2 项 → 满足/4）。"""
        out = self._run(13, "Python后端开发", "负责 Python 的搭建与运维")
        assert out.hit_signal_count == 1
        assert out.state == "部分满足"
        assert out.score == 2

    def test_tag5_one_word_evidence_is_partial(self):
        """[5] MyBatis持久层开发 + 「使用 MyBatis 搭建持久层」
        → 命中 1 项 → 部分满足/2（旧口径是 2 项 → 满足/4）。"""
        out = self._run(5, "MyBatis持久层开发", "使用 MyBatis 搭建持久层")
        assert out.hit_signal_count == 1
        assert out.state == "部分满足"
        assert out.score == 2

    def test_tag9_one_word_evidence_is_partial(self):
        """[9] MongoDB开发 + 「基于 MongoDB 存储用户数据」
        → 命中 1 项 → 部分满足/2（旧口径是 2 项 → 满足/4）。"""
        out = self._run(9, "MongoDB开发", "基于 MongoDB 存储用户数据")
        assert out.hit_signal_count == 1
        assert out.state == "部分满足"
        assert out.score == 2

    def test_tag13_the_identity_item_is_no_longer_double_counted(self):
        """[13] +「熟练使用 Python 与 pandas 完成数据处理」：
        旧口径 3 项（两条细项 + 身份加成），修好后 **2 项** ——
        身份项不再被同一个词顶出来。

        仍是「满足/4」：命中的是**两条不同的 `required_signals`**
        （`Python` 与 `pandas`），按 PRD §三态判定
        「命中 `required_signals` ≥ 2 条」就是「满足」。

        （波1 Task4 起 tag13 信号重写：原证据里的「后端服务」作为 U2
        实锤毒信号已移出词表，本用例证据改用仍在词表内的 `pandas`，
        钉住的行为——两条不同细项 = 满足/4、身份项不重复计数——不变。）"""
        out = self._run(13, "Python后端开发", "熟练使用 Python 与 pandas 完成数据处理")
        assert out.hit_signal_count == 2
        assert out.state == "满足"
        assert out.score == 4


class TestSubstringIsNotTheSameWord:
    """**不许用子串判据** —— 钉住「有意不采用」的方案。

    `mysql建表` ⊂ `mysql`，但 **MySQL 建表是另一个更具体的能力**：
    简历写了「MySQL 建表 + 熟悉 MySQL」= 命中了两条不同的 `required_signals`
    + 一个身份写法 = 3 项，按子串抑制会把它压成 1 项。

    控制器已量过：按子串判会涉及 **756 条**。
    """

    GROUPS = {
        "aspects": ["MySQL建表", "索引优化", "SQL编写"],
        "identity": ["MySQL数据库开发", "mysql", "mysql数据库"],
    }

    def test_a_substring_of_an_aspect_is_still_its_own_item(self):
        """`MySQL建表`（细项）与 `mysql`（身份写法）互为子串但**不相等**
        → 两者都命中时**仍算 2 项**（身份加成照给）。"""
        assert count_hit_signals(["MySQL建表", "mysql"], self.GROUPS) == 2

    def test_the_aspect_alone_is_one_item(self):
        assert count_hit_signals(["MySQL建表"], self.GROUPS) == 1

    def test_two_distinct_aspects_are_still_two(self):
        assert count_hit_signals(["MySQL建表", "SQL编写"], self.GROUPS) == 2


class TestApplyAnchorTable:
    """逐档验证。每一档都要能被唯一地构造出来。"""

    def test_s5_dominant_recent_with_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, has_quant=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s5_dominant_recent_with_scale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, scale_ok=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s4_dominant_recent_without_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 4)

    def test_s3_participant_recent(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="参与",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 3)

    def test_s2_single_signal(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s1_zero_hits(self):
        """**命中 0 项 → s=1**（Task 12 修复轮 §3.1）。

        12-A 之后会出现「命中 0 项」的新情形：候选集非空、模型一条都没采纳。
        检索**找到了**证据但一条都没算数 —— 那是「证据存在但基本不构成
        当前能力证明」，正是 s=1 的语义（贡献 0、计入 J 分母）。

        旧口径把它和「命中 1 项」混在同一支（`n <= 1`），
        靠「没有时间信息就不按不近期扣分」那条兜底碰巧给了 2 分 ——
        那是碰巧，不是口径。
        """
        facts = AnchorFacts(hit_signals=[], role="主导",
                            is_recent=False, has_time_info=False)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_zero_and_one_hits_are_not_the_same_band(self):
        """**0 项与 1 项必须分开**（M2）。"""
        zero = AnchorFacts(hit_signals=[], role="主导",
                           is_recent=True, has_time_info=True)
        one = AnchorFacts(hit_signals=["Java"], role="主导",
                          is_recent=True, has_time_info=True)
        assert apply_anchor_table(zero) == ("部分满足", 1)
        assert apply_anchor_table(one) == ("部分满足", 2)

    def test_zero_hits_is_never_satisfied(self):
        facts = AnchorFacts(hit_signals=[], role="主导",
                            is_recent=True, has_time_info=True)
        state, score = apply_anchor_table(facts)
        assert state == "部分满足"
        assert score == 1

    def test_s2_bystander_with_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s2_stale_usage(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, any_3_to_5=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s1_all_stale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, is_stale=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_s1_no_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_unknown_time_is_not_penalised(self):
        """没有时间信息时，时效锚点整体不适用 —— 不按「不近期」扣到 1。

        学历、证书、项目片段常常不带年份。
        把「不知道」当成「很久以前」会平白扣分：
        2015 年拿的学位证不因为「没写年份」就不算数。
        """
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=False)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_bystander_is_never_satisfied(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        state, _score = apply_anchor_table(facts)
        assert state == "部分满足"

    def test_state_score_one_to_one_mapping(self):
        """state 与 score 一一对应（PRD §三态判定）。"""
        for role in ("主导", "参与", "旁观"):
            for n in range(0, 4):
                for recent in (True, False):
                    facts = AnchorFacts(
                        hit_signals=[f"s{i}" for i in range(n)],
                        role=role, is_recent=recent, has_time_info=True,
                    )
                    state, score = apply_anchor_table(facts)
                    allowed = {"满足": {3, 4, 5}, "部分满足": {1, 2}}
                    assert score in allowed[state], (role, n, recent, state, score)

    # ---- M-11：台账 #7 的三处覆盖缺口（钉子，不是 bug 复现） ----

    def test_non_default_required_signals_hit_is_honoured(self):
        """**覆盖缺口 1** —— 非默认的 `required_signals_hit` 从来没被测过。

        这个参数是判定内核的一部分（门槛项可以要求更多命中数），
        改错了没有任何用例会响。
        """
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=True, has_time_info=True)
        # 要求 2 条 → 命中 1 条不满足
        assert apply_anchor_table(facts, required_signals_hit=2) == ("部分满足", 2)
        # 要求 1 条 → 命中 1 条就满足
        assert apply_anchor_table(facts, required_signals_hit=1) == ("满足", 4)

    def test_bystander_without_recent_contact_is_exactly_one(self):
        """**覆盖缺口 2** —— 「旁观 + 无近期」那条分支的具体值 1 没被钉住。

        以前只有一条宽松的 allowed-set 断言（「分数落在 {1,2} 里」），
        把它改成 2 也不会有任何用例响。
        """
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=False, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_scale_meets_compares_numbers_not_only_substrings(self):
        """**覆盖缺口 3** —— `scale_meets` 的数字比较分支没被直接测过。

        以前只覆盖了「规模文本里含门槛值」的子串路径
        （`min_scale="1000"` 撞上「1000+ 用户」），
        纯数字的比较分支（5000 ≥ 1000）没测 —— 改坏了没人知道。
        """
        req = _req(rubric={"min_scale": "1000"})
        assert scale_meets(req, [_ev(scale={"value": "服务 5000 个请求"})]) is True
        assert scale_meets(req, [_ev(scale={"value": "服务 500 个请求"})]) is False
        # 没有规模信息 → 不达标
        assert scale_meets(req, [_ev(scale=None)]) is False


class TestSelectBest:
    """最优证据的挑选 —— 顺序敏感是有意的。"""

    def test_default_order_picks_highest_role(self):
        a = AcceptedEvidence(_ev("E01", role="旁观"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="主导"), ["Java"])
        assert select_best([a, b]).evidence.ev_code == "E02"

    def test_perturbed_order_can_pick_another(self):
        """扰动锚点顺序会挑到不同的证据 —— 稳定性采样靠这个测出顺序敏感。

        默认顺序 role 优先 → 选主导（哪怕信号少）；
        扰动成 signals 优先 → 选信号多的那条（角色退居其次）。
        """
        a = AcceptedEvidence(_ev("E01", role="主导"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="参与"), ["Java", "Spring", "MySQL"])
        assert select_best([a, b]).evidence.ev_code == "E01"
        best = select_best([a, b], anchor_order=("signals", "role", "recent"))
        assert best is not None
        assert best.evidence.ev_code == "E02"

    def test_empty_returns_none(self):
        assert select_best([]) is None
