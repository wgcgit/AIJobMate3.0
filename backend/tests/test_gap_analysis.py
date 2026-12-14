"""V3.2 能力差距报告块 —— gap_analysis 服务 + 响应字段测试（Task G1）

规格：docs/superpowers/specs/2026-12-13-v32-能力差距报告块-design.md（唯一契约）
计划：docs/superpowers/plans/2026-12-13-v32-能力差距块.md §Task G1

纯计算、零模型调用 —— 全部输入是内存里的 judgement_items，不连数据库。
断言逐条对着规格 §3（五类判据 + 反问模板）、§4（severity 阶梯 + 排序键）、
§5（GapItem/GapBlock 形状）、§6（边界）的表。

末尾两条是**架构隔离断言**（Task G1 第 4 点）：gap 模块只许在报告装配处
（app/api/v1/analysis.py）被调用，scoring/judging/anchors/alignment/vocabulary
任何一处不许 import 它 —— 差距块是纯展示，一分一毫都不许碰分数。
"""

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.schemas.analysis import (  # noqa: E402
    EvidenceItem,
    GapBlock,
    GapItem,
    JudgementItem,
    ReportResponse,
)
from app.services.gap_analysis import (  # noqa: E402
    DEFAULT_NOW_YEAR,
    build_gaps,
)

NOW = 2026  # 与生产锚年同款（evidence.detect_time_range 默认 / anchors._STALE_NOW_YEAR）


# ---------------------------------------------------------------- 构造器


def _ev(code="E01", end_year=None, role="参与", source="工作经历"):
    """内存证据 —— 规格说时效判据「直接读 cited_evidence[].time_range.end_year」。"""
    tr = None
    if end_year is not None:
        tr = {"start_year": end_year - 2, "end_year": end_year}
    return EvidenceItem(
        ev_code=code,
        raw_quote="使用 Java 与 Spring 开发订单系统",
        role=role,
        time_range=tr,
        source=source,
    )


def _j(**kw):
    base = dict(
        req_code="R01",
        text="熟悉 Java 开发",
        level="core",
        weight=0.10,
        state="部分满足",
        score=2,
        cited_evidence=[],
        search_trace=None,
        gate_state=None,
    )
    base.update(kw)
    return JudgementItem(**base)


def _yv(**kw):
    """year_verify 轨迹行 —— judging._write_year_trace 写下的键形状。"""
    row = {"n": 5, "union_years": 3, "related_years": 3,
           "blocks_dated": 1, "blocks_total": 2, "took_over": True}
    row.update(kw)
    return {"year_verify": row}


def _one(**kw):
    """单条要求的差距项；无差距（不落五类/被排除）时返回 None。"""
    block = build_gaps([_j(**kw)], now_year=NOW)
    return block.items[0] if block.items else None


# ---------------------------------------------------------------- 架构隔离

# 隔离扫描用的**同一个判定**（纯正则，抽出来给 canary 复用）——
# 真测试与 canary 共用这一个符号：将来谁把正则改弱，canary 先红。
_GAP_REF = re.compile(r"gap_analysis|build_gaps")


def _references_gap_module(text: str) -> bool:
    """文本里出现 gap 模块引用（import / 调用）即命中 —— 隔离扫描的判定核心。"""
    return bool(_GAP_REF.search(text))


class TestGapModuleIsolation:
    """Task G1 第 4 点：gap 模块不许被任何打分/判定路径 import。

    差距块只许在报告装配处（app/api/v1/analysis.py）被调用。
    它一旦被 scoring/judging/anchors/alignment/vocabulary 挂上，
    分类逻辑的任何改动都会动分数 —— 那是这条断言要永久拦住的事。
    """

    _SERVICES = Path(__file__).resolve().parent.parent / "app" / "services"

    @pytest.mark.parametrize("name", [
        "scoring.py", "judging.py", "anchors.py",
        "alignment.py", "vocabulary.py",
    ])
    def test_scoring_paths_never_reference_gap_module(self, name):
        src = (self._SERVICES / name).read_text(encoding="utf-8")
        assert not _references_gap_module(src), (
            f"{name} 引用了差距模块 —— 差距块是纯展示，"
            "不许进任何打分/判定路径"
        )

    def test_isolation_scan_canary_hits_a_real_reference(self, tmp_path):
        """阴性对照（G1+G2 联合评审 MAY-FIX）：隔离扫描本身必须真能抓到引用。

        在 tmp_path 造假文件，内容带 `import gap_analysis` / `build_gaps(`，
        喂给隔离扫描用的**同一个**判定函数 ⇒ 必须命中。
        防的是「扫描正则将来被改弱 ⇒ 隔离断言永远绿 = 扫描瞎了」——
        canary 红 = 扫描已瞎，先修扫描再谈隔离。
        """
        rogue = tmp_path / "rogue_scoring.py"
        rogue.write_text(
            "import gap_analysis\n\nitems = build_gaps([])\n", encoding="utf-8"
        )
        assert _references_gap_module(rogue.read_text(encoding="utf-8")), (
            "隔离扫描抓不到真引用（import gap_analysis / build_gaps(）"
            " ⇒ 判定正则被改弱或扫描函数被改坏，隔离断言已是瞎的"
        )

    def test_only_report_assembly_imports_gap_module(self):
        """全 app 树扫一遍：引用 gap 模块的只许是差距块自己的三件套
        （定义处 / schema 形状 / 唯一调用点=报告装配）。"""
        app_dir = Path(__file__).resolve().parent.parent / "app"
        allowed = {
            Path("services") / "gap_analysis.py",      # 定义处
            Path("schemas") / "analysis.py",           # GapItem/GapBlock 形状
            Path("api") / "v1" / "analysis.py",        # 唯一调用点（报告装配）
        }
        offenders = []
        for path in app_dir.rglob("*.py"):
            rel = path.relative_to(app_dir)
            if rel in allowed:
                continue
            if _references_gap_module(path.read_text(encoding="utf-8")):
                offenders.append(str(rel))
        assert offenders == [], f"gap 模块被允许之外的地方引用了：{offenders}"


# ---------------------------------------------------------------- 五类分类


class TestCategoryUnproven:
    """核心栈缺证 —— 「简历未证明；或部分满足且命中=1（半证）」（规格 §3）。"""

    def test_unproven_is_core_gap(self):
        g = _one(state="简历未证明", score=None)
        assert g.category == "核心栈缺证"

    def test_unproven_nice_also_core_gap(self):
        g = _one(state="简历未证明", score=None, level="nice")
        assert g.category == "核心栈缺证"

    def test_half_proven_hit_one_recent(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=2025)])
        assert g.category == "核心栈缺证"

    def test_half_proven_without_time_info(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=None)])
        assert g.category == "核心栈缺证"


class TestCategoryStale:
    """时效过期 —— 「最新 end_year < now−5，或落在 3–5 年带」（规格 §3）。"""

    def test_band_3_to_5_is_stale(self):
        # now=2026：带 = [2021, 2023)
        g = _one(state="部分满足", score=2, cited_evidence=[_ev(end_year=2022)])
        assert g.category == "时效过期"

    def test_older_than_5y_is_stale(self):
        g = _one(state="部分满足", score=1, cited_evidence=[_ev(end_year=2019)])
        assert g.category == "时效过期"

    def test_stale_even_with_hit_one(self):
        """命中=1 但证据全部 5 年前 —— 锚定表的成因是 is_stale（s=1）⇒ 时效类。"""
        g = _one(state="部分满足", score=1,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=2019)])
        assert g.category == "时效过期"


class TestCategoryBystander:
    """角色旁观 —— 「命中≥2 但角色=旁观」（规格 §3）。"""

    def test_hit2_bystander_recent(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 2},
                 cited_evidence=[_ev(end_year=2025, role="旁观")])
        assert g.category == "角色旁观"

    def test_hit2_bystander_no_time_info(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 2},
                 cited_evidence=[_ev(end_year=None, role="旁观")])
        assert g.category == "角色旁观"

    def test_hit1_bystander_is_half_proven_not_bystander(self):
        """命中=1 的旁观落「半证」—— 旁观类的判据是命中≥2，规格 §3 字面。"""
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=2025, role="旁观")])
        assert g.category == "核心栈缺证"


class TestCategoryQuant:
    """缺量化（提升项）—— 「满足档 s=4」（规格 §3）。"""

    def test_satisfy_s4_is_quant_gap(self):
        g = _one(state="满足", score=4, cited_evidence=[_ev(end_year=2025)])
        assert g.category == "缺量化"

    def test_satisfy_s4_without_time_info_too(self):
        g = _one(state="满足", score=4, cited_evidence=[_ev(end_year=None)])
        assert g.category == "缺量化"


class TestCategoryYears:
    """年限门槛未达 —— 「year_verify.took_over 且 related_years < n」（规格 §3）。"""

    def test_took_over_with_short_related_years(self):
        g = _one(text="5 年以上 Java 经验", state="部分满足", score=2,
                 search_trace=_yv())
        assert g.category == "年限门槛未达"

    def test_not_taken_over_never_yields_year_category(self):
        """took_over=False（守卫退回的观测行）⇒ 不出年限类。"""
        g = _one(state="部分满足", score=2, search_trace=_yv(took_over=False))
        assert g.category != "年限门槛未达"

    def test_related_years_meeting_n_is_not_a_gap(self):
        """相关年限达标（R≥n）的满足项既无年限类、s=3 也无别的类 ⇒ 无差距。"""
        g = _one(state="满足", score=3, search_trace=_yv(related_years=5))
        assert g is None

    def test_downgraded_satisfy_prefers_year_over_quant(self):
        """满足档 s=4（年限通道降档）且 R<n ⇒ 年限类压过缺量化
        （severity 阶梯裁定：P1–P3 压 P4，规格 §4）。"""
        g = _one(state="满足", score=4, search_trace=_yv())
        assert g.category == "年限门槛未达"

    def test_r0_unproven_taken_over_yields_year_category(self):
        """R==0 接管 ⇒ 判定层给「简历未证明」；规格判据 took_over 且 R<n
        字面命中 ⇒ 年限类（ask 引导补更早经历的起止年份，仍然成立）。"""
        g = _one(text="5 年以上 Java 经验", state="简历未证明", score=None,
                 search_trace=_yv(related_years=0))
        assert g.category == "年限门槛未达"


# ---------------------------------------------------------------- 时效带


class TestTimeBands:
    """时效带三段 + 无时间不分类（规格 §3：与判定层同源同值）。"""

    def test_recent_evidence_is_not_stale(self):
        # end 2025 ≥ now−3 ⇒ recent ⇒ 不出时效类（命中=1 时落半证）
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=2025)])
        assert g.category == "核心栈缺证"

    def test_no_time_info_is_never_stale(self):
        """无时间信息不分类 —— 「不知道」≠「很久以前」（判定层同款）。"""
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(end_year=None)])
        assert g.category == "核心栈缺证"

    def test_latest_end_year_decides(self):
        """混合时间证据按**最新** end_year 分带（规格 §3「最新 end_year」）。"""
        g = _one(state="部分满足", score=2,
                 cited_evidence=[_ev(code="E01", end_year=2019),
                                 _ev(code="E02", end_year=2025)])
        assert g.category != "时效过期"


# ---------------------------------------------------------------- 排除与空


class TestExclusions:
    """排除规则（规格 §2）：gate_state 非空、满足且 s=5。"""

    @pytest.mark.parametrize("gate", ["通过", "不通过", "未提及"])
    def test_gate_items_are_excluded(self, gate):
        """门槛项已在门槛块展示，差距块不重复（规格决策记录 #3）。"""
        assert _one(state="简历未证明", score=None, gate_state=gate) is None

    def test_full_score_is_excluded(self):
        assert _one(state="满足", score=5) is None

    def test_satisfied_s3_has_no_gap(self):
        """满足 s=3（参与+近期）不落五类判据的任何一格 ⇒ 无差距项。"""
        assert _one(state="满足", score=3) is None

    def test_hit_zero_partial_stays_out(self):
        """部分满足 s=1 命中=0 —— 规格五类判据里没有这一格（§3 字面）⇒ 不出项。"""
        g = _one(state="部分满足", score=1,
                 search_trace={"hit_signal_count": 0},
                 cited_evidence=[_ev(end_year=2025)])
        assert g is None

    def test_empty_input(self):
        block = build_gaps([], now_year=NOW)
        assert block.items == []
        assert block.hidden_count == 0


# ---------------------------------------------------------------- severity 阶梯


class TestSeverityByLevel:
    """规格 §4 表逐行：P1<P2<P3<P4。"""

    @pytest.mark.parametrize("level,expected", [
        ("must", "P1"), ("core", "P2"), ("nice", "P3"), ("plus", "P3"),
    ])
    def test_unproven_ladder(self, level, expected):
        """plus（加分项）与 nice 同级（2026-12-14 G3 走查裁定——不得按 core 折叠抬急）。"""
        g = _one(level=level, state="简历未证明", score=None)
        assert g.severity == expected

    @pytest.mark.parametrize("level,expected", [
        ("must", "P1"), ("core", "P2"), ("nice", "P3"), ("plus", "P3"),
    ])
    def test_year_category_shares_the_unproven_ladder(self, level, expected):
        """「年限门槛未达按其级别走与核心栈缺证相同的级，不单独抬急」（§4）。"""
        g = _one(level=level, state="部分满足", score=2, search_trace=_yv())
        assert g.severity == expected

    @pytest.mark.parametrize("level,expected", [
        ("must", "P2"), ("core", "P3"), ("nice", "P3"), ("plus", "P3"),
    ])
    def test_partial_family_ladder(self, level, expected):
        """时效/半证/旁观一族：must P2、core P3、nice P3。"""
        g = _one(level=level, state="部分满足", score=1,
                 cited_evidence=[_ev(end_year=2019)])
        assert g.severity == expected

    @pytest.mark.parametrize("level", ["must", "core", "nice"])
    def test_quant_is_always_p4(self, level):
        """「缺量化（提升项，任何级别）」—— P4 不随级别走（§4）。"""
        g = _one(level=level, state="满足", score=4)
        assert g.severity == "P4"


# ---------------------------------------------------------------- 排序


class TestOrdering:
    """排序键 (severity, −weight, req_code)（规格 §4）。"""

    def test_p1_to_p4_order(self):
        items = [
            _j(req_code="R04", level="core", weight=0.10,
               state="满足", score=4),                            # P4
            _j(req_code="R03", level="nice", weight=0.10,
               state="简历未证明", score=None),                   # P3
            _j(req_code="R02", level="core", weight=0.10,
               state="简历未证明", score=None),                   # P2
            _j(req_code="R01", level="must", weight=0.10,
               state="简历未证明", score=None),                   # P1
        ]
        block = build_gaps(items, now_year=NOW)
        assert [g.req_code for g in block.items] == ["R01", "R02", "R03", "R04"]

    def test_same_severity_orders_by_weight_desc(self):
        items = [
            _j(req_code="R02", level="core", weight=0.05,
               state="简历未证明", score=None),
            _j(req_code="R01", level="core", weight=0.30,
               state="简历未证明", score=None),
        ]
        block = build_gaps(items, now_year=NOW)
        assert [g.req_code for g in block.items] == ["R01", "R02"]

    def test_full_tie_orders_by_req_code(self):
        items = [
            _j(req_code="R02", level="core", weight=0.10,
               state="简历未证明", score=None),
            _j(req_code="R01", level="core", weight=0.10,
               state="简历未证明", score=None),
        ]
        block = build_gaps(items, now_year=NOW)
        assert [g.req_code for g in block.items] == ["R01", "R02"]


# ---------------------------------------------------------------- 展示与折叠


class TestHiddenCount:
    """前 3 条卡片，其余进折叠面板（规格 §4「最该补的三条」）。"""

    def _n(self, k):
        return [_j(req_code=f"R{i:02d}", level="core", weight=0.10,
                   state="简历未证明", score=None) for i in range(1, k + 1)]

    def test_five_items_show_three_hide_two(self):
        block = build_gaps(self._n(5), now_year=NOW)
        assert len(block.items) == 5
        assert block.hidden_count == 2

    def test_exactly_three_hides_none(self):
        block = build_gaps(self._n(3), now_year=NOW)
        assert block.hidden_count == 0

    def test_two_items_hide_none(self):
        block = build_gaps(self._n(2), now_year=NOW)
        assert block.hidden_count == 0

    def test_visible_three_are_the_sorted_top(self):
        items = self._n(5)
        items[3].level = "must"   # R04 → P1，该进前三
        items[4].level = "must"   # R05 → P1，该进前三
        block = build_gaps(items, now_year=NOW)
        assert [g.req_code for g in block.items[:3]] == ["R04", "R05", "R01"]
        assert block.hidden_count == 2


# ---------------------------------------------------------------- 反问句


class TestAskTemplates:
    """反问模板：含 text/n/end_year、一律条件句（规格 §3 模板 + §5 红线）。"""

    def test_unproven_ask_carries_text_and_is_conditional(self):
        g = _one(state="简历未证明", score=None, text="熟悉 K8s 编排")
        assert "熟悉 K8s 编排" in g.ask
        assert "如果" in g.ask

    def test_stale_ask_carries_end_year_and_is_conditional(self):
        g = _one(state="部分满足", score=1, cited_evidence=[_ev(end_year=2019)])
        assert "2019" in g.ask
        assert "如果" in g.ask

    def test_year_ask_carries_n_and_related_years(self):
        g = _one(text="5 年以上 Java 经验", state="部分满足", score=2,
                 search_trace=_yv(n=5, related_years=3))
        assert "5" in g.ask
        assert "3" in g.ask
        assert ("如有" in g.ask or "如果" in g.ask)

    def test_quant_ask_is_conditional(self):
        g = _one(state="满足", score=4)
        assert ("若" in g.ask or "如果" in g.ask)
        assert "量化" in g.ask

    def test_bystander_ask_is_conditional_and_names_the_source(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 2},
                 cited_evidence=[_ev(end_year=2025, role="旁观",
                                     source="项目经验")])
        assert "如果" in g.ask
        assert "项目经验" in g.ask

    def test_asks_are_conditional_and_never_assert_user_facts(self):
        """反问句红线（规格 §5）：一律「如果有…请补」，不得断言用户有什么。"""
        block = build_gaps([
            _j(req_code="R01", state="简历未证明", score=None),
            _j(req_code="R02", state="部分满足", score=1,
               cited_evidence=[_ev(end_year=2019)]),
            _j(req_code="R03", state="部分满足", score=2,
               search_trace={"hit_signal_count": 2},
               cited_evidence=[_ev(end_year=2025, role="旁观")]),
            _j(req_code="R04", state="满足", score=4),
            _j(req_code="R05", text="5 年以上经验", state="部分满足", score=2,
               search_trace=_yv()),
        ], now_year=NOW)
        assert len(block.items) == 5
        for g in block.items:
            assert any(w in g.ask for w in ("如果", "若有", "如有")), g.ask
            # 断言用户具备某能力的句式不许出现
            assert not re.search(r"你(已经|确实|曾)?(具备|掌握|精通|拥有)", g.ask)


# ---------------------------------------------------------------- 字段形状


class TestGapItemShape:
    """GapItem/GapBlock 字段（规格 §5 字段名不许改）。"""

    def test_hint_carries_ev_codes(self):
        g = _one(state="部分满足", score=2,
                 search_trace={"hit_signal_count": 1},
                 cited_evidence=[_ev(code="E03", end_year=2025)])
        assert g.evidence_hint == ["E03"]

    def test_stale_hint_is_ev_codes_only_year_in_ask(self):
        """evidence_hint 恒为 ev_code 列表（2026-12-14 联合评审 MUST-FIX 1：
        收敛单一形状，前端按可点引用渲染）；时效年份由 ask 文案承载。"""
        g = _one(state="部分满足", score=1,
                 cited_evidence=[_ev(code="E02", end_year=2019)])
        assert g.evidence_hint == ["E02"]
        assert "2019" in g.ask

    def test_item_carries_weight_and_text(self):
        g = _one(state="简历未证明", score=None, weight=0.25, text="熟悉 K8s")
        assert g.weight == 0.25
        assert g.text == "熟悉 K8s"
        assert g.req_code == "R01"

    def test_gaps_field_defaults_to_none_for_old_snapshots(self):
        """旧快照兼容：ReportResponse.gaps 默认 None（Task G1 第 1 点）。"""
        r = ReportResponse(report_id=1, job_id=2, status="完成")
        assert r.gaps is None

    def test_gap_block_roundtrip(self):
        b = GapBlock(items=[GapItem(
            req_code="R01", category="核心栈缺证", severity="P1",
            text="t", ask="a", evidence_hint=["E01"], weight=0.1,
        )], hidden_count=0)
        assert b.items[0].req_code == "R01"
        assert b.hidden_count == 0

    def test_default_now_year_matches_the_judging_layer(self):
        """锚年与判定层同源同值（2026），不取 datetime.now()。"""
        assert DEFAULT_NOW_YEAR == 2026


# ---------------------------------------------------------------- 旧 shape 兼容


class TestLegacyShapeRows:
    """历史快照（旧 shape 判定行）也能算 —— 不崩、不出年限类（规格 §7）。"""

    def test_minimal_row_does_not_crash(self):
        row = SimpleNamespace(req_code="R01", text="熟悉 Java", level="core",
                              weight=0.1, state="简历未证明", score=None)
        block = build_gaps([row])
        assert block.items[0].category == "核心栈缺证"

    def test_row_without_year_verify_key_has_no_year_category(self):
        row = SimpleNamespace(req_code="R01", text="5 年以上 Java", level="must",
                              weight=0.2, state="部分满足", score=2,
                              cited_evidence=[], search_trace={"query": "x"})
        block = build_gaps([row])
        assert all(g.category != "年限门槛未达" for g in block.items)

    def test_row_with_malformed_trace_does_not_crash(self):
        row = SimpleNamespace(req_code="R01", text="熟悉 Java", level="core",
                              weight=0.1, state="部分满足", score=2,
                              cited_evidence=[], search_trace="not-a-dict")
        block = build_gaps([row])
        assert block.items[0].category == "核心栈缺证"

    def test_bystander_s1_without_hit_key_yields_nothing(self):
        """折回口径（2026-12-14 联合评审 MUST-FIX 2）：无 hit 键时
        (旁观, s=1) 的真成因是命中=0（其余 s=1 成因都要求带旧日期证据，
        早被时效类截走）⇒「命中=0 不出项」⇒ 不许翻转成「角色旁观」——
        同一行有无轨迹键结论必须一致。"""
        g = _one(state="部分满足", score=1,
                 cited_evidence=[_ev(code="E01")],  # 无时间信息 ⇒ 不落时效类
                 search_trace={"query": "x"})  # 无 hit_signal_count 键
        assert g is None

    def test_bystander_s2_without_hit_key_still_bystander(self):
        """对照：无 hit 键的 (旁观, s=2) 保持「角色旁观」（锚定表 s=2 旁观支）。"""
        g = _one(state="部分满足", score=2,
                 cited_evidence=[_ev(code="E01", role="旁观")],
                 search_trace={"query": "x"})
        assert g is not None
        assert g.category == "角色旁观"


# ---------------------------------------------------------------- 报告装配接线


class TestReportAssemblyWiring:
    """build_report_response 在 highlights 之后调 build_gaps 挂 gaps=。

    零新增查询、零模型调用 —— 输入就是装配时内存里的 judgement_items。
    """

    def _build(self, judgement):
        report = SimpleNamespace(
            id=1, score=50.0, coverage=0.9, band=None, stability=None,
            high_cost=0, degraded=0, notes=[], stage_timings={},
        )
        req = SimpleNamespace(
            id=1, req_code="R01", text="熟悉 Java 开发", level="core",
            weight=0.1, gate_rule=None, conflict=0,
            source_span={"start": 0, "end": 8, "quote": "熟悉 Java 开发"},
        )
        from app.api.v1.analysis import build_report_response
        return build_report_response(report, [req], [judgement], [], 42)

    def _judgement(self, **kw):
        base = dict(id=11, requirement_id=1, state="满足", score=5,
                    cited_ev=[], reason=None, missing=None,
                    search_trace=None, gate_state=None, gate_reason=None)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_gaps_attached_when_a_gap_exists(self):
        j = self._judgement(state="简历未证明", score=None)
        r = self._build(j)
        assert r.gaps is not None
        assert len(r.gaps.items) == 1
        assert r.gaps.items[0].category == "核心栈缺证"

    def test_all_satisfied_report_has_empty_gap_items(self):
        """全部满足 ⇒ items=[] ⇒ 前端整块不渲染（规格 §6）。"""
        r = self._build(self._judgement())
        assert r.gaps is not None
        assert r.gaps.items == []

    def test_gate_items_do_not_leak_into_gaps(self):
        req_gate = SimpleNamespace(
            id=2, req_code="R02", text="本科及以上学历", level="must",
            weight=0.2, gate_rule={"bypassable": False}, conflict=0,
            source_span={"start": 0, "end": 6, "quote": "本科及以上"},
        )
        j = self._judgement(requirement_id=2, state="简历未证明", score=None,
                            gate_state="未提及")
        report = SimpleNamespace(
            id=1, score=50.0, coverage=0.9, band=None, stability=None,
            high_cost=0, degraded=0, notes=[], stage_timings={},
        )
        from app.api.v1.analysis import build_report_response
        r = build_report_response(report, [req_gate], [j], [], 42)
        assert r.gaps is not None
        assert r.gaps.items == []
