# -*- coding: utf-8 -*-
"""抽证绑定 x1 · **七条预登记口径的逐条裁决**（只读）✓✓

## 它回答什么 ✓✓

「`docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md` §1 预先写死的 7 条验收口径，
x1 开了之后**逐条过没过**」⇒ **裁决不许事后改口径** ✓✓

## 为什么有两个 population 口径（层 A/B/C）✓✓

判据里的层 A/B/C 是**按各臂自己的覆盖度**划的 ⇒ 覆盖度变了 ⇒ 层就变了 ⇒
**分母跟着变** ⇒ 「层 B 误升档 10 → 11」这种读数可能是**层迁移**而不是**新增错误** ✓✓

⇒ ⇒ **两个口径都报** ✓✓：
* **臂内层**（各臂自己的层）= 判据本来的读法（`holdout_eval.py` 口径）；
* **固定 population**（用基线臂的层划分锁住分母）= 「同一批组、同一层，换个判定前后比」
  ⇒ **这才是「新绑定有没有制造新的假升/假杀」的干净问题** ✓✓

## 口径纪律 ✓✓

* **判据文本一字不改**（7 条直接抄 §1）✓✓；
* **不改判据、不改档位线、不改护栏、不改标签** ✓✓；
* **假升/假杀/真伤全都要报**（不许只报好看的那半边）✓✓；
* **空口径要显式标「没测到」**（样本里没这一类 ⇒ 不是「过了」，是**没测到**）✓✓。

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/ab_binding_criteria.py \
  --holdout-off "<绝对路径>/off_holdout/aijm_caliber_reqs.json" \
  --holdout-on  "<绝对路径>/on_holdout/aijm_caliber_reqs.json" \
  --anchor-off  "<绝对路径>/off_anchor/aijm_caliber_reqs.json" \
  --anchor-on   "<绝对路径>/on_anchor/aijm_caliber_reqs.json" \
  --arm-label x1 --binding-flag "a1+a2r+t+q+a5+a6+x1" \
  --out exp/holdout/ab_binding_criteria.json
```

⚠️ **`--arm-label` / `--binding-flag` 是必填的纪律项** ✓✓ ——
历史产物把「开臂」那个键**一律写死成「x1」** ⇒ `..._x2.json` / `..._x3.json` 光看文件分不出是哪条臂 ⚠️
⇒ 现在产物**自报是哪条臂 + 哪面旗** ⇒ 不会再有同样的缺口 ✓✓
（老产物不事后回填 ⇒ 用 `exp/holdout/ab_binding_criteria_manifest.json` 这份旁注查 ✓✓）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import holdout_eval as H  # noqa: E402
from scale_recal_experiment import load_group_rows, recompute  # noqa: E402

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}

#: **开臂的键名**（产物里「基线」旁边那个键）✓✓
#: ⚠️ 历史产物一律写死成「x1」⇒ **三件产物光看文件分不出 x1/x2/x3** ⇒
#: ⚠️ 现在由 `--arm-label` 传入 ⇒ **新产物自报是哪条臂** ✓✓
#: （老产物用 `exp/holdout/ab_binding_criteria_manifest.json` 这份旁注查）
_ARM = {"key": "x1"}

#: **定稿格**（判定层六件 · γ=0 · 现制贡献曲线）✓✓ —— 与 `ab_binding_compare.py` 同款
FINAL_SPEC = {
    "name": "定稿格（六件 · γ=0 · 现制贡献曲线）",
    "k1": 1.0, "k2": 1.0, "wmode": "linear",
    "c4": 0.75, "c3": 0.50, "c2": 0.25, "c1": 0.00,
    "s1_excl": False, "gamma": 0.0,
}

#: **定稿档位线**（`app/core/band_lines.py::PAIRED_BAND_LINES['coverage_product']`）✓✓
THR = {"优秀": 35.818182, "良好": 26.520637, "一般": 9.029742, "不匹配": 0.0}
COVERAGE_FLOOR = 0.40


def _abs(p: str) -> str:
    return p if os.path.isabs(p) else os.path.join(BACKEND, p)


def band_of(s: Optional[float], c: float) -> str:
    """**对外口径**（带护栏 0.40）✓✓ —— 与 `holdout_eval` 的「对外」读数同款"""
    if s is None or c < COVERAGE_FLOOR:
        return "不匹配"
    return matrix_band_of(s)


def anchor_matrix_by_line(scored: Dict[str, Dict[str, Any]],
                           labels: Dict[str, Any],
                           lines: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """**锚定集矩阵一致率 · 三口径**（线精度敏感）✓✓

    ⚠️ **登记线只有四位小数**（`app/core/band_lines.py`）⇒ 落在边界上的组会翻
    ⇒ ⇒ 同一份数据在不同线精度下 = 0.88 / 0.90 / 0.92 ✓✓
    ⇒ ⇒ **两臂相同 ⇒ 对 A/B 裁决无影响**，但引用数字时必须说清是哪个口径 ✓✓
    """
    out: Dict[str, Any] = {}
    for tag, thr in lines.items():
        hit = 0
        n = 0
        for name, sc in scored.items():
            lb = _lb(name, labels)
            if lb is None or sc["S"] is None:
                continue
            n += 1
            if BAND_LEVEL.get(matrix_band_of(sc["S"], thr), -1) == lb:
                hit += 1
        out[tag] = {"组数": n, "一致": hit,
                    "一致率": (hit / n) if n else None}
    return out


def matrix_band_of(s: Optional[float],
                   thr: Optional[Dict[str, float]] = None) -> str:
    """**矩阵口径**（**不带护栏**）✓✓ —— 与 `fcard_combo_matrix` 的「矩阵」读数同款

    ⚠️ 矩阵 = 产品内部档（无覆盖度护栏）⇒ 对外 = 矩阵 + 护栏 ⇒
    **两套读数不可混用** ✓✓（判据里的「矩阵一致率」= 这一套）
    """
    t = thr or THR
    if s is None:
        return "不匹配"
    if s >= t["优秀"]:
        return "优秀"
    if s >= t["良好"]:
        return "良好"
    if s >= t["一般"]:
        return "一般"
    return "不匹配"


def layer_of(c: float) -> str:
    return "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")


def score_rows(reqs_path: str) -> Dict[str, Dict[str, Any]]:
    groups = load_group_rows(reqs_path)
    out: Dict[str, Dict[str, Any]] = {}
    for name, rows in groups.items():
        s, c = recompute(rows, FINAL_SPEC)
        out[name] = {"S": s, "C": c, "band": band_of(s, c),
                     "矩阵档": matrix_band_of(s), "层": layer_of(c)}
    return out


def _lb(name: str, labels: Dict[str, Any]) -> Optional[int]:
    lab = labels.get(name)
    if not lab or not lab.get("band"):
        return None
    return BAND_LEVEL.get(lab["band"])


def reordering(scored: Dict[str, Dict[str, Any]], labels: Dict[str, Any],
               names: List[str]) -> Dict[str, Any]:
    """**层内重排一致率**（复用 `holdout_eval._reordering` 同款口径）✓✓"""
    names = [n for n in names if _lb(n, labels) is not None
             and scored.get(n, {}).get("S") is not None]
    xs = [scored[n]["S"] for n in names]
    ys = [_lb(n, labels) for n in names]
    r = H._reordering(xs, ys)
    return {"组数": len(names), "可比对数": r.get("可比对数"),
            "重排一致率": r.get("重排一致率"),
            "重排一致率_原始": r.get("重排一致率_原始"),
            "并列对数": r.get("产品并列对数")}


def arm_metrics(scored: Dict[str, Dict[str, Any]],
                labels: Dict[str, Any]) -> Dict[str, Any]:
    """一组分数 ⇒ 一致/假升/假杀/误升档/不匹配召回（**臂内层**口径）✓✓"""
    per: Dict[str, Dict[str, Any]] = {
        lay: {"组数": 0, "一致": 0, "假升": 0, "假杀": 0,
              "误升档": 0, "人工不匹配": 0, "不匹配召回": 0}
        for lay in ("A", "B", "C")
    }
    tot = {"组数": 0, "一致": 0, "假升": 0, "假杀": 0,
           "误升档": 0, "人工不匹配": 0, "不匹配召回": 0}
    for name, sc in scored.items():
        lb = _lb(name, labels)
        if lb is None:
            continue
        lay = sc["层"]
        d = BAND_LEVEL[sc["band"]] - lb
        for m in (per[lay], tot):
            m["组数"] += 1
            if d == 0:
                m["一致"] += 1
            elif d > 0:
                m["假升"] += 1
            else:
                m["假杀"] += 1
            if lb == 0:
                m["人工不匹配"] += 1
                if sc["band"] == "不匹配":
                    m["不匹配召回"] += 1
                else:
                    m["误升档"] += 1
    for m in list(per.values()) + [tot]:
        m["一致率"] = (m["一致"] / m["组数"]) if m["组数"] else None
        m["不匹配召回率"] = (m["不匹配召回"] / m["人工不匹配"]) if m["人工不匹配"] else None
    # ---- **矩阵口径**（无护栏）⇒ 判据里的「矩阵一致率」用的就是这一套 ✓✓
    mx = {"组数": 0, "一致": 0, "假升": 0, "假杀": 0}
    for name, sc in scored.items():
        lb = _lb(name, labels)
        if lb is None:
            continue
        d = BAND_LEVEL[sc["矩阵档"]] - lb
        mx["组数"] += 1
        if d == 0:
            mx["一致"] += 1
        elif d > 0:
            mx["假升"] += 1
        else:
            mx["假杀"] += 1
    mx["一致率"] = (mx["一致"] / mx["组数"]) if mx["组数"] else None
    return {"全体": tot, "分层": per, "矩阵口径": mx}


def fixed_population(off: Dict[str, Any], on: Dict[str, Any],
                     labels: Dict[str, Any]) -> Dict[str, Any]:
    """**固定 population**（锁死基线臂的层划分）⇒ 同一批组、换判定前后比 ✓✓"""
    out: Dict[str, Any] = {}
    for lay in ("A", "B", "C"):
        names = [n for n in off if off[n]["层"] == lay and _lb(n, labels) is not None]
        rec: Dict[str, Any] = {"组数": len(names)}
        for tag, sc in (("基线", off), (_ARM["key"], on)):
            cnt = {"一致": 0, "假升": 0, "假杀": 0,
                   "误升档": 0, "人工不匹配": 0, "不匹配召回": 0}
            for n in names:
                lb = _lb(n, labels)
                d = BAND_LEVEL[sc[n]["band"]] - lb
                if d == 0:
                    cnt["一致"] += 1
                elif d > 0:
                    cnt["假升"] += 1
                else:
                    cnt["假杀"] += 1
                if lb == 0:
                    cnt["人工不匹配"] += 1
                    if sc[n]["band"] == "不匹配":
                        cnt["不匹配召回"] += 1
                    else:
                        cnt["误升档"] += 1
            rec[tag] = cnt
        out[f"层{lay}"] = rec
    return out


def flips(off: Dict[str, Any], on: Dict[str, Any],
          labels: Dict[str, Any]) -> Dict[str, Any]:
    good = bad_ = mid = 0
    rows: List[Dict[str, Any]] = []
    for name in off:
        if name not in on:
            continue
        ob, nb = off[name]["band"], on[name]["band"]
        if ob == nb:
            continue
        lb = _lb(name, labels)
        if lb is None:
            continue
        d_old = BAND_LEVEL[ob] - lb
        d_new = BAND_LEVEL[nb] - lb
        if abs(d_new) < abs(d_old):
            verdict = "修好"
            good += 1
        elif abs(d_new) > abs(d_old):
            verdict = "弄坏"
            bad_ += 1
        else:
            verdict = "换档不改错"
            mid += 1
        rows.append({"组": name, "基线档": ob, f"{_ARM['key']}档": nb,
                     "人工档": labels[name]["band"],
                     "基线覆盖": round(off[name]["C"], 4),
                     "新覆盖": round(on[name]["C"], 4),
                     "基线层": off[name]["层"], f"{_ARM['key']}层": on[name]["层"],
                     "基线分": round(off[name]["S"] or 0, 3),
                     "新分": round(on[name]["S"] or 0, 3),
                     "判定": verdict})
    rows.sort(key=lambda r: (r["判定"] != "修好", r["组"]))
    return {"修好": good, "弄坏": bad_, "换档不改错": mid, "逐组": rows}


def migrations(off: Dict[str, Any], on: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for n in off:
        if n in on and off[n]["层"] != on[n]["层"]:
            out.append({"组": n, "基线层": off[n]["层"], f"{_ARM['key']}层": on[n]["层"],
                        "基线覆盖": round(off[n]["C"], 4),
                        "新覆盖": round(on[n]["C"], 4),
                        "基线档": off[n]["band"], f"{_ARM['key']}档": on[n]["band"]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="抽证绑定 x1 · 七条预登记口径逐条裁决（只读）")
    ap.add_argument("--holdout-off", required=True)
    ap.add_argument("--holdout-on", required=True)
    ap.add_argument("--anchor-off", required=True)
    ap.add_argument("--anchor-on", required=True)
    ap.add_argument("--holdout-labels", default="exp/labels/holdout81_blind.json")
    ap.add_argument("--anchor-labels", default="exp/labels/anchor50_human.json")
    ap.add_argument("--out", default="exp/holdout/ab_binding_criteria.json")
    ap.add_argument("--arm-label", default="x1",
                    help="产物里『开臂』那个键的名字（默认 x1）⇒ "
                         "**产物必须自报是哪条臂**，否则读者会误读")
    ap.add_argument("--binding-flag", default="",
                    help="开臂用的 `JUDGE_SEMANTIC_BINDING` 旗字符串 ⇒ 写进产物的「口径」块")
    args = ap.parse_args()

    #: 开臂的键名（默认沿用历史字面「x1」；**新跑请显式传 --arm-label x2/x3**）✓✓
    arm = str(args.arm_label).strip() or "x1"
    _ARM["key"] = arm

    hold_lab = H.load_labels(_abs(args.holdout_labels))
    anc_lab = H.load_labels(_abs(args.anchor_labels))

    h_off = score_rows(args.holdout_off)
    h_on = score_rows(args.holdout_on)
    a_off = score_rows(args.anchor_off)
    a_on = score_rows(args.anchor_on)

    hm_off = arm_metrics(h_off, hold_lab)
    hm_on = arm_metrics(h_on, hold_lab)
    am_off = arm_metrics(a_off, anc_lab)
    am_on = arm_metrics(a_on, anc_lab)

    h_fixed = fixed_population(h_off, h_on, hold_lab)
    a_fixed = fixed_population(a_off, a_on, anc_lab)

    h_flips = flips(h_off, h_on, hold_lab)
    a_flips = flips(a_off, a_on, anc_lab)
    h_mig = migrations(h_off, h_on)
    a_mig = migrations(a_off, a_on)

    # ---- 层 A 重排：臂内层（各臂自己的层） + 固定 population（基线层 A）✓✓
    reo_off_native = reordering(h_off, hold_lab,
                                 [n for n in h_off if h_off[n]["层"] == "A"])
    reo_on_native = reordering(h_on, hold_lab,
                                [n for n in h_on if h_on[n]["层"] == "A"])
    reo_fixed_off = reordering(h_off, hold_lab,
                               [n for n in h_off if h_off[n]["层"] == "A"])
    reo_fixed_on = reordering(h_on, hold_lab,
                              [n for n in h_off if h_off[n]["层"] == "A"])

    checks: List[Dict[str, Any]] = []

    def _mk(idx: str, name: str, sample: str, must: str, why: str,
            base: Any, new: Any, passed: Optional[bool], note: str = "") -> None:
        checks.append({"#": idx, "口径": name, "样本": sample, "必须满足": must,
                       "为什么": why, "基线": base, f"{_ARM['key']}开": new,
                       "通过": passed, "说明": note})

    # ① 全体假升（留出集）不增（≤26）
    _mk("1", "全体假升（人工档 < 产品档）", "留出集 81 组", "不增（≤ 26）",
        "靶子 A 的直接目标",
        hm_off["全体"]["假升"], hm_on["全体"]["假升"],
        hm_on["全体"]["假升"] <= hm_off["全体"]["假升"],
        f"全体假杀 {hm_off['全体']['假杀']} → {hm_on['全体']['假杀']}；"
        f"全体一致率 {hm_off['全体']['一致率']:.4f} → {hm_on['全体']['一致率']:.4f}")

    # ② 层 B 误升档（留出集）不增
    b_off = hm_off["分层"]["B"]["误升档"]
    b_on = hm_on["分层"]["B"]["误升档"]
    bf = h_fixed["层B"]
    base_fp = {n for n in h_off
               if _lb(n, hold_lab) == 0 and h_off[n]["band"] != "不匹配"}
    on_fp = {n for n in h_off
             if _lb(n, hold_lab) == 0 and h_on[n]["band"] != "不匹配"}
    new_fp = sorted(on_fp - base_fp)
    fixed_fp = sorted({n for n in h_off
                       if _lb(n, hold_lab) == 0
                       and h_on[n]["band"] != "不匹配"
                       and h_off[n]["band"] == "不匹配"})
    _mk("2", "层 B 误升档（人工=不匹配 但产品给了档）", "留出集 81 组", "不增",
        "「不匹配」档可达性 ⇒ 层 B 的命门",
        b_off, b_on, b_on <= b_off,
        f"臂内层：{b_off} → {b_on}；固定 population（基线层 B）："
        f"{bf['基线']['误升档']} → {bf[_ARM['key']]['误升档']}；"
        f"**全体误升档组集合：基线 {len(base_fp)} → {_ARM['key']} {len(on_fp)}；"
        f"新增 {new_fp or '无'}；新变假杀 {fixed_fp or '无'}**；"
        f"层迁移 {len(h_mig)} 组（{[m['组'] for m in h_mig]}）")

    # ③ 层 A 重排一致率（主判定）不降
    _mk("3", "层 A 重排一致率", "留出集 81 组", "不降",
        "排序项是主判定 ⇒ 抽证不许动排序",
        reo_off_native.get("重排一致率"), reo_on_native.get("重排一致率"),
        (reo_on_native.get("重排一致率") or 0) >= (reo_off_native.get("重排一致率") or 0),
        f"臂内层：可比对 {reo_off_native['可比对数']} → {reo_on_native['可比对数']}；"
        f"固定 population（基线层 A {reo_fixed_off['组数']} 组）："
        f"{reo_fixed_off['重排一致率']} → {reo_fixed_on['重排一致率']}"
        f"（可比对 {reo_fixed_off['可比对数']}）")

    # ④ 真伤（锚定集·真人标签）新增 = 0
    anchor_trigger = len(a_flips["逐组"])
    vac = (anchor_trigger == 0)   # 锚定集开臂零触发 ⇒ 这三条**空转**（没测到，不是「过」）✓✓
    new_harm = sorted(
        n for n in a_off
        if (_lb(n, anc_lab) or 0) > BAND_LEVEL.get(a_on[n]["band"], 0)
        and BAND_LEVEL.get(a_off[n]["band"], 0) >= (_lb(n, anc_lab) or 0))
    _mk("4", "真伤（人工档 > 产品档，且比基线更差）", "锚定集 50 组（真人标签）",
        "新增 = 0", "抽证不许杀真证",
        0, len(new_harm), None if vac else (len(new_harm) == 0),
        (f"新增：{new_harm}" if new_harm else "无新增")
        + f"；锚定集 {_ARM['key']} 触发面：{anchor_trigger}/50 组 ⇒ "
          + (f"⚠️ **本条空转（没测到）**：{_ARM['key']} 在锚定集**零触发** ⇒ 数值必然不变"
             if vac else "有覆盖"))

    # ⑤ 矩阵一致率（锚定集）不降（**矩阵口径**：无护栏）✓✓
    anchor_lines = {
        "6位（冻结件口径）": THR,
        "4位（band_lines 登记生产线）": {"优秀": 35.8182, "良好": 26.5206,
                                        "一般": 9.0297, "不匹配": 0.0},
    }
    anc_off_lines = anchor_matrix_by_line(a_off, anc_lab, anchor_lines)
    anc_on_lines = anchor_matrix_by_line(a_on, anc_lab, anchor_lines)
    _mk("5", "矩阵一致率（严格单调尺子 · 矩阵口径）", "锚定集 50 组",
        "不降（基线 0.920）",
        "定稿格是当前最好的配置 ⇒ 不许被新绑定拖垮",
        am_off["矩阵口径"]["一致率"], am_on["矩阵口径"]["一致率"],
        None if vac else ((am_on["矩阵口径"]["一致率"] or 0)
                          >= (am_off["矩阵口径"]["一致率"] or 0)),
        f"锚定集 {_ARM['key']} 触发面 {anchor_trigger}/50 组 ⇒ "
        + ("⚠️ **本条空转（没测到）**：零触发 ⇒ 读数必然不变"
           if vac else "有覆盖")
        + "；⚠️ 矩阵口径 = **无护栏**（= `fcard_combo_matrix` 的「矩阵」读数）"
        + "；⚠️ **线精度敏感**："
        + " / ".join(f"{k}={anc_off_lines[k]['一致率']}" for k in anchor_lines)
        + "（拟合全精度线 = 0.92）⇒ 差的是**落在档位线边界上的组**，两臂相同 ⇒ 对裁决无影响")

    # ⑥ 假升（锚定集）≤ 3（**矩阵口径**）✓✓
    _mk("6", "假升", "锚定集 50 组", "≤ 3", "规则 5 的硬要求",
        am_off["矩阵口径"]["假升"], am_on["矩阵口径"]["假升"],
        None if vac else ((am_on["矩阵口径"]["假升"] or 0) <= 3),
        f"锚定集 {_ARM['key']} 触发面 {anchor_trigger}/50 组 ⇒ "
        + ("⚠️ **本条空转（没测到）**：零触发" if vac else "有覆盖")
        + "；矩阵口径假杀 "
        f"{am_off['矩阵口径']['假杀']} → {am_on['矩阵口径']['假杀']}")

    # ⑦ 层 B 不匹配召回（留出集）不降
    r_off = hm_off["分层"]["B"]["不匹配召回率"]
    r_on = hm_on["分层"]["B"]["不匹配召回率"]
    rb = h_fixed["层B"]
    _mk("7", "层 B「不匹配」召回（人工=不匹配 ⇒ 产品=不匹配）", "留出集 81 组",
        "不降", "护栏那条线的目标",
        r_off, r_on,
        (r_on is None and r_off is None)
        or (r_on is not None and r_off is not None and r_on >= r_off),
        f"臂内层：{hm_off['分层']['B']['不匹配召回']}/{hm_off['分层']['B']['人工不匹配']}"
        f" → {hm_on['分层']['B']['不匹配召回']}/{hm_on['分层']['B']['人工不匹配']}；"
        f"固定 population：{rb['基线']['不匹配召回']}/{rb['基线']['人工不匹配']}"
        f" → {rb[_ARM['key']]['不匹配召回']}/{rb[_ARM['key']]['人工不匹配']}")

    npass = sum(1 for c in checks if c["通过"] is True)
    nfail = sum(1 for c in checks if c["通过"] is False)
    nna = sum(1 for c in checks if c["通过"] is None)

    doc = {
        "口径": {
            "七条来源": "docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md §1（看数之前写死）",
            "定稿格": FINAL_SPEC,
            "档位线": THR,
            "护栏": COVERAGE_FLOOR,
            "留出集标签": os.path.basename(args.holdout_labels),
            "锚定集标签": os.path.basename(args.anchor_labels),
            "两个 population 口径": {
                "臂内层": "各臂按自己的覆盖度划层（= holdout_eval 判据口径）",
                "固定population": "锁死基线臂的层划分 ⇒ 同一批组前后比（查『有没有新增错误』）",
            },
            # ---- 溯源（2026-12-17 补）✓✓ ----
            # ⚠️ 历史产物把「开臂」那个键一律写死成「x1」⇒ 光看文件分不出是哪条臂
            # ⇒ 现在这两项自报 ⇒ **新产物不再有误读风险** ✓✓
            "开臂标签": arm,
            "开臂绑定旗": args.binding_flag or "(未记录 —— 用 --binding-flag 补)",
            "臂键命名": f"产物内「基线」旁边的键 = {arm!r}；裁决行里的 {arm + '开'!r} = 开臂后的读数",
        },
        "裁决": checks,
        "汇总": {"通过": npass, "不过": nfail, "没测到": nna, "总条数": len(checks)},
        "留出集": {"基线": hm_off, arm: hm_on, "固定population": h_fixed,
                   "层迁移": h_mig, "翻转": h_flips},
        "锚定集": {"基线": am_off, arm: am_on, "固定population": a_fixed,
                   "层迁移": a_mig, "翻转": a_flips,
                   "矩阵一致率_线精度": {"基线": anc_off_lines, arm: anc_on_lines}},
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    print("=== 七条预登记口径 · 逐条裁决 ===")
    for c in checks:
        mark = "✓" if c["通过"] else ("✗" if c["通过"] is False else "·")
        print(f"  [{mark}] {c['#']}. {c['口径']}")
        print(f"      基线 {c['基线']} → {arm} {c[arm + '开']}   （必须：{c['必须满足']}）")
        if c["说明"]:
            print(f"      {c['说明']}")
    print(f"\n汇总：通过 {npass} · 不过 {nfail} · 没测到 {nna} / 共 {len(checks)} 条")
    if nfail == 0 and nna == 0:
        print("结论：七条全过 ⇒ 可翻默认")
    elif nfail:
        print(f"结论：第 {[c['#'] for c in checks if c['通过'] is False]} 条不过 ⇒ 保持默认关")
    else:
        print(f"结论：第 {[c['#'] for c in checks if c['通过'] is None]} 条没测到 ⇒ 保持默认关")
    print(f"落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
