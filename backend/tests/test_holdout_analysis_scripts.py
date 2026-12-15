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
