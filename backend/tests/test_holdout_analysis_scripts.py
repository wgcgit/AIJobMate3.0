# -*- coding: utf-8 -*-
"""留出集 · 只读分析脚本的回归护栏 ✓✓

锁住三件「已经查清、以后不许悄悄变」的事 ✓✓：

1. **「不匹配」档对出分组不可达** ⇒ 「不匹配边界」= 护栏精度（§6.1）✓✓
2. **护栏越紧 ⇒ 层 B 召回单调升、误升档单调降**，且层 A 排序指标不动（§5）✓✓
3. **档位线乐观上界也过不了全部判据** ⇒ 「重拟线」救不了（§7）✓✓

⚠️ 本文件只跑**只读**脚本；断言用的是仓库里**已提交的分析产物** ⇒ 快且稳 ✓✓
"""

import hashlib
import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
EXP = os.path.join(BACKEND, "exp")
sys.path.insert(0, EXP)

import holdout_bandline_oracle as O  # noqa: E402
import scale_recal_experiment as SRE  # noqa: E402
import holdout_eval as H  # noqa: E402
import holdout_misband_attribution as MA  # noqa: E402

FREEZE = os.path.join(EXP, "holdout", "holdout81_product_scores_final.json")
PROXY = os.path.join(EXP, "labels", "holdout81_llmproxy.json")
SWEEP = os.path.join(EXP, "holdout", "holdout81_floor_sensitivity.json")
ORACLE = os.path.join(EXP, "holdout", "holdout81_bandline_oracle.json")


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _sha(path):
    h = hashlib.sha256()
    with io.open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


@pytest.fixture(scope="module")
def frozen():
    return _load(FREEZE)


@pytest.fixture(scope="module")
def labels():
    return H.load_labels(PROXY)


# ---------------------------------------------------------------- 1. 不匹配不可达
def test_band_unreachable_under_current_lines(frozen):
    """**「不匹配」档只能由护栏产生** ⇒ 过了护栏至少是「一般」✓✓

    这是 §6.1 的机制根 ⇒ 一旦被破坏，§5/§6 的全部读数要重算 ⇒ 必须锁住 ✓✓
    """
    thr = frozen["定稿格"]["档位线"]
    low = [r["name"] for r in frozen["产品侧"]
           if r.get("定稿分") is not None
           and (r.get("定稿覆盖度") or 0) >= 0.40
           and r["定稿分"] < thr["一般"]]
    assert low == [], f"出现了低于「一般」线的出分组 ⇒ 不匹配档可达了：{low}"


def test_current_general_line_is_low(frozen):
    """现行「一般」线明显低于最优线（§7.1 读数 3）⇒ 过度升档的根因 ✓✓"""
    thr = frozen["定稿格"]["档位线"]
    assert thr["一般"] < 15.0, "现行一般线不再「低到人人≥一般」⇒ 结论要重算"
    assert thr["优秀"] > thr["良好"] > thr["一般"] > 0


# ---------------------------------------------------------------- 2. 护栏扫描性质
def test_floor_sweep_monotonic():
    """**层 B 召回随护栏单调升、误升档单调降；层 A 排序指标不动** ✓✓"""
    if not os.path.exists(SWEEP):
        pytest.skip("护栏扫描产物未生成")
    sw = _load(SWEEP)["各护栏_定稿线"]
    ks = sorted(sw, key=float)
    rec = [sw[k]["层B_不匹配召回"] for k in ks]
    up = [sw[k]["层B_误升档数"] for k in ks]
    for a, b in zip(rec, rec[1:]):
        assert a <= b, f"层 B 召回随护栏升高反而下降：{rec}"
    for a, b in zip(up, up[1:]):
        assert a >= b, f"层 B 误升档随护栏升高反而上升：{up}"
    rea = {sw[k]["层A_重排一致率"] for k in ks}
    assert len(rea) == 1, f"层 A 重排指标随护栏变了（应不动）：{rea}"


def test_floor_sweep_has_reference_side():
    """扫描必须**两侧都给**（定稿线 + 现制回校线）⇒ 缺一侧就没法比 ✓✓"""
    if not os.path.exists(SWEEP):
        pytest.skip("护栏扫描产物未生成")
    sw = _load(SWEEP)
    assert "各护栏_定稿线" in sw and "各护栏_现制回校线" in sw
    assert set(sw["各护栏_定稿线"]) == set(sw["各护栏_现制回校线"])


# ---------------------------------------------------------------- 3. 乐观上界
def test_oracle_artifact_never_passes_all_criteria():
    """**线拟到最优也过不了全部判据** ⇒ 「重拟线」救不了 ⇒ §7 的结论要锁住 ✓✓"""
    if not os.path.exists(ORACLE):
        pytest.skip("乐观上界产物未生成")
    oc = _load(ORACLE)
    assert "⛔" in json.dumps(oc, ensure_ascii=False), "产物里必须有「不可上线」的显式标注"
    for k, v in oc["各护栏"].items():
        assert v["最优读数"]["过判据数"] < 7, (
            f"护栏 {k} 下竟然有能过全部 7 条判据的线 ⇒ §7 结论要重算")
        m = v["最优读数"]
        assert m["层A_整体一致率"] < 0.75, f"护栏 {k} 层 A 一致率上限 ≥0.75 ⇒ 结论要重算"
        assert m["非兜底子集一致率"] < 0.70, f"护栏 {k} 非兜底上限 ≥0.70 ⇒ 结论要重算"


def test_oracle_is_readonly(frozen, labels):
    """跑 oracle **不许改任何输入**（冻结件/标签）✓✓ —— 只读纪律的可执行版 ✓✓"""
    before = (_sha(FREEZE), _sha(PROXY))
    prod = {r["name"]: r for r in frozen["产品侧"]}
    res = O.oracle(prod, labels, 0.40, max_cand=10)
    assert (_sha(FREEZE), _sha(PROXY)) == before, "oracle 改了输入文件 ⇒ 只读纪律被破"
    assert res["最优读数"]["过判据数"] <= 7
    thr = res["最优线"]
    assert thr["优秀"] > thr["良好"] > thr["一般"] >= 0


def test_oracle_lines_are_monotone_and_ordered(frozen, labels):
    """oracle 给的线必须**严格递减**（优秀 > 良好 > 一般）✓✓"""
    prod = {r["name"]: r for r in frozen["产品侧"]}
    thr = O.oracle(prod, labels, 0.60, max_cand=8)["最优线"]
    assert thr["优秀"] > thr["良好"] > thr["一般"] >= 0


# ---------------------------------------------------------------- 4. 归因脚本的对账闸
def _tiny_rows(weight=0.5, score=5, state="满足", level="must"):
    """造一组能过对账的最小逐要求行 ✓✓"""
    return [{"组": "留出_01", "req_code": "R01", "text": "熟练掌握 Java",
             "state": state, "score": score, "level": level, "weight": weight,
             "is_gate": False, "gate_state": None, "tag_name": "Java程序开发",
             "挂靠方式": "name", "挂靠依据": "java程序", "挂靠说明": "",
             "检索用词": "java"}]


def _tiny_freeze(tmp_path, s_value, c_value, band="优秀"):
    """造一份冻结件：分数/覆盖度由 rows 决定 ⇒ 对账能过 ✓✓"""
    rows = _tiny_rows()
    s, c = SRE.recompute(rows, MA.FINAL_SPEC)
    payload = {"定稿格": {"档位线": {"优秀": 0.0, "良好": 0.0, "一般": 0.0, "不匹配": 0.0}},
               "产品侧": [{"name": "留出_01",
                           "定稿分": s_value if s_value is not None else s,
                           "定稿覆盖度": c_value if c_value is not None else c,
                           "定稿档(定稿线)": band}]}
    path = tmp_path / "freeze.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return str(path), s, c


def _tiny_labels(tmp_path, band):
    payload = {"labels": [{"name": "留出_01", "band": band,
                           "把握": "高", "见过产品分": False}]}
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_attribution_reconciles_and_flags_mismatch(tmp_path):
    """**对账闸**：重算与冻结件不一致 ⇒ **硬停**，不出结论 ✓✓"""
    reqs = tmp_path / "reqs.json"
    reqs.write_text(json.dumps(_tiny_rows(), ensure_ascii=False), encoding="utf-8")
    freeze, s, c = _tiny_freeze(tmp_path, None, None)
    labels = _tiny_labels(tmp_path, "优秀")
    res = MA.analyze(str(reqs), labels, freeze)
    assert res["对账"]["不一致组数"] == 0
    assert res["逐组"][0]["产品档"] == "优秀"

    bad_freeze, _, _ = _tiny_freeze(tmp_path, s + 1.0, c)
    with pytest.raises(SystemExit):
        MA.analyze(str(reqs), labels, bad_freeze)


def test_attribution_ignores_out_of_set_groups(tmp_path):
    """重放产物里**集外组**（扩样时带进来的）必须被忽略，而不是报错 ✓✓"""
    rows = _tiny_rows() + [dict(_tiny_rows()[0], 组="E04")]
    reqs = tmp_path / "reqs.json"
    reqs.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    freeze, _, _ = _tiny_freeze(tmp_path, None, None)
    labels = _tiny_labels(tmp_path, "优秀")
    res = MA.analyze(str(reqs), labels, freeze)
    assert res["对账"]["忽略的集外组数"] == 1
    assert len(res["逐组"]) == 1


def test_attribution_classifies_line_fixable_vs_interleaved(tmp_path):
    """「线可修 vs 真交错」必须给出分类，且标签一致时归「一致」✓✓"""
    rows = _tiny_rows()
    reqs = tmp_path / "reqs.json"
    reqs.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    freeze, _, _ = _tiny_freeze(tmp_path, None, None)
    labels = _tiny_labels(tmp_path, "优秀")
    res = MA.analyze(str(reqs), labels, freeze)
    g = res["逐组"][0]
    assert g["归类"] in ("一致", "线可修", "真交错")
    assert g["错档方向"] == "一致"


# ---------------------------------------------------------------- 5. 抽证规则模拟（靶子 A）✓✓
#
# 锁住**三条已经查清、以后不许悄悄变**的结论 ✓✓：
#   ① **基线必须与冻结件逐位对账相同**（模拟同格口径）✓✓
#   ② **挂靠侧规则天花板很低**（R1 只把错档压 3 组）⇒ 修法必须走证据侧 ✓✓
#   ③ **族先验类规则是净害**（假升降、假杀涨）⇒ 不做 ✓✓

SIM = os.path.join(EXP, "holdout", "holdout81_evidence_check_sim.json")
BIND = os.path.join(EXP, "packs", "抽证绑定候选清单_v0.json")
BLIND = os.path.join(EXP, "labels", "holdout81_blind.json")


def _sim():
    if not os.path.exists(SIM):
        pytest.skip("抽证规则模拟产物未生成")
    return _load(SIM)


def test_evidence_sim_baseline_matches_freeze():
    """**基线必须与冻结件一致** ⇒ 否则模拟是另一格口径 ⇒ 全部读数作废 ✓✓"""
    sim = _sim()
    assert sim["基线指标"]["全体"]["组数"] == 81
    assert sim["基线指标"]["全体"]["一致率"] == pytest.approx(0.6296, abs=1e-4)
    assert sim["基线指标"]["全体"]["假升"] == 26
    assert sim["基线指标"]["全体"]["假杀"] == 4


def test_evidence_sim_anchor_side_rules_have_low_ceiling():
    """**挂靠侧规则天花板 ≤ 3 组** ⇒ 修法必须走证据侧（设计稿 §2 读数 1）✓✓"""
    sim = _sim()
    base = sim["基线指标"]["全体"]
    base_err = base["假升"] + base["假杀"]
    r1 = sim["规则模拟"]["R1"]["指标"]["全体"]
    assert base_err - (r1["假升"] + r1["假杀"]) <= 3, "R1 的收益超过 3 组 ⇒ 设计稿的天花板读数要改"
    # 每条规则都**不许**让错档变多 ✓✓
    for rule, res in sim["规则模拟"].items():
        m = res["指标"]["全体"]
        assert m["假升"] + m["假杀"] <= base_err + 3, f"{rule} 让错档明显变多：{m}"


def test_evidence_sim_family_rule_is_net_harm():
    """**族先验类规则（R3）是净害**：假升降但假杀涨 ⇒ 不做 ✓✓"""
    sim = _sim()
    base = sim["基线指标"]["全体"]
    r3 = sim["规则模拟"]["R3"]["指标"]["全体"]
    assert r3["假升"] < base["假升"], "R3 没降假升 ⇒ 「族先验是净害」的结论要重核"
    assert r3["假杀"] > base["假杀"] + 4, "R3 没显著涨假杀 ⇒ 「族先验是净害」的结论要重核"


def test_binding_candidates_are_self_consistent():
    """候选清单必须**自洽**（统计 = 列表实况）⇒ 不许手改出漂移 ✓✓"""
    if not os.path.exists(BIND):
        pytest.skip("绑定候选清单未生成")
    d = _load(BIND)
    items = d["要求清单"]
    assert d["统计"]["归并后要求条数"] == len(items)
    assert d["统计"]["含门槛行的要求条数"] == sum(1 for m in items if m["含门槛行"])
    assert all(m["出现次数"] >= 1 for m in items)
    # 每条都要能指出问题（泛词挂靠 或 错域挂靠）✓✓
    assert all(m["泛词name挂靠"] or m["错域挂靠"] for m in items)


def test_binding_candidates_are_draft_only():
    """候选清单**不许自动生效** ⇒ 「圈定」栏必须还是空的 ✓✓"""
    if not os.path.exists(BIND):
        pytest.skip("绑定候选清单未生成")
    d = _load(BIND)
    assert all((m.get("圈定") or "") == "" for m in d["要求清单"]), "候选清单被圈定了 ⇒ 要走实跑验证再入表"


def test_binding_candidates_carry_gate_rows():
    """**门槛项必须在清单里** ⇒ 门槛失守 = 「不匹配」档发不出来 ✓✓"""
    if not os.path.exists(BIND):
        pytest.skip("绑定候选清单未生成")
    d = _load(BIND)
    gates = [m for m in d["要求清单"] if m["含门槛行"]]
    assert gates, "清单里没有门槛项 ⇒ 靶子 A 的门槛失守没被覆盖"
    assert all(m["层级集合"] and "must" in m["层级集合"] for m in gates)
