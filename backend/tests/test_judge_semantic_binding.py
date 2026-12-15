"""判定层语义绑定（立项卡 D）的单测 —— 钉住四件事 ✓ ✓

1. **旗 = None ⇒ 现制逐位不变**（回滚路径的硬保证）；
   （生产默认已翻：2026-12-15 签字 ⇒ 默认 `a1+a2r+t+q+a5+a6`，
     矩阵 0.920 / 对外 0.875 / 假升 3 ⇒ 见 `exp/packs/立项卡G_A5A6实装_20261215.md`）✓ ✓；
2. **四个子项独立可开关**（`a1` / `a2r` / `t` / `q`，`+` 组合）；
3. **未知旗名抛错**（不静默忽略 —— 静默的后果是「以为治了、其实没治」）；
4. **抽证留痕**（`search_trace["judge_semantic_binding"]` 记录抽掉的证据）。

出处：`exp/packs/立项卡D_判定层语义绑定_20261214.md`（卡 §2 机制要求 / §3 验收判据）。
实现：`app/services/judging.py`（判定层抽证）+ `app/data/tag_signal_overrides.json`
的保留段 `@requirement_signals`（信号集在 JSON、触发规则在代码）。
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.data.build_vocabulary import (  # noqa: E402
    DEFAULT_OVERRIDES_PATH,
    load_requirement_signal_overrides,
    load_signal_overrides,
)
from app.services.anchors import count_hit_signals  # noqa: E402
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import (  # noqa: E402
    JUDGE_BINDING_KEYS,
    JUDGE_BINDING_SEMANTICS,
    JUDGE_BINDING_TRACE_KEY,
    effective_signals,
    evidence_carries_semantics,
    judge_requirement,
    match_evidence,
    requirement_semantics,
    resolve_semantic_binding,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


# ---------------------------------------------------------------- 夹具


def _req(
    code="R01", text="熟悉接口测试", level="must",
    signals=None, capability=None, groups=None,
):
    req = StructuredRequirement(
        req_code=code,
        text=text,
        level=level,
        paragraph="要求段",
        wording="优先",
        count=1,
        signals=signals if signals is not None else ["接口", "服务"],
        is_gate=False,
        gate_rule=None,
        rubric={},
        capability=capability,
    )
    if groups is not None:
        req.search_trace = {"counting_groups": groups}
    return req


def _ev(code="E01", quote="负责用户服务接口开发", role="主导", quant=None):
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role=role, action="", tech="", scale=None, result_quant=quant,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )


@pytest.fixture()
def flag(monkeypatch):
    """设置/撤销判定层语义绑定旗（默认 None = 现制）。"""
    def _set(value):
        monkeypatch.setattr(settings, "JUDGE_SEMANTIC_BINDING", value)
        return value
    monkeypatch.setattr(settings, "JUDGE_SEMANTIC_BINDING", None)
    return _set


# ---------------------------------------------------------------- ① 旗解析


class TestFlagResolution:
    def test_none_and_empty_mean_current_behavior(self):
        assert resolve_semantic_binding(None) == frozenset()
        assert resolve_semantic_binding("") == frozenset()
        assert resolve_semantic_binding("   ") == frozenset()

    def test_single_and_combined_names(self):
        assert resolve_semantic_binding("a1") == frozenset({"a1"})
        assert resolve_semantic_binding("a1+a2r") == frozenset({"a1", "a2r"})
        assert resolve_semantic_binding("a1+a2r+t+q") == frozenset(
            {"a1", "a2r", "t", "q"})

    def test_case_and_space_insensitive(self):
        assert resolve_semantic_binding(" A1 + A2R ") == frozenset({"a1", "a2r"})

    def test_unknown_name_raises(self):
        """未知子项**直接抛错**（不静默忽略）✓✓。"""
        with pytest.raises(ValueError) as ei:
            resolve_semantic_binding("a1+bogus")
        assert "bogus" in str(ei.value)

    def test_unknown_name_raises_at_judge_time(self, flag):
        """旗名写错 ⇒ 判定层立刻炸，不许「以为治了、其实没治」✓✓。"""
        flag("a1+bogus")
        with pytest.raises(ValueError):
            requirement_semantics(_req())

    def test_known_keys_are_exactly_the_nine(self):
        """四个（D 批）+ 两个（A5/A6，2026-12-15 实装）+ x1 + x2 + x3（靶子 A，2026-12-16）✓✓"""
        assert set(JUDGE_BINDING_KEYS) == {
            "a1", "a2r", "t", "q", "a5", "a6", "x1", "x2", "x3"}
        assert set(JUDGE_BINDING_SEMANTICS) == set(JUDGE_BINDING_KEYS)

    def test_x1_is_one_more_semantic_not_new_mechanism(self):
        """x1 走**同一套**机制（判定层抽证 + 独立旗）⇒ 不新增代码路径 ✓✓"""
        assert JUDGE_BINDING_SEMANTICS["x1"] == ("数据工程语义",)

    def test_x2_is_four_finer_semantics_not_new_mechanism(self):
        """x2 走**同一套**机制 ⇒ 只是把「数据工程」拆成四条按要求类型对齐的语义 ✓✓"""
        assert JUDGE_BINDING_SEMANTICS["x2"] == (
            "数仓建模语义", "批量处理语义", "数据质量语义", "数据血缘语义")

    def test_a5_a6_are_semantics_not_new_mechanisms(self):
        """A5/A6 走**同一套**机制（判定层抽证 + 独立旗）⇒ 不新增代码路径 ✓✓"""
        assert JUDGE_BINDING_SEMANTICS["a5"] == ("云原生框架语义",)
        assert JUDGE_BINDING_SEMANTICS["a6"] == ("订单域语义",)


# ---------------------------------------------------------------- ② 默认 OFF 逐位不变


class TestDefaultOffBitIdentical:
    def test_flag_off_keeps_target_row_satisfied(self, flag):
        """软件测试_04 的 R19「熟悉接口测试」：旗关时**维持现制的满足** ✓✓。"""
        flag(None)
        req = _req()
        out = judge_requirement(req, [_ev()])
        assert out.state == "满足"
        assert req.search_trace.get(JUDGE_BINDING_TRACE_KEY) is None

    def test_empty_flag_same_as_none(self, flag):
        flag(None)
        base = judge_requirement(_req(), [_ev()])
        flag("")
        assert judge_requirement(_req(), [_ev()]).state == base.state

    def test_off_leaves_signals_untouched(self, flag):
        """旗关 ⇒ 要求侧信号不加进信号集（现制逐位不变）✓✓。"""
        flag(None)
        req = _req(text="输出设计组件库文档与使用规范", signals=["组件库"])
        assert effective_signals(req) == ["组件库"]

    def test_off_leaves_all_other_requirements_untouched(self, flag):
        """旗关 ⇒ 不绑定任何要求（抽证逻辑整段不执行）✓✓。"""
        flag(None)
        assert requirement_semantics(_req()) == []
        assert requirement_semantics(
            _req(text="开展 B 端 SaaS 产品需求分析")) == []


# ---------------------------------------------------------------- ③ A1 抽证


class TestA1抽证:
    def test_a1_drops_capability_name_evidence(self, flag):
        """A1 开 ⇒ 「命中了词、说的却不是这件事」的证据被抽掉 ✓✓。"""
        flag("a1")
        req = _req()
        out = judge_requirement(req, [_ev()])
        assert out.state == "简历未证明"
        assert out.score is None

    def test_a1_trace_records_dropped_evidence(self, flag):
        """抽证必须留痕 —— 静默抽证等于换了一套口径却不说 ✓✓。"""
        flag("a1")
        req = _req()
        judge_requirement(req, [_ev()])
        trace = req.search_trace[JUDGE_BINDING_TRACE_KEY]
        assert trace["语义"] == ["测试语义"]
        assert "E01" in trace["抽掉证据"]

    def test_a1_keeps_real_test_evidence(self, flag):
        """真证据带测试语义 ⇒ 不抽（**零假杀**）✓✓。"""
        flag("a1")
        req = _req(signals=["自动化测试", "测试用例"])
        ev = _ev(code="E02", quote="编写接口自动化测试用例，覆盖核心下单链路")
        out = judge_requirement(req, [ev])
        assert out.state == "满足"
        assert req.search_trace.get(JUDGE_BINDING_TRACE_KEY) is None

    def test_a1_only_binds_test_requirements(self, flag):
        """A1 只管「要求文本含测试」的要求 ⇒ 别的要求不受影响 ✓✓。"""
        flag("a1")
        req = _req(code="R09", text="熟悉 Java 开发", signals=["Java", "Spring"])
        ev = _ev(code="E03", quote="使用 Java 与 Spring Cloud 开发订单系统")
        assert judge_requirement(req, [ev]).state == "满足"

    def test_a1_is_independent_from_other_subitems(self, flag):
        """子项独立：只开 a1 时，T/Q 语义不生效 ✓✓。"""
        flag("a1")
        req = _req(code="R10", text="制定测试方案", signals=["测试方案", "质量保障"])
        assert requirement_semantics(req) == ["测试语义"]

    def test_a1_off_restores_exactly(self, flag):
        """开关翻回 ⇒ 与现制逐位一致（回滚 = 关单开关）✓✓。"""
        flag(None)
        base = judge_requirement(_req(), [_ev()])
        flag("a1")
        assert judge_requirement(_req(), [_ev()]).state == "简历未证明"
        flag(None)
        again = judge_requirement(_req(), [_ev()])
        assert again.state == base.state
        assert again.score == base.score

    def test_a1_is_row_level_not_evidence_level(self, flag):
        """**A1 是行级口径**（卡 §1：「要求…方成立」）✓✓

        这一行里**只要有一条**证据带测试语义 ⇒ 整行成立
        （不逐条抽 —— 逐条抽会把真行打残，软件测试_02 实测就是这么伤的）。
        """
        flag("a1")
        req = _req(signals=["接口", "自动化用例"])
        dev = _ev(code="E20", quote="负责用户服务接口开发，使用 Java 与 Spring Boot 搭建服务")
        real = _ev(code="E21", quote="使用 pytest 编写接口自动化用例 300+ 条")
        out = judge_requirement(req, [dev, real])
        assert out.state == "满足"
        assert out.score == 4          # 主导但无量化 ⇒ 4（**没被抽残** ✓）

    def test_t_is_evidence_level(self, flag):
        """**T 是证据级口径**（卡 §1：「排除共现假命中」）✓✓

        一条带测试场景语义的证据 + 一条不带 ⇒ 不带的那条被单独抽掉 ✓✓。
        """
        flag("t")
        req = _req(text="制定测试方案",
                   signals=["测试方案", "测试用例", "可用性测试"])
        real = _ev(code="E22", quote="制定接口测试方案与测试用例，覆盖率提升到 85%")
        noise = _ev(code="E23", quote="参与用户可用性测试 8 轮")
        out = judge_requirement(req, [real, noise])
        assert out.state == "满足"
        trace = req.search_trace[JUDGE_BINDING_TRACE_KEY]
        assert "E23" in trace["抽掉证据"]
        assert "E22" not in trace["抽掉证据"]


# ---------------------------------------------------------------- ④ T 族（测试场景）


class Test测试族:
    def test_t_binds_only_on_test_deliverable_terms(self, flag):
        flag("t")
        assert requirement_semantics(_req(text="熟悉接口测试")) == []
        assert requirement_semantics(_req(text="制定测试方案")) == ["测试场景语义"]

    def test_t_excludes_usability_test_wording(self, flag):
        """「可用性测试」这类共现不算触发（排除信号）✓✓。"""
        flag("t")
        assert requirement_semantics(_req(text="熟悉可用性测试流程")) == []

    def test_t_drops_usability_test_evidence(self, flag):
        """设计简历的「可用性测试 8 轮」喂不动测试场景要求 ✓✓。"""
        flag("t")
        req = _req(text="制定测试方案", signals=["可用性测试", "轮"])
        ev = _ev(code="E05", quote="主导可用性测试 8 轮，输出可用性测试结论")
        assert judge_requirement(req, [ev]).state == "简历未证明"

    def test_t_keeps_real_test_scenario_evidence(self, flag):
        flag("t")
        req = _req(text="制定测试方案", signals=["测试方案", "测试用例"])
        ev = _ev(code="E06", quote="制定接口测试方案与测试用例，覆盖率提升到 85%")
        assert judge_requirement(req, [ev]).state == "满足"


# ---------------------------------------------------------------- ⑤ Q 族（需求分析）


class Test需求族:
    def test_q_binds_on_analysis_requirements(self, flag):
        flag("q")
        req = _req(code="R01", text="开展 B 端 SaaS 产品需求分析", signals=["需求分析"])
        assert requirement_semantics(req) == ["需求分析语义"]

    def test_q_requires_analysis_verb_in_evidence(self, flag):
        """证据必须带分析/调研动词语义 ✓✓（产品经理_05 的 R01）。

        词项「需求」照样命中（喂饱信号），但**语义对不上 ⇒ 抽掉** ✓✓。
        """
        flag("q")
        req = _req(code="R01", text="开展 B 端 SaaS 产品需求分析",
                   signals=["需求", "SaaS"])
        ev = _ev(code="E07", quote="参与 B 端 SaaS 需求评审与需求跟进")
        assert judge_requirement(req, [ev]).state == "简历未证明"

    def test_q_keeps_analysis_evidence(self, flag):
        flag("q")
        req = _req(code="R01", text="开展 B 端 SaaS 产品需求分析",
                   signals=["需求调研", "需求分析"])
        ev = _ev(code="E08", quote="主导 B 端 SaaS 客户需求调研与需求分析")
        assert judge_requirement(req, [ev]).state == "满足"


# ---------------------------------------------------------------- ⑥ A2r 要求侧信号


class TestA2r要求侧信号:
    def test_requirement_side_signals_are_added(self, flag):
        """A2r ⇒ 要求侧信号进信号集（让真证据能被检索到）✓✓。"""
        flag("a2r")
        req = _req(text="输出设计组件库文档与使用规范", signals=["组件库"])
        sigs = effective_signals(req)
        assert "设计系统" in sigs
        assert "设计组件" in sigs

    def test_requirement_side_signals_do_not_inflate_hit_count(self, flag):
        """**只加信号、不动计数口径** ⇒ 要求侧信号命中不计入命中数 ✓✓。

        命中数 = |命中 ∩ 细项| + 身份项（词表分组口径）——
        要求侧信号不在细项里 ⇒ 不参与计数 ✓✓。
        """
        flag("a2r")
        req = _req(
            text="输出设计组件库文档与使用规范",
            signals=["组件库"],
            groups={"aspects": ["设计组件"], "identity": []},
        )
        ev = _ev(code="E09", quote="输出设计组件规范与设计系统说明")
        matched = match_evidence(req, [ev])
        hits = [h for m in matched for h in m.hit_signals]
        assert "设计系统" in hits            # 要求侧信号确实命中了
        assert count_hit_signals(hits, req.search_trace["counting_groups"]) == 1

    def test_a2r_drops_evidence_without_design_semantics(self, flag):
        """「使用规范」这类蹭证不算数 ✓✓（UI-UX设计_04 的 R06/R07/R08）。"""
        flag("a2r")
        req = _req(text="输出设计组件库文档与使用规范", signals=["组件库"])
        ev = _ev(code="E10", quote="输出组件库使用规范并在组内推广")
        assert judge_requirement(req, [ev]).state == "简历未证明"


# ---------------------------------------------------------------- ⑦ 信号集在 JSON


class TestSignalSetLivesInJson:
    def test_reserved_section_exists_and_is_complete(self):
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        for name in JUDGE_BINDING_SEMANTICS:
            for sem in JUDGE_BINDING_SEMANTICS[name]:
                assert sem in specs, sem
                for key in ("触发信号", "排除信号", "要求侧信号", "证据侧信号"):
                    assert key in specs[sem], (sem, key)

    def test_reserved_section_is_not_in_vocabulary_overrides(self):
        """保留段**不进词表覆盖层** ⇒ 词表构建零变化 ✓✓。"""
        overrides = load_signal_overrides(DEFAULT_OVERRIDES_PATH)
        assert "@requirement_signals" not in overrides
        assert all(not k.startswith("@") for k in overrides)

    def test_evidence_semantics_check_is_substring_and_case_insensitive(self):
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        ev = _ev(code="E11", quote="使用 ANT DESIGN 组件搭建后台")
        assert evidence_carries_semantics(ev, ["设计组件"], specs) is True
        ev2 = _ev(code="E12", quote="负责联调与上线支持")
        assert evidence_carries_semantics(ev2, ["设计组件"], specs) is False

    def test_file_is_valid_json_with_reserved_key(self):
        raw = json.load(open(DEFAULT_OVERRIDES_PATH, encoding="utf-8"))
        assert "@requirement_signals" in raw


# ---------------------------------------------------------------- A5 / A6（卡 D §6.7，2026-12-15 实装）


class TestA5云原生框架语义:
    """A5：要求要的是 Spring Cloud / 微服务 ⇒ 证据必须带云原生语义 ✓✓

    ⚠️ **Spring Boot ≠ Spring Cloud** —— Boot 是毒词，**不得**算云原生证据 ✓✓
    """

    def _cloud_req(self, text="使用 Spring Cloud 构建服务"):
        # ⚠️ 信号集照词表那样**含 Spring Boot**（毒词本身在信号集里 ⇒ 蹭证才成立）✓✓
        return _req(code="R09", text=text,
                    signals=["Spring Cloud", "Spring Boot", "微服务"])

    def test_flag_off_keeps_boot_evidence(self, flag):
        """旗关 ⇒ 毒词照旧算命中（现制逐位不变）✓✓"""
        flag(None)
        m = match_evidence(self._cloud_req(),
                           [_ev(quote="使用 Java 与 Spring Boot 搭建服务")])
        assert len(m) == 1

    def test_a5_drops_boot_only_evidence(self, flag):
        """旗开 ⇒ 只有 Spring Boot 的证据不算数 ⇒ 整行未证明 ✓✓"""
        flag("a5")
        m = match_evidence(self._cloud_req(),
                           [_ev(quote="使用 Java 与 Spring Boot 搭建服务")])
        assert m == []

    def test_a5_keeps_real_cloud_evidence(self, flag):
        """旗开 ⇒ 真有 Spring Cloud 证据的照旧算数 ✓✓"""
        flag("a5")
        m = match_evidence(self._cloud_req(),
                           [_ev(quote="基于 Spring Cloud 与 Nacos 构建服务注册")])
        assert len(m) == 1

    def test_a5_only_binds_cloud_requirements(self, flag):
        """旗开 ⇒ 跟云原生无关的要求不受影响 ✓✓"""
        flag("a5")
        req = _req(code="R01", text="负责订单系统后端开发",
                   signals=["后端"])
        m = match_evidence(req, [_ev(quote="参与后端接口开发与联调")])
        assert len(m) == 1

    def test_a5_trace_records_dropped_evidence(self, flag):
        """抽证留痕 ✓✓"""
        flag("a5")
        req = self._cloud_req()
        match_evidence(req, [_ev(code="E07",
                                  quote="使用 Java 与 Spring Boot 搭建服务")])
        trace = req.search_trace[JUDGE_BINDING_TRACE_KEY]
        assert "E07" in trace["抽掉证据"]


class TestA6订单域语义:
    """A6：要求要的是「订单」域 ⇒ 证据必须带订单域语义 ✓✓

    ⚠️ 毒词「后端」「测试」**不算**订单域证据 ✓✓
    """

    def _order_req(self, text="主导订单系统后端架构设计"):
        return _req(code="R01", text=text, signals=["后端"])

    def test_flag_off_keeps_backend_evidence(self, flag):
        flag(None)
        m = match_evidence(self._order_req(),
                           [_ev(quote="参与后端接口开发与联调")])
        assert len(m) == 1

    def test_a6_drops_backend_only_evidence(self, flag):
        flag("a6")
        m = match_evidence(self._order_req(),
                           [_ev(quote="参与后端接口开发与联调")])
        assert m == []

    def test_a6_keeps_real_order_evidence(self, flag):
        flag("a6")
        m = match_evidence(self._order_req(),
                           [_ev(quote="负责订单中心下单与履约链路的架构设计")])
        assert len(m) == 1

    def test_a6_binds_on_order_requirements_only(self, flag):
        """旗开 ⇒ 不含「订单」的要求不绑 ✓✓"""
        flag("a6")
        req = _req(code="R05", text="负责后端服务开发", signals=["后端"])
        m = match_evidence(req, [_ev(quote="参与后端接口开发与联调")])
        assert len(m) == 1


class TestA5A6旗解析与独立性:
    def test_combined_flags_parse(self, flag):
        assert resolve_semantic_binding("a5+a6") == frozenset({"a5", "a6"})
        assert resolve_semantic_binding("a1+a2r+t+q+a5+a6") == frozenset(
            {"a1", "a2r", "t", "q", "a5", "a6"})

    def test_unknown_still_raises(self):
        with pytest.raises(ValueError):
            resolve_semantic_binding("a7")

    def test_a5_and_a6_are_independent(self, flag):
        """开 a5 不影响 a6 ✓✓"""
        flag("a5")
        assert requirement_semantics(
            _req(code="R01", text="主导订单系统后端架构设计")) == []
        flag("a6")
        assert requirement_semantics(
            _req(code="R01", text="主导订单系统后端架构设计")) == ["订单域语义"]

    def test_specs_exist_in_json(self):
        """两条语义都在保留段里登记了（数据可审）✓✓"""
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        assert "云原生框架语义" in specs
        assert "订单域语义" in specs
        for name in ("云原生框架语义", "订单域语义"):
            assert specs[name]["口径"] == "证据级"
            assert specs[name]["触发信号"]
            assert specs[name]["证据侧信号"]

    def test_boot_is_not_cloud_evidence(self):
        """防呆：**Spring Boot 不得**出现在云原生证据侧信号里 ✓✓"""
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        markers = [m.lower() for m in specs["云原生框架语义"]["证据侧信号"]]
        assert "spring boot" not in markers
        assert not any("boot" in m for m in markers)


class TestX1数据工程语义:
    """x1（靶子 A，2026-12-16）：要求要的是**数仓/数据开发**⇒ 证据必须真在讲这件事 ✓✓

    治「`name` 字面挂靠『数据』⇒ 挂到『数据运营』（运营族）⇒ 靠看板/指标判满足 5 分
    ⇒ 连门槛项都放行」（留出_76：JD=数仓开发 / 简历=数据分析师）✓✓
    """

    def _dw_req(self, text="设计并开发数仓分层模型", signals=None):
        # ⚠️ 信号要**像留出_76 那样泛**（「数据」「看板」都能被数据分析师的简历喂饱）
        # ⇒ 那样才复现「字面挂靠 ⇒ 判满足 ⇒ 顶分」这条链 ✓✓
        return _req(code="R01", text=text,
                    signals=signals if signals is not None else ["数据", "看板"])

    #: 数据分析师的简历原话（留出_76 同款：看板/漏斗/A-B，零数仓证据）✓✓
    _ANALYST_QUOTE = "搭建用户增长数据看板，日均产出 20+ 块"

    def test_flag_off_keeps_dashboard_evidence(self, flag):
        """旗关 ⇒ 看板/漏斗这类证据照旧算数（现制逐位不变）✓✓"""
        flag(None)
        m = match_evidence(self._dw_req(), [_ev(quote=self._ANALYST_QUOTE)])
        assert len(m) == 1

    def test_x1_drops_dashboard_only_evidence(self, flag):
        """旗开 ⇒ 只讲看板/漏斗的证据**不算数** ✓✓"""
        flag("x1")
        m = match_evidence(self._dw_req(), [_ev(quote=self._ANALYST_QUOTE)])
        assert m == []

    def test_x1_keeps_real_warehouse_evidence(self, flag):
        """真数仓证据**照旧算数**（不许误杀真证）✓✓"""
        flag("x1")
        m = match_evidence(self._dw_req(),
                           [_ev(quote="负责数据仓库分层模型开发与离线调度")])
        assert len(m) == 1

    def test_x1_binds_on_data_engineering_requirements_only(self, flag):
        """旗开 ⇒ 不含数仓/数据开发类词的要求**不绑** ✓✓"""
        flag("x1")
        req = _req(code="R05", text="负责用户服务接口开发", signals=["服务", "接口"])
        m = match_evidence(req, [_ev(quote="参与后端服务接口开发与联调")])
        assert len(m) == 1
        assert requirement_semantics(req) == []

    def test_x1_trace_records_dropped_evidence(self, flag):
        """抽证留痕 ✓✓"""
        flag("x1")
        req = self._dw_req()
        match_evidence(req, [_ev(code="E09", quote=self._ANALYST_QUOTE)])
        trace = req.search_trace[JUDGE_BINDING_TRACE_KEY]
        assert "E09" in trace["抽掉证据"]

    def test_spec_registered_in_json(self):
        """语义在保留段里登记了（数据可审）✓✓"""
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        assert "数据工程语义" in specs
        spec = specs["数据工程语义"]
        assert spec["口径"] == "证据级"
        assert spec["触发信号"] and spec["证据侧信号"]
        # ⚠️ **要求侧信号留空** ⇒ 检索不变 ⇒ 只做「抽」不做「加」✓✓
        assert not spec["要求侧信号"]

    def test_dashboard_words_are_not_evidence_markers(self):
        """防呆：看板/漏斗/A-B 这些**不得**进证据侧信号（否则抽不掉）✓✓"""
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        markers = [m.lower() for m in specs["数据工程语义"]["证据侧信号"]]
        for bad in ("看板", "漏斗", "a/b", "ab实验", "日报", "指标体系", "hive"):
            assert bad not in markers, f"「{bad}」进了证据侧信号 ⇒ 数据分析师的简历照样算数"

    def test_default_flag_does_not_include_x1(self):
        """⚠️ **默认旗不含 x1** ⇒ 现制逐位不变 ⇒ 翻开默认前必须先实跑验证 ✓✓"""
        default = settings.JUDGE_SEMANTIC_BINDING or ""
        assert "x1" not in default


class TestX2细分语义:
    """x2（靶子 A · 2026-12-16）：把 x1 的「数据工程语义」**按要求类型拆成四条** ✓✓

    治的是 x1 的两个毛病：
    1. **假杀**：x1 的证据侧信号表太窄 ⇒ 分析师的「pandas 日志清洗、用户标签加工」
       （真·批量加工）被抽掉 ⇒ 留出_77 从优秀掉到不匹配 ✓✓；
    2. **语义错位**：x1 一条语义管所有数仓要求 ⇒ 建模要求能被质量/血缘的证据顶 ✓✓。
    ⇒ x2：建模 / 批量 / 质量 / 血缘 各管各的 ⇒ 一条要求只命中一条 ✓✓
    """

    # ---- 四条语义的名字（旗 x2 管的四条）✓✓
    _NAMES = ("数仓建模语义", "批量处理语义", "数据质量语义", "数据血缘语义")

    def _req(self, text, code="R01", signals=None):
        return _req(code=code, text=text,
                    signals=signals if signals is not None else ["数据", "看板"])

    # ---- ① 旗关 ⇒ 现制逐位不变 ✓✓

    def test_flag_off_keeps_everything(self, flag):
        flag(None)
        req = self._req("设计并开发数仓分层模型")
        m = match_evidence(req, [_ev(quote="搭建用户增长数据看板，日均产出 20+ 块")])
        assert len(m) == 1
        assert requirement_semantics(req) == []

    # ---- ② 一条要求只许绑一条语义（多绑会被 AND 成极严条件 ⇒ 误杀）✓✓

    def test_one_requirement_binds_at_most_one_semantic(self, flag):
        flag("x2")
        cases = {
            "设计并开发数仓分层模型": "数仓建模语义",
            "维护离线数据调度": "批量处理语义",
            "开展数据质量监控": "数据质量语义",
            "沉淀可复用的数据资产": "数据血缘语义",
        }
        for text, want in cases.items():
            sem = requirement_semantics(self._req(text))
            assert sem == [want], f"「{text}」绑成 {sem} ⇒ 期望 [{want}]"

    def test_year_and_education_rows_are_never_bound(self, flag):
        """⚠️ **年限/学历行不绑** ⇒ 绑了会把整行抽没 ⇒ 门槛被误杀 ✓✓"""
        flag("x2")
        for text in ("三年以上数据开发或数据平台经验",
                     "三年以上数据治理或数据开发经验",
                     "3年以上数仓或数据开发经验",
                     "具有 3 年以上大数据开发经验",
                     "本科及以上学历"):
            assert requirement_semantics(self._req(text)) == [], text

    # ---- ③ 抽证行为：建模要求不吃「看板/指标体系」证据 ✓✓

    def test_drops_dashboard_evidence_for_modeling_requirement(self, flag):
        flag("x2")
        req = self._req("设计并开发数仓分层模型")
        m = match_evidence(req, [_ev(quote="搭建用户增长数据看板，日均产出 20+ 块")])
        assert m == []

    def test_keeps_real_modeling_evidence(self, flag):
        flag("x2")
        req = self._req("设计并开发数仓分层模型",
                        signals=["建模", "主题域", "事实表", "维度表"])
        m = match_evidence(req, [_ev(quote="按维度建模方法梳理主题域，设计并落地事实表与维度表")])
        assert len(m) == 1

    # ---- ④ **x1 的假杀点**：分析师的 pandas 日志清洗 = 真·批量加工 ⇒ x2 保留 ✓✓

    def test_keeps_pandas_log_cleaning_for_batch_requirement(self, flag):
        flag("x2")
        req = self._req("具备批量数据处理经验",
                        signals=["批量", "日志清洗", "加工", "批处理"])
        m = match_evidence(req, [_ev(quote="使用 pandas 完成日志清洗、用户标签加工与异常值处理")])
        assert len(m) == 1

    def test_x1_would_have_dropped_that_same_evidence(self, flag):
        """⚠️ **x1 把这条抽掉**（它的证据侧信号表太窄）⇒ 这就是 x1 假杀留出_77 的根因 ✓✓

        ⚠️ 这里用的**同一份信号**（证据确实命中了要求信号）⇒
        差别只来自语义绑定 ⇒ 证明「x1 抽掉的是真证」而不是「压根没命中」✓✓
        """
        flag("x1")
        req = self._req("具备批量数据处理经验",
                        signals=["批量", "日志清洗", "加工", "批处理"])
        # 先证明：旗关时这条证据**确实**命中要求信号 ✓✓
        flag(None)
        assert len(match_evidence(req, [_ev(quote="使用 pandas 完成日志清洗、用户标签加工与异常值处理")])) == 1
        flag("x1")
        assert match_evidence(req, [_ev(quote="使用 pandas 完成日志清洗、用户标签加工与异常值处理")]) == []

    # ---- ⑤ 质量 / 血缘两族各管各的 ✓✓

    def test_quality_requirement_drops_asset_only_evidence(self, flag):
        flag("x2")
        req = self._req("具备数据质量规则设计经验", signals=["质量", "校验", "规则", "血缘", "资产"])
        m = match_evidence(req, [_ev(quote="推进数据血缘建设与数据资产登记，支撑数据安全分级")])
        assert m == []

    def test_quality_requirement_keeps_quality_evidence(self, flag):
        flag("x2")
        req = self._req("具备数据质量规则设计经验", signals=["质量", "校验", "规则"])
        m = match_evidence(req, [_ev(quote="设计完整性、唯一性、及时性等质量规则并推动落地")])
        assert len(m) == 1

    def test_lineage_requirement_drops_indicator_dashboard_evidence(self, flag):
        """⚠️ **分析师的「指标体系」不算血缘证据**（那是指标看板，不是资产口径治理）✓✓"""
        flag("x2")
        req = self._req("沉淀可复用的数据资产", signals=["数据资产", "指标", "资产"])
        m = match_evidence(req, [_ev(quote="搭建内容消费核心指标体系，日均产出看板 15 块")])
        assert m == []

    def test_lineage_requirement_keeps_asset_evidence(self, flag):
        flag("x2")
        req = self._req("沉淀可复用的数据资产", signals=["数据资产", "指标", "资产", "口径"])
        m = match_evidence(req, [_ev(quote="沉淀可复用的数据资产与指标口径，跨部门取数需求下降 35%")])
        assert len(m) == 1

    # ---- ⑥ 信号集在 JSON 里登记（数据可审）✓✓

    def test_specs_registered_in_json(self):
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        for name in self._NAMES:
            assert name in specs, name
            spec = specs[name]
            assert spec["口径"] == "证据级"
            assert spec["触发信号"] and spec["证据侧信号"]
            # ⚠️ **要求侧信号留空** ⇒ 检索不变 ⇒ 只做「抽」不做「加」✓✓
            assert not spec["要求侧信号"]

    def test_spec_trigger_sets_are_mutually_exclusive(self):
        """⚠️ **四条语义的触发信号互斥** ⇒ 一条要求不会被 AND 成两条 ✓✓

        判法：任意两条语义 A、B，若 A 的某个触发词出现在 B 的触发词里
        ⇒ 该词要么被 A 的排除信号挡掉，要么被 B 的排除信号挡掉 ✓✓。
        """
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        for a in self._NAMES:
            sa = specs[a]
            for b in self._NAMES:
                if a == b:
                    continue
                sb = specs[b]
                for t in sa["触发信号"]:
                    if t not in sb["触发信号"]:
                        continue
                    # t 同时是 A、B 的触发词 ⇒ 必须有一方的排除信号把它挡掉
                    assert t in sa["排除信号"] or t in sb["排除信号"], (
                        f"触发词「{t}」在 {a} 与 {b} 之间没互斥 ⇒ 一条要求会被 AND 两条语义")

    def test_default_flag_does_not_include_x2(self):
        """⚠️ **默认旗不含 x2** ⇒ 现制逐位不变 ⇒ 翻开默认前必须先实跑验证 ✓✓"""
        default = settings.JUDGE_SEMANTIC_BINDING or ""
        assert "x2" not in default


class TestX3细分语义:
    """x3（靶子 A · 2026-12-16 深夜）：把 x2 的「数据血缘语义」**再拆成三条** ✓✓

    x2 的毛病（DW40 实跑发现的）：
    「数据血缘语义」把 **血缘/元数据/标准/资产/指标口径** 一锅端 ⇒
    证据侧信号表太宽 ⇒ **分析师的「搭建产品指标体系」被当成资产/血缘证据**
    ⇒ 那些行没被抽掉 ⇒ 假升；反过来，「建设统一指标口径」这类真·指标工作
    又因为证据不含「资产/血缘」而被抽没 ⇒ **假杀**
    （DW40：dw19_04 / dw19_07 / dw15_07 / dw19_23 四组假杀都出在这）✓✓

    ⇒ x3：**资产 / 指标口径 / 元数据血缘** 各管各的 ⇒
    「指标体系」只在**指标口径**族算数、在**资产/血缘**族不算数 ✓✓
    """

    _NAMES = ("数仓建模语义", "批量处理语义", "数据质量语义",
              "数据资产语义", "指标口径语义", "元数据血缘语义")

    def _req(self, text, code="R01", signals=None):
        return _req(code=code, text=text,
                    signals=signals if signals is not None else ["数据", "看板"])

    # ---- ① 旗关 ⇒ 现制逐位不变 ✓✓

    def test_flag_off_keeps_everything(self, flag):
        flag(None)
        req = self._req("建设统一指标口径")
        m = match_evidence(req, [_ev(quote="搭建用户增长数据看板，日均产出 20+ 块")])
        assert len(m) == 1
        assert requirement_semantics(req) == []

    # ---- ② 一条要求只许绑一条语义 ✓✓

    def test_one_requirement_binds_at_most_one_semantic(self, flag):
        flag("x3")
        cases = {
            "设计并开发数仓分层模型": "数仓建模语义",
            "维护离线数据调度": "批量处理语义",
            "开展数据质量监控": "数据质量语义",
            "沉淀可复用的数据资产": "数据资产语义",
            "建设统一指标口径": "指标口径语义",
            "推进数据血缘建设": "元数据血缘语义",
        }
        for text, want in cases.items():
            sem = requirement_semantics(self._req(text))
            assert sem == [want], f"「{text}」绑成 {sem} ⇒ 期望 [{want}]"

    def test_year_and_education_rows_are_never_bound(self, flag):
        """⚠️ **年限/学历行不绑**（x3 新增的三条也必须守住）✓✓"""
        flag("x3")
        for text in ("三年以上数据开发或数据平台经验",
                     "三年以上数据治理或数据开发经验",
                     "3年以上数仓或数据开发经验",
                     "具有 3 年以上大数据开发经验",
                     "本科及以上学历"):
            assert requirement_semantics(self._req(text)) == [], text

    # ---- ③ **x3 的核心**：指标口径行 ⇒ 分析师的「指标体系」算数 ✓✓

    def test_metric_requirement_keeps_indicator_system_evidence(self, flag):
        """⚠️ **「搭建产品指标体系」是指标口径工作** ⇒ 在「建设统一指标口径」上算数 ✓✓"""
        flag("x3")
        req = self._req("建设统一指标口径", signals=["指标", "口径", "指标体系"])
        m = match_evidence(req, [_ev(quote="搭建用户增长指标体系（留存、拉新、活跃分层）")])
        assert len(m) == 1

    def test_x2_would_have_dropped_that_same_evidence(self, flag):
        """⚠️ **x2 把这条抽掉** ⇒ 这就是 x2 在 DW40 上假杀的根因 ✓✓"""
        req = self._req("建设统一指标口径", signals=["指标", "口径", "指标体系"])
        ev = _ev(quote="搭建用户增长指标体系（留存、拉新、活跃分层）")
        flag(None)
        assert len(match_evidence(req, [ev])) == 1
        flag("x2")
        assert match_evidence(req, [ev]) == []
        flag("x3")
        assert len(match_evidence(req, [ev])) == 1

    # ---- ④ 但**资产/血缘行**不吃「指标体系」证据（x2 的封堵不能丢）✓✓

    def test_asset_requirement_drops_indicator_system_evidence(self, flag):
        """⚠️ **指标体系 ≠ 数据资产** ⇒ 资产行仍要抽掉它 ✓✓"""
        flag("x3")
        req = self._req("沉淀可复用的数据资产", signals=["数据资产", "指标", "资产"])
        m = match_evidence(req, [_ev(quote="搭建用户增长指标体系（留存、拉新、活跃分层）")])
        assert m == []

    def test_asset_requirement_keeps_asset_evidence(self, flag):
        flag("x3")
        req = self._req("沉淀可复用的数据资产",
                        signals=["数据资产", "指标", "资产", "口径"])
        m = match_evidence(req, [_ev(quote="沉淀可复用的数据资产与指标口径，跨部门取数需求下降 35%")])
        assert len(m) == 1

    def test_lineage_requirement_drops_indicator_system_evidence(self, flag):
        flag("x3")
        req = self._req("推进数据血缘建设", signals=["血缘", "指标", "资产", "元数据"])
        m = match_evidence(req, [_ev(quote="搭建用户增长指标体系（留存、拉新、活跃分层）")])
        assert m == []

    def test_lineage_requirement_keeps_lineage_evidence(self, flag):
        flag("x3")
        req = self._req("推进数据血缘建设", signals=["血缘", "元数据", "标准"])
        m = match_evidence(req, [_ev(quote="梳理数据血缘关系并接入元数据平台，支持影响分析与回溯定位")])
        assert len(m) == 1

    # ---- ⑤ 信号集在 JSON 里登记（数据可审）✓✓

    def test_specs_registered_in_json(self):
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        for name in self._NAMES:
            assert name in specs, name
            spec = specs[name]
            assert spec["口径"] == "证据级"
            assert spec["触发信号"] and spec["证据侧信号"]
            assert not spec["要求侧信号"]

    def test_spec_trigger_sets_are_mutually_exclusive(self):
        """⚠️ **六条语义的触发信号互斥** ⇒ 一条要求不会被 AND 成两条 ✓✓"""
        specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
        for a in self._NAMES:
            sa = specs[a]
            for b in self._NAMES:
                if a == b:
                    continue
                sb = specs[b]
                for t in sa["触发信号"]:
                    if t not in sb["触发信号"]:
                        continue
                    assert t in sa["排除信号"] or t in sb["排除信号"], (
                        f"触发词「{t}」在 {a} 与 {b} 之间没互斥 ⇒ 一条要求会被 AND 两条语义")

    def test_default_flag_does_not_include_x3(self):
        """⚠️ **默认旗不含 x3** ⇒ 现制逐位不变 ✓✓"""
        default = settings.JUDGE_SEMANTIC_BINDING or ""
        assert "x3" not in default

    def test_x2_and_x3_are_mutually_exclusive_variants(self):
        """⚠️ **x2 与 x3 是互斥的两个变体**（同时开 ⇒ 同一行被 AND 成两条语义 ⇒ 极严）✓✓"""
        assert JUDGE_BINDING_SEMANTICS["x2"] != JUDGE_BINDING_SEMANTICS["x3"]
        assert set(JUDGE_BINDING_SEMANTICS["x2"]) & set(JUDGE_BINDING_SEMANTICS["x3"]) == {
            "数仓建模语义", "批量处理语义", "数据质量语义"}
