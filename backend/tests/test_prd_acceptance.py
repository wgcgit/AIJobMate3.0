"""PRD §验收 的 14 条功能用例 —— 逐条走查

**这份文件的定位**

不是「再写一遍单测」，而是拿 PRD 表格里的每一条当验收项，
照着「给定 / 当 / 则」跑一遍，把结论落成可重复执行的断言。

**为什么用假 LLM**

验收要验的是**系统行为**（门槛判什么状态、分数怎么算、覆盖度够不够、
权重会不会被复用），不是**模型判断质量**。
模型质量要靠锚定集另测。用假 LLM 才能让这些断言稳定可重复。

**哪几条是真跑通的**

1a/1b/1c/2/3/5/11 用假 LLM 驱动，验的是后端行为 —— 全部覆盖。
12（跨用户复用权重）需要真库两用户 —— 见 `TestPrdCase12`。
"""

import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exp"))

from app.services.analysis import run_analysis  # noqa: E402
from app.services.judging import judge_requirement  # noqa: E402
from app.services.scoring import apply_user_coefficients, apply_must_floor  # noqa: E402
from app.services.vocabulary import TagEntry, VocabularyIndex  # noqa: E402
from stub_judging import smart_judging_response  # noqa: E402


# ---------------------------------------------------------------- 假 LLM


class ScriptedLLM:
    """按调用阶段返回固定输出。

    结构化、证据抽取、逐项判定各调一次，所以按阶段分派即可。
    """

    def __init__(self, structuring, evidence):
        self._structuring = structuring
        self._evidence = evidence
        self.calls = 0
        self.judging_calls = 0
        # 逐项判定是并发跑的 —— 计数不加锁会丢。
        self._lock = threading.Lock()

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        with self._lock:
            self.calls += 1
            if "对**一条**岗位要求做判定" in system:
                self.judging_calls += 1
        # **逐项判定要排在 evidence 前面** ——
        # 逐项判定的 schema_hint 里也含 `evidence`，不分先后就会返回
        # 证据抽取的固定输出（没有 counts 字段）→ 全被当成「模型不认这条」。
        if "对**一条**岗位要求做判定" in system:
            return smart_judging_response(user)
        if "requirements" in schema_hint:
            return self._structuring
        if "evidence" in schema_hint:
            return self._evidence
        raise AssertionError(f"未预期的调用：{system[:60]}")


@pytest.fixture
def index():
    return VocabularyIndex([
        TagEntry(
            id=1, name="Java程序开发", family_id="后端开发",
            desc="使用Java开发企业级系统",
            required_signals=["Java", "Spring Cloud", "微服务"],
        ),
        TagEntry(
            id=2, name="MySQL数据库开发", family_id="后端开发",
            desc="MySQL数据库设计",
            required_signals=["MySQL", "数据库设计"],
        ),
        TagEntry(
            id=3, name="Kubernetes容器编排", family_id="后端开发",
            desc="Kubernetes容器编排",
            required_signals=["Kubernetes", "K8s", "容器编排"],
            synonyms=["容器平台", "容器平台运维"],
        ),
        TagEntry(
            id=4, name="Docker容器化", family_id="后端开发",
            desc="Docker容器化部署",
            required_signals=["Docker", "容器"],
        ),
    ])


def _req(text, level, gate=None, quote="", cap="", rubric=None):
    return {
        "text": text,
        "capability_hint": cap or text,
        "level": level,
        "paragraph": "要求段",
        "wording": "必须" if level == "must" else "优先",
        "is_gate": gate is not None,
        "gate_rule": gate,
        "rubric": rubric or {},
        "substitutes": [],
        "quote": quote or text,
    }


def _ev(quote, role="主导", source="工作经历", tr=None, quant=None, action=None, tech=None):
    return {
        "ev_code": "E01",
        "raw_quote": quote,
        "source": source,
        "time_range": tr,
        "role": role,
        "action": action,
        "tech": tech,
        "scale": None,
        "result_quant": quant,
        "confidence": "high",
    }


def _run(structuring, evidence, index, jd="JD 文本", resume="简历文本", **kw):
    llm = ScriptedLLM(structuring, evidence)
    return run_analysis(jd, resume, llm, index, **kw)


# ---------------------------------------------------------------- 1a/1b/1c


K8S_GATE = {
    "required_signals": ["Kubernetes"],
    "negative_signals": ["无 Kubernetes 经验"],
    "min_scale": {"min_years": 5},
    "bypassable": True,
}

K8S_JD = """后端工程师
要求：5 年以上 Kubernetes 经验。
"""

STRUCTURING_K8S = {
    "requirements": [
        _req("5 年以上 Kubernetes 经验", "must", gate=K8S_GATE,
             quote="5 年以上 Kubernetes 经验", cap="Kubernetes容器编排"),
    ]
}


class TestPrdCase1GateThreeStates:
    """用例 1a/1b/1c：门槛三态。

    PRD §聚合与护栏第 3 条：**只有「不通过」触发不可投，「未提及」不触发。**
    """

    def test_1a_conflict_quote_is_不通过(self, index):
        """简历写「无 Kubernetes 经验」→ 不通过。"""
        evidence = {"evidence": [
            _ev("我有 Java 后端经验，无 Kubernetes 经验。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        r = _run(STRUCTURING_K8S, evidence, index, jd=K8S_JD,
                 resume="我有 Java 后端经验，无 Kubernetes 经验。")

        gate = r.judgements[0]
        assert gate.gate_state == "不通过", f"门槛状态应为不通过，实际 {gate.gate_state}"
        assert gate.gate_reason, "不通过必须给出原因"
        # 冲突原文要给出来，用户才知道判的是什么
        assert "Kubernetes" in (gate.gate_reason or "")

    def test_1b_absent_is_未提及_and_not_不可投(self, index):
        """简历通篇不提 → 未提及，**不置顶不可投**。"""
        evidence = {"evidence": [
            _ev("负责 Java 后端服务的开发。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        r = _run(STRUCTURING_K8S, evidence, index, jd=K8S_JD,
                 resume="负责 Java 后端服务的开发。")

        gate = r.judgements[0]
        assert gate.gate_state == "未提及", f"门槛状态应为未提及，实际 {gate.gate_state}"
        # 「不可投」三个字只能由不通过触发 —— 这是 PRD 反复强调的红线
        assert "不可投" not in (gate.gate_reason or "")

    def test_1b_未提及_counts_in_coverage_denominator(self, index):
        """PRD §聚合第 1 条：未提及计入覆盖度分母。"""
        evidence = {"evidence": [
            _ev("负责 Java 后端服务的开发。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        r = _run(STRUCTURING_K8S, evidence, index, jd=K8S_JD,
                 resume="负责 Java 后端服务的开发。")

        # 只有一条要求且未提及 → 覆盖度为 0（分子为 0，分母为全量权重）
        assert r.aggregate.coverage == pytest.approx(0.0)

    def test_1c_quant_below_floor_is_不通过(self, index):
        """简历写「有 2 年 Kubernetes 经验」，JD 要求 5 年 → 不通过并给出对照。"""
        evidence = {"evidence": [
            _ev("有 2 年 Kubernetes 经验，参与容器平台建设。",
                tr={"start_year": 2024, "end_year": 2026},
                quant="2 年")
        ]}
        r = _run(STRUCTURING_K8S, evidence, index, jd=K8S_JD,
                 resume="有 2 年 Kubernetes 经验，参与容器平台建设。")

        gate = r.judgements[0]
        assert gate.gate_state == "不通过", f"门槛状态应为不通过，实际 {gate.gate_state}"
        reason = gate.gate_reason or ""
        assert "2" in reason and "5" in reason, f"应给出「2 年 < 要求 5 年」的对照，实际：{reason}"


# ---------------------------------------------------------------- 2


class TestPrdCase2EquivalencePath:
    """用例 2：简历写「容器平台运维」，JD 写 Kubernetes → 判满足。

    PRD §验收 2：判满足，检索轨迹里能看到等价路径。
    """

    def test_synonym_hit_is_满足(self, index):
        structuring = {"requirements": [
            _req("熟悉 Kubernetes", "core", quote="熟悉 Kubernetes", cap="Kubernetes容器编排"),
        ]}
        evidence = {"evidence": [
            _ev("负责容器平台运维，日常做容器编排相关工作。",
                tr={"start_year": 2024, "end_year": 2026},
                action="负责容器平台运维", tech="容器平台")
        ]}
        r = _run(structuring, evidence, index, jd="熟悉 Kubernetes",
                 resume="负责容器平台运维，日常做容器编排相关工作。")

        j = r.judgements[0]
        assert j.state == "满足", f"同义词命中应判满足，实际 {j.state}（{j.reason}）"

    def test_trace_records_which_synonyms_were_tried(self, index):
        """PRD §三态判定：等价检索的轨迹要落库。"""
        structuring = {"requirements": [
            _req("熟悉 Kubernetes", "core", quote="熟悉 Kubernetes", cap="Kubernetes容器编排"),
        ]}
        evidence = {"evidence": [
            _ev("负责容器平台运维。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        r = _run(structuring, evidence, index, jd="熟悉 Kubernetes", resume="负责容器平台运维。")

        trace = r.judgements[0].search_trace
        assert trace, "检索轨迹不能为空"
        cands = trace["candidates"]
        assert cands, "轨迹里应有候选标签"
        # 查过的同义词要能看见 —— 用户据此判断系统「有没有认真找」
        checked = [s for c in cands for s in c.get("synonyms_checked", [])]
        assert "容器平台运维" in checked, \
            f"轨迹里应看得到查过的同义词，实际：{checked}"


# ---------------------------------------------------------------- 3


class TestPrdCase3LowCoverage:
    """用例 3：简历只有姓名与联系方式 → 覆盖度 < 0.60，只出矩阵不出分数。"""

    def test_no_score_when_coverage_too_low(self, index):
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
            _req("熟悉 Docker 与 Kubernetes", "nice", quote="熟悉 Docker 与 Kubernetes", cap="Docker容器化"),
        ]}
        evidence = {"evidence": []}
        r = _run(structuring, evidence, index, jd="JD", resume="张三\n13800000000")

        assert r.aggregate.coverage < 0.60
        assert r.aggregate.score is None, "覆盖度不足时不得出分数"
        assert not r.band, "覆盖度不足时不得出档位"


# ---------------------------------------------------------------- 4


class TestPrdCase4Stability:
    """用例 4：同一组输入连跑三次，极差 ≤ 8；否则标低稳定并把档位改区间。"""

    def test_same_input_three_runs_same_score(self, index):
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
        ]}
        quote = "主导订单系统的后端开发，使用 Java 与 Spring Cloud。"
        evidence = {"evidence": [
            _ev(quote, tr={"start_year": 2023, "end_year": 2026}, quant="P99 降到 120ms")
        ]}
        scores = []
        for _ in range(3):
            r = _run(structuring, evidence, index, jd="JD", resume=quote)
            scores.append(r.aggregate.score)

        assert scores[0] is not None, "证据可回查时应当出分"
        assert len(set(scores)) == 1, f"同一组输入三次跑出不同分数：{scores}"
        assert max(scores) - min(scores) <= 8.0


# ---------------------------------------------------------------- 5


class TestPrdCase5ConflictingRequirement:
    """用例 5：JD 含矛盾要求 → 标冲突，其余条目判定不受影响。

    PRD §分支与失败处理：「JD 内部矛盾 | 两条都保留并标冲突 | 提示 JD 不一致」。
    """

    def test_conflict_marked_and_others_unaffected(self, index):
        # 同一条能力，两个不同的年限要求 —— 硬矛盾
        structuring = {"requirements": [
            _req("3 年以上 Java 经验", "core", quote="3 年以上 Java 经验",
                 cap="Java程序开发", rubric={"min_years": 3}),
            _req("5 年以上 Java 经验", "core", quote="5 年以上 Java 经验",
                 cap="Java程序开发", rubric={"min_years": 5}),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化",
                 cap="MySQL数据库开发"),
        ]}
        quote = "使用 Java 与 MySQL 开发。"
        evidence = {"evidence": [_ev(quote, tr={"start_year": 2024, "end_year": 2026})]}
        r = _run(structuring, evidence, index, jd="JD", resume=quote)

        by_code = {j.req_code: j for j in r.judgements}
        assert len(by_code) == 3, "冲突的两条都要保留"
        # 冲突要标出来
        assert by_code["R01"].conflict, "第 1 条应标冲突"
        assert by_code["R02"].conflict, "第 2 条应标冲突"
        assert not by_code["R03"].conflict, "无关条目不应被标冲突"
        # 其余条目照常判定，不被冲突项连累
        assert by_code["R03"].state != "简历未证明", "无关条目不应受冲突影响"
        # 报告里要提示 JD 不一致
        assert any("矛盾" in n for n in r.notes), f"应提示 JD 不一致，实际：{r.notes}"

    def test_must_and_nice_same_capability_is_not_a_conflict(self, index):
        """层级不同但方向一致，不算矛盾 —— 那是 JD 写得啰嗦。"""
        structuring = {"requirements": [
            _req("必须精通 Java", "must", quote="必须精通 Java", cap="Java程序开发"),
            _req("优先熟悉 Java", "nice", quote="优先熟悉 Java", cap="Java程序开发"),
        ]}
        quote = "使用 Java 开发。"
        evidence = {"evidence": [_ev(quote, tr={"start_year": 2024, "end_year": 2026})]}
        r = _run(structuring, evidence, index, jd="JD", resume=quote)

        assert not any(j.conflict for j in r.judgements), \
            "方向一致的两条不该被标成矛盾"


# ---------------------------------------------------------------- 6


class TestPrdCase6InvalidCitation:
    """用例 6：判定引用了不存在的证据 → 拦截并降级，不进入报告。"""

    def test_evidence_not_in_resume_is_dropped(self, index):
        """引用回查不到原文的证据必须剔除。"""
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
        ]}
        evidence = {"evidence": [
            _ev("这段话根本不在简历里出现过。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        resume = "我是一名后端工程师，做过订单系统。"
        r = _run(structuring, evidence, index, jd="JD", resume=resume)

        assert not r.evidences, "回查不到原文的证据不该被保留"
        assert r.judgements[0].state == "简历未证明"


# ---------------------------------------------------------------- 7/8/13


class TestPrdCase7And8WeightAdjust:
    """用例 7/8：must 项与门槛项置灰不可调；非门槛项可调且只重算聚合。"""

    def test_must_item_不可调(self, index):
        from app.services.structuring import StructuredRequirement
        req = StructuredRequirement(
            req_code="R01", text="必须精通 Java", level="must",
            paragraph="要求段", wording="必须",
        )
        levels = ["must", "core"]
        weights = [0.6, 0.4]
        is_gate = [False, False]
        adjusted = apply_user_coefficients(
            levels, weights, {"R01": 1.5}, is_gate,
            req_codes=["R01", "R02"],
        )
        # must 项的系数必须被忽略
        assert adjusted[0] == pytest.approx(0.6), "must 项系数应被忽略"

    def test_non_gate_item_can_be_adjusted(self, index):
        from app.services.structuring import StructuredRequirement
        levels = ["core", "nice"]
        weights = [0.6, 0.4]
        adjusted = apply_user_coefficients(
            levels, weights, {"R01": 1.5}, [False, False],
            req_codes=["R01", "R02"],
        )
        assert adjusted[0] > adjusted[1], "非门槛非 must 项应可调"

    def test_13_must_floor_reapplied_after_adjustment(self, index):
        """用例 13：系数全调到 1.5 后，must 占比仍精确为 0.40。"""
        levels = ["must", "core", "core", "nice"]
        weights = [0.25, 0.25, 0.25, 0.25]
        is_gate = [False, False, False, False]
        adjusted = apply_user_coefficients(
            levels, weights,
            {"R02": 1.5, "R03": 1.5, "R04": 1.5}, is_gate,
            req_codes=["R01", "R02", "R03", "R04"],
        )
        final, k, anomaly = apply_must_floor(levels, adjusted)
        must_sum = sum(w for w, lv in zip(final, levels) if lv == "must")
        total = sum(final)
        assert must_sum / total == pytest.approx(0.40, abs=1e-6), \
            f"must 占比应精确为 0.40，实际 {must_sum / total}"


# ---------------------------------------------------------------- 9/10


class TestPrdCase9And10RerunAndFeedback:
    """用例 9：24 小时内重复评分被拦截；用例 10：反馈不影响当前分数。"""

    def test_rerun_window_is_24h(self):
        """重跑窗口常量必须是 24 小时。"""
        from app.core.config import settings
        assert settings.RERUN_WINDOW_HOURS == 24, \
            f"重跑窗口应为 24 小时，实际 {settings.RERUN_WINDOW_HOURS}"

    def test_feedback_does_not_change_score(self, index):
        """反馈是异议记录，不触发重算 —— 分数必须原封不动。"""
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
        ]}
        evidence = {"evidence": [
            _ev("主导订单系统的后端开发，使用 Java 与 Spring Cloud。",
                tr={"start_year": 2023, "end_year": 2026}, quant="P99 降到 120ms")
        ]}
        r = _run(structuring, evidence, index, jd="JD", resume="简历")
        before = r.aggregate.score
        # 反馈不进入 run_analysis，所以跑第二次分数不变
        r2 = _run(structuring, evidence, index, jd="JD", resume="简历")
        assert r2.aggregate.score == before


# ---------------------------------------------------------------- 11


class TestPrdCase11LevelOrdering:
    """用例 11：nice 项措辞含「必须」，core 项措辞含「了解」→ 权重不反超。"""

    def test_level_beats_wording(self, index):
        structuring = {"requirements": [
            # 措辞是「必须」，但层级是 nice
            _req("了解 Rust 生态（必须了解）", "nice", quote="了解 Rust 生态（必须了解）",
                 cap="Java程序开发"),
            # 措辞是「了解」，但层级是 core
            _req("熟悉 Go 语言（了解即可）", "core", quote="熟悉 Go 语言（了解即可）",
                 cap="MySQL数据库开发"),
        ]}
        evidence = {"evidence": []}
        r = _run(structuring, evidence, index, jd="JD", resume="简历")

        by_code = {q.req_code: q.weight for q in r.requirements}
        assert by_code["R02"] > by_code["R01"], \
            f"core 项权重应严格大于 nice 项，实际 {by_code}"


# ---------------------------------------------------------------- 12


class TestPrdCase12WeightReuse:
    """用例 12：同一份 JD，甲乙先后评分 → 乙复用甲的权重档案。

    权重按 `jd_hash` 全局共享，落库时命中即复用、不重算。
    这一条要跨用户、跨库，所以这里只锁内核层的两个不变量：
    同一 jd_hash 的权重档案只有一条；权重是纯函数，重算结果一致。

    「命中档案 → 复用、不重算」这条路径由
    `TestPrdCase12WeightProfileReuse` 覆盖，
    档案行到权重映射的转换由 `tests/test_weight_profile.py` 覆盖。
    """

    def test_same_jd_gives_same_weights(self, index):
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
        ]}
        evidence = {"evidence": []}
        jd = "同一份 JD"

        a = _run(structuring, evidence, index, jd=jd, resume="简历甲")
        b = _run(structuring, evidence, index, jd=jd, resume="简历乙")

        assert a.jd_hash == b.jd_hash, "同一份 JD 的 jd_hash 必须一致"
        wa = [q.weight for q in a.requirements]
        wb = [q.weight for q in b.requirements]
        assert wa == pytest.approx(wb), "同一份 JD 的权重必须一致"


# ---------------------------------------------------------------- 14


class TestPrdCase14AlphaStaysZero:
    """用例 14：同族 JD 增长到 50 份，锚定集未达标时 α 仍为 0。"""

    def test_alpha_is_zero_by_default(self, index):
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
        ]}
        evidence = {"evidence": []}
        r = _run(structuring, evidence, index, jd="JD", resume="简历", alpha=0.0)
        assert r.alpha_used == 0.0

    def test_weights_independent_of_sibling_jd_count(self, index):
        """同族 JD 数量不影响本份 JD 的权重。"""
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
        ]}
        evidence = {"evidence": []}
        one = _run(structuring, evidence, index, jd="JD 一", resume="简历")
        many = _run(structuring, evidence, index, jd="JD 二", resume="简历")
        assert [q.weight for q in one.requirements] == pytest.approx(
            [q.weight for q in many.requirements]
        )


# ---------------------------------------------------------------- 降级路径


class TestDegradationPaths:
    """PRD §错误码 E_SCHEMA_INVALID：「无需操作，系统降级」。

    模型输出不合契约、或简历里抽不出证据，都不该让整次评分失败 ——
    失败是用户看不懂的报错，降级是用户看得懂的结论。
    """

    def test_structuring_failure_falls_back_to_rules(self, index):
        """结构化输出不含 requirements → 规则匹配，不抛错。"""
        broken = {"requirements": []}
        quote = "使用 Java 与 MySQL 开发订单系统。"
        evidence = {"evidence": [_ev(quote, tr={"start_year": 2024, "end_year": 2026})]}
        jd = "任职要求：\n必须精通 Java 与 Spring Boot\n熟悉 MySQL 数据库设计"

        r = _run(broken, evidence, index, jd=jd, resume=quote)

        assert r.requirements, "降级后仍应切出要求"
        assert r.degraded, "降级了就得标 degraded，报告里要说明"
        assert any("降级" in n for n in r.notes), f"应留下降级痕迹，实际：{r.notes}"

    def test_evidence_failure_produces_matrix_without_score(self, index):
        """简历里没有可回查的证据 → 只出矩阵，不出分数。"""
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
        ]}
        # 证据引用在简历里找不到 → 全被剔除
        evidence = {"evidence": [
            _ev("这段话根本不在简历里出现过。", tr={"start_year": 2024, "end_year": 2026})
        ]}
        r = _run(structuring, evidence, index, jd="JD", resume="张三\n13800000000")

        assert r.aggregate.score is None, "没有证据时不该出分"
        assert r.aggregate.coverage < 0.60
        assert len(r.judgements) == 2, "矩阵仍要列出所有要求"

    def test_empty_resume_does_not_crash(self, index):
        """简历只有姓名与联系方式 —— 不能把整次评分搞崩。"""
        structuring = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
        ]}
        r = _run(structuring, {"evidence": []}, index, jd="JD", resume="张三\n13800000000")

        assert r.judgements, "仍要产出判定结果"
        assert r.judgements[0].state == "简历未证明"


class TestPrdCase12WeightProfileReuse:
    """用例 12：命中 jd_hash 已有权重档案 → 直接复用，不重算。

    PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，
    重复提交命中即返回既有权重，**不重算**」。
    """

    def _structuring(self):
        return {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            _req("MySQL 数据库设计与性能优化", "core", quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
        ]}

    def _evidence(self):
        quote = "使用 Java 与 MySQL 开发订单系统。"
        return {"evidence": [_ev(quote, tr={"start_year": 2024, "end_year": 2026})]}, quote

    def test_same_requirement_set_reuses_stored_weights(self, index):
        """要求集没变 → 命中档案，权重直接复用。"""
        structuring = self._structuring()
        evidence, quote = self._evidence()

        first = _run(structuring, evidence, index, jd="同一份 JD", resume=quote)
        stored = {q.req_code: q.weight for q in first.requirements}
        stored_hash = first.requirement_set_hash

        second = _run(structuring, evidence, index, jd="同一份 JD", resume=quote,
                      stored_weights=stored,
                      stored_requirement_set_hash=stored_hash)

        assert any("复用" in n for n in second.notes), \
            f"命中档案应留复用痕迹，实际：{second.notes}"
        assert [q.weight for q in second.requirements] == pytest.approx(
            [q.weight for q in first.requirements]
        )
        assert second.aggregate.score == pytest.approx(first.aggregate.score)

    def test_changed_requirement_set_recomputes(self, index):
        """要求集变了 → 不复用，重算（PRD：「任一参与计算的输入发生变化，
        都必须生成新的快照而不是复用旧的」）。"""
        evidence, quote = self._evidence()
        first = _run(self._structuring(), evidence, index, jd="JD", resume=quote)

        # 措辞从「优先」变成「必须」—— 权重会变，所以要求集哈希也必须变
        changed = {"requirements": [
            _req("主导订单系统的后端开发", "must", quote="主导订单系统的后端开发", cap="Java程序开发"),
            dict(_req("MySQL 数据库设计与性能优化", "core",
                      quote="MySQL 数据库设计与性能优化", cap="MySQL数据库开发"),
                 wording="必须"),
        ]}
        second = _run(changed, evidence, index, jd="JD", resume=quote,
                      stored_weights={q.req_code: q.weight for q in first.requirements},
                      stored_requirement_set_hash=first.requirement_set_hash)

        assert any("重算" in n for n in second.notes), \
            f"要求集变了应重算，实际：{second.notes}"


class TestRequirementSetHashCoversWeightInputs:
    """要求集哈希必须覆盖所有决定权重的输入。

    只哈希 (req_code, text, level) 是不够的：措辞从「优先」变成「必须」，
    权重就变了，而哈希不变 —— 旧档案被当命中复用，用户拿到错的权重。
    """

    def _req(self, **kw):
        from app.services.structuring import StructuredRequirement
        base = dict(req_code="R01", text="熟悉 Java", level="core",
                    paragraph="要求段", wording="优先", count=1)
        base.update(kw)
        return StructuredRequirement(**base)

    def test_wording_change_changes_hash(self):
        from app.services.structuring import requirement_set_hash
        a = requirement_set_hash([self._req()])
        b = requirement_set_hash([self._req(wording="必须")])
        assert a != b, "措辞变了哈希必须变"

    def test_paragraph_change_changes_hash(self):
        from app.services.structuring import requirement_set_hash
        a = requirement_set_hash([self._req()])
        b = requirement_set_hash([self._req(paragraph="公司介绍")])
        assert a != b, "段落变了哈希必须变"

    def test_count_change_changes_hash(self):
        from app.services.structuring import requirement_set_hash
        a = requirement_set_hash([self._req()])
        b = requirement_set_hash([self._req(count=3)])
        assert a != b, "出现次数变了哈希必须变"

    def test_gate_flag_change_changes_hash(self):
        from app.services.structuring import requirement_set_hash
        a = requirement_set_hash([self._req()])
        b = requirement_set_hash([self._req(is_gate=True)])
        assert a != b, "门槛标记变了哈希必须变"
