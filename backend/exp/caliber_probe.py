"""口径 ① 探针 —— **未对齐分支偏松**到底有多松，量出来

## 这条口径是什么 ✓ ✓

`docs/V3.1-交付状态.md` §「V3.1 收尾时明确留下的」**①**：

> **未对齐分支偏松** —— 挂不上词表时细项是「要求原文派生短语」，
> 同一条要求同一段证据，**挂上词表判部分满足/2、挂不上判满足/4（差一档）**

⇒ ⇒ **两条分支给同一条要求两把不同的尺子** ✓ ✗
⇒ ⇒ 而「哪把才是对的尺子」**要靠人工标注来定**（门槛 1 的双人标注）⇒ 那是主理人的活 ✓ ✗。

## 本脚本量的是什么 ✓ ✓

⚠️ **量「量级」，不量「对错」** ✓ ✓ —— 因为「对错」要人标签，本脚本量不出来 ✓ ✗。
⇒ 量三件事：
1. **两把尺子各管多少条**（挂上词表的多少条 / 挂不上的多少条）✓ ✓
2. **换尺子会动多少条要求的状态与分数** ✓ ✓
3. **换尺子每组分数动多少**（三个选项各出一张分）✓ ✓

⇒ ⇒ 主理人拿到的是「**这个决定值多少钱**」⇒ 决定轻的就快点拍 ✓ ✓；
⇒ ⇒ 决定重的就值得等 U1 的标注一起拍 ✓ ✓。

## 三个选项 ✓ ✓

| 选项 | 含义 | 改哪一批要求 |
|---|---|---|
| **现状 (c)** | 保持现在的两把尺子 | —— |
| **(a)** | **挂不上的也用词表细项** | 未对齐的那批 |
| **(b)** | **挂上了的改用派生短语** | 已对齐的那批 |

## 零模型调用 ✓ ✓

上游（结构化 + 抽证）**走缓存**（`model_input_cache`）⇒ **零调用** ✓ ✓
⇒ 对齐与判定**本来就是纯计算** ⇒ 换尺子也只是纯计算 ✓ ✓
⇒ ⇒ **不动任何库、不改任何基线** ✓ ✓ —— 只出一张表 ✓ ✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/caliber_probe.py \\
  --manifest exp/samples/manifest_anchor50.json --limit 10
```

⚠️ **没有缓存的组会被跳过** ⇒ 报告会明说跳了几组 ✓ ✓（不猜、不补跑 ✓ ✗）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import alignment as alignment_mod  # noqa: E402
from app.services import analysis as analysis_mod  # noqa: E402
from app.services.scoring import JudgementResult, aggregate  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402
from app.services.vocabulary import normalize_for_match, retrieval_query  # noqa: E402


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


#: 学历类要求的判据（原文里出现这些词就算）✓ ✓
_EDU_KEYWORDS = ("学历", "本科", "硕士", "博士", "大专", "研究生", "学士")
#: ⚠️ **(h) 用的更宽的表** ✓ ✓ —— 还包括「学位 / 全日制 / 毕业院校 / 相关专业」
#: ⚠️ 「专业」**不单列** ⇒ 「专业能力」这类会误伤 ⇒ 只认固定搭配 ✓ ✓
_NO_TIME_ANCHOR_KEYWORDS = (
    "学历", "学位", "本科", "硕士", "博士", "大专", "专科",
    "研究生", "学士", "全日制", "毕业院校", "相关专业", "专业背景",
)
#: 学历词表 —— **简历里会原样出现的字样** ✓ ✓
_EDU_SIGNALS = ("本科", "学士", "硕士", "研究生", "博士", "大专", "专科")


def _no_time_anchor(requirement) -> bool:
    """这条要求**该不该绕开时效锚点** ✓ ✓ —— 学历/学位/专业类**永不过期** ✓ ✓。"""
    text = f"{requirement.text or ''} {requirement.capability or ''}"
    return any(k in text for k in _NO_TIME_ANCHOR_KEYWORDS)


def _is_edu_requirement(requirement) -> bool:
    """这条要求是不是「学历类」✓ ✓。"""
    text = f"{requirement.text or ''} {requirement.capability or ''}"
    return any(k in text for k in _EDU_KEYWORDS)


#: ⚠️ **快速模式** ✓ ✓ —— 只跑「现状」不跑备选尺子 ⇒ **快 4 倍** ✓ ✓
#: （用来只抓「哪些要求判了简历未证明」⇒ 找覆盖度的杀手 ✓ ✓）
FAST = False

#: ⚠️ **只算指定备选** ✓ ✓ ——
#: 环境变量 `AIJM_PROBE_ONLY=h` ⇒ 只算 (h)，跳过 (a)(b)(d)(e)(f)(g)
#: ⇒ ⇒ **量一条口径不用陪其他六条一起跑** ⇒ 快 3 倍 ✓ ✓
ONLY = set(filter(None, (os.environ.get("AIJM_PROBE_ONLY") or "").split(",")))

#: ⚠️ **(i) 变体用的「泛用词黑名单」** ✓ ✓ ——
#: 环境变量 `AIJM_PROBE_GENERIC=<json 路径>` ⇒ 把这些信号从
#: **所有标签的 `required_signals` 和检索用的 `norm_signals` 里剔掉** ✓ ✓
#: ⇒ ⇒ 效果 = 「这些词不再能当挂靠依据，也不再能当证据」✓ ✓
#: ⇒ ⇒ **名单从哪来？⇒ 数据驱动** ⇒ 由「实际挂错了的要求」的检索轨迹反推 ✓ ✓
GENERIC_FILE = os.environ.get("AIJM_PROBE_GENERIC", "")

#: ⚠️ **with_vectors 采纳路径探针** ✓ ✓（docs/V3.2-拍板执行-20261213.md §二·附）
#:
#: `--with-vectors` ⇒ 词表索引**带向量载入**（`load_index(with_vectors=True)`）
#: + 样本查询（`--vector-sample` 指定的 JSON）逐条算 embedding
#: ⇒ 向量分支（cosine 候选）在这批查询的挂靠竞争里激活。
#:
#: ⚠️ **默认关（False）= 逐位现制** ✓ ✓ —— 不带旗时连 `make_vector_search`
#: 都不会被调到，词表也照旧 `with_vectors=False` 载入 ⇒ 产物与 C 终态逐位一致 ✓ ✓
#:
#: ⚠️ **成本口径** ✓ ✓ —— 全量 = 每条检索查询一次 embedding（锚定集 50 组
#: ≈225 个唯一查询 > 200 ⇒ 按采纳路径纪律走**抽样方案**：样本由
#: `exp/build_vector_sample.py` 离线构建）。每条查询 = **1 次 HTTP 请求、
#: 单批 1 条 ≤ 10 条/请求** ✓ ✓；chat 模型调用恒为 0（上游吃 model_input_cache）✓ ✓。
WITH_VECTORS = False
VECTOR_SAMPLE_FILE = ""


def embed_sample_queries(llm, queries, stats):
    """样本查询 → 向量表（with_vectors 变体专用）。

    - 每条查询一次 `llm.embed`（= 1 次 HTTP 请求，单批 1 条 ≤ 10 条/请求 ✓）；
    - 失败的那条**不进表** ⇒ 该查询退回现制（vector=None）⇒ 降级可见不静默 ✓。
    """
    from app.services.llm import EmbeddingUnavailable
    vec_map = {}
    for q in queries:
        stats["embedding_请求"] += 1
        try:
            vec_map[q] = llm.embed(q)
        except EmbeddingUnavailable as e:
            stats["embedding_失败"] += 1
            print(f"  ⚠️ embedding 失败（该查询退回现制 vector=None）："
                  f"{q[:40]}…：{e}", flush=True)
    return vec_map


def make_vector_search(index, vec_map, stats):
    """给索引**实例**包一层 search：按查询串喂样本向量（with_vectors 变体专用）。

    - 样本里的查询 ⇒ `vector=` 余弦候选参与打分（向量分支激活）；
    - 样本外的查询 ⇒ `vector=None` ⇒ 与现制**逐位一致**；
    - 只包这一个实例，`VocabularyIndex` 类与生产代码一行不动 ✓ ✓。
    """
    orig = index.search

    def search(query, family=None, top_k=8, **kw):
        if "vector" not in kw:
            kw["vector"] = vec_map.get(query)
        if kw.get("vector") is not None:
            stats["带向量的检索查询"] += 1
        return orig(query, family=family, top_k=top_k, **kw)

    return search


def _resolve(manifest_dir: Path, path: str) -> str:
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


class _Probe:
    """一次跑完，把三个选项的每条判定与每组分数都截下来 ✓ ✓。

    ⚠️ **不重写整条链** ✓ ✓ —— 只在三个接缝上包一层：
    ① `align_requirements` ⇒ 拿到「谁挂上了、挂到了哪个标签、挂之前的能力名是什么」
    ② `judge_requirement` ⇒ 拿到「同一份证据下，换一把尺子会判成什么」
    ③ `aggregate` ⇒ 拿到「用换过的状态重新聚合，分数是多少」

    ⇒ ⇒ **原实现一行没改**（跑的是真链路 ✓ ✓）⇒ 结论可信 ✓ ✓。
    """

    def __init__(self) -> None:
        self.pre_capability: Dict[str, Optional[str]] = {}
        self.aligned: Dict[str, bool] = {}
        self.best_tag_id: Dict[str, Optional[int]] = {}
        self.alt: Dict[str, Dict[str, Tuple[str, Optional[int]]]] = {}
        self.actual: Dict[str, Tuple[str, Optional[int]]] = {}
        self.is_gate: Dict[str, bool] = {}
        self.text: Dict[str, str] = {}
        self.unaligned_detail: List[Dict[str, Any]] = []
        self.last_agg_inputs: Optional[Tuple[List[JudgementResult], List[float], List[str]]] = None
        #: 每条要求的门槛状态（`通过` / `不通过` / `未提及`）✓ ✓
        self.gate_state: Dict[str, Optional[str]] = {}
        self.req_detail: Dict[str, Dict[str, Any]] = {}
        self.last_coverage: Optional[float] = None
        self.last_unproven: int = 0
        #: ⚠️ **逐要求行的 weight / level 留痕** ✓ ✓（刻度重校离线实验的输入）
        #: `scale_recal_experiment.py` 要在逐要求行上重算聚合变体 ⇒
        #: 必须知道生产聚合那次调用真正用的权重与层级（含 must 地板压缩后）✓ ✓
        self.level_of: Dict[str, Optional[str]] = {}
        self.weight_of: Dict[str, Optional[float]] = {}

    # ---- ① 对齐 ----
    def wrap_align(self, orig):
        def wrapper(requirements, index, *a, **kw):
            for r in requirements:
                self.pre_capability[r.req_code] = r.capability
            result = orig(requirements, index, *a, **kw)
            # ⚠️ `aligned` 是**计数**、`unaligned` 才是 req_code 列表 ✓ ✓
            unaligned_set = set(result.unaligned or [])
            for r in requirements:
                self.aligned[r.req_code] = r.req_code not in unaligned_set
                trace = (result.traces or {}).get(r.req_code) or {}
                cands = trace.get("candidates") or []
                self.best_tag_id[r.req_code] = (
                    cands[0].get("tag_id") if cands else None
                )
                tag_id = self.best_tag_id.get(r.req_code)
                entry = index.by_id.get(tag_id) if tag_id else None
                # ⇒ ⇒ **检索轨迹里的「到底靠哪个信号挂上去的」** ✓ ✓ ——
                # 这是**精确归因**的唯一凭据 ⇒ 「毒标签」要能落到**具体那个信号** ✓ ✓
                _cands = ((result.traces or {}).get(r.req_code) or {}).get("candidates") or []
                _best = _cands[0] if _cands else None
                self.req_detail[r.req_code] = {
                    # 检索用词 = 实际喂给检索的查询串（对齐前的 capability
                    # 走 `retrieval_query` 兜底规则）—— 挂靠归因靠它 ✓ ✓
                    "检索用词": retrieval_query(
                        self.pre_capability.get(r.req_code), r.text
                    ),
                    "挂靠依据": (_best or {}).get("matched_on"),
                    "挂靠方式": (_best or {}).get("match_type"),
                    "挂靠说明": (_best or {}).get("detail"),
                    "text": r.text,
                    "挂上词表": r.req_code not in unaligned_set,
                    "tag_id": tag_id,
                    "tag_name": entry.name if entry else None,
                    "tag_family": entry.family_id if entry else None,
                    "tag_signals": list(entry.required_signals) if entry else [],
                    "tag_desc": entry.desc if entry else None,
                }
                if r.req_code in unaligned_set:
                    self.unaligned_detail.append({
                        "req_code": r.req_code,
                        "text": r.text,
                        "capability": r.capability,
                        "family_id": r.family_id,
                        "候选数": len(cands),
                        "候选": [(c.get("tag_id"), c.get("tag_name"), c.get("score"))
                                for c in cands[:3]],
                        "检索备注": trace.get("notes") or [],
                        "族内共": trace.get("total_in_family"),
                        "表内共": trace.get("total_in_table"),
                    })
            return result

        return wrapper

    # ---- ② 判定 ----
    def wrap_judge(self, orig):
        def wrapper(requirement, evidences, *a, **kw):
            out = orig(requirement, evidences, *a, **kw)
            self.actual[requirement.req_code] = (out.state, out.score)
            # ⚠️ **门槛状态也要留痕** ✓ ✓ ⇒ 「门槛未提及」那批**不进 J**
            # ⇒ ⇒ 离线重算覆盖度时必须知道它 ⇒ ⇒ 否则算出来的覆盖度偏高 ⚠️
            self.gate_state[requirement.req_code] = out.gate_state
            self.text[requirement.req_code] = requirement.text
            self.is_gate[requirement.req_code] = bool(getattr(requirement, "is_gate", False))
            if FAST:
                return out
            self.alt[requirement.req_code] = self._alternatives(
                requirement, evidences, orig, a, kw
            )
            return out

        return wrapper

    def _alternatives(self, requirement, evidences, orig, args, kwargs):
        """换一把尺子再判一次 ⇒ **(状态, 分数)** ✓ ✓。"""
        res: Dict[str, Tuple[str, Optional[int], Optional[str]]] = {}
        if ONLY and not (ONLY & {"a", "b", "d", "e", "f", "g", "h"}):
            return res
        old_signals = requirement.signals
        old_cap = requirement.capability

        # **(a) 挂不上的也用词表细项** ⇒ 只改未对齐的那批 ✓ ✓
        if (not ONLY or "a" in ONLY) and                 not self.aligned.get(requirement.req_code, False):
            tag_id = self.best_tag_id.get(requirement.req_code)
            if tag_id:
                sigs = alignment_mod._signals_of(self._index, tag_id)
                if sigs:
                    requirement.signals = sigs
                    out = orig(requirement, evidences, *args, **kwargs)
                    res["a"] = (out.state, out.score, out.gate_state)
                    requirement.signals = old_signals

        # **(b) 挂上了的改用派生短语** ⇒ 只改已对齐的那批 ✓ ✓
        if (not ONLY or "b" in ONLY) and                 self.aligned.get(requirement.req_code, False):
            sigs = alignment_mod._fallback_signals(requirement)
            if sigs:
                requirement.signals = sigs
                requirement.capability = self.pre_capability.get(requirement.req_code)
                out = orig(requirement, evidences, *args, **kwargs)
                res["b"] = (out.state, out.score, out.gate_state)
                requirement.signals = old_signals
                requirement.capability = old_cap

        # **(d) 学历类要求换成「学历词表」** ✓ ✓ ——
        # ⚠️ **这是选项 (a) 的可落地版本** ✓ ✓ ——
        # 那 95 条挂不上的要求**连词表候选都没有** ⇒ (a) 无尺子可换 ✓ ✗
        # ⇒ 但「学历」这类要求**本来就不该靠词表标签** ⇒ 该有一把自己的尺子 ✓ ✓
        # ⇒ 学历词表 = 简历里**会原样出现**的学历字样 ✓ ✓。
        if (not ONLY or "d" in ONLY) and _is_edu_requirement(requirement):
            edu_sigs = list(_EDU_SIGNALS)
            requirement.signals = edu_sigs
            requirement.capability = edu_sigs[0]
            out = orig(requirement, evidences, *args, **kwargs)
            res["d"] = (out.state, out.score, out.gate_state)
            requirement.signals = old_signals
            requirement.capability = old_cap

        # **(f) 未对齐要求的细项改成「原子词项」** ✓ ✓
        # ⇒ 这是 ① 的**正面版本** ✓ ✓ ——
        # 现状：未对齐分支的细项 = **整句派生短语**（「具备良好的沟通协作能力」）
        # ⇒ ⇒ 整句在简历里**几乎不会出现** ⇒ 命中 0 项 ⇒ 判「简历未证明」⇒ **拖垮覆盖度** ✓ ✗
        # ⇒ 改法：切成**原子词项**（「沟通」「协作」「能力」…）⇒ 简历里出现词就能命中 ✓ ✓
        if (not ONLY or "f" in ONLY) and                 not self.aligned.get(requirement.req_code, False):
            from app.services.vocabulary import query_terms
            terms = [t for t in query_terms(requirement.text or "") if len(t) >= 2]
            if terms:
                requirement.signals = terms[:8]
                out = orig(requirement, evidences, *args, **kwargs)
                res["f"] = (out.state, out.score, out.gate_state)
                requirement.signals = old_signals

        # **(g) 全部要求用「原子词项」当细项** ✓ ✓
        # ⇒ 这是 **C（词表信号原子化）的上界模拟** ✓ ✓ ——
        # ⚠️ **实测发现（2026-12-04）**：633 条判「简历未证明」里 **602 条是挂上词表的** ✓✓
        # ⇒ ⇒ **元凶不是「未对齐分支」（①），是「细项匹配不到」** ⇒ **就是 C** ✓ ✓
        # ⇒ 这里不查词表，直接把**要求原文切成原子词项**当细项 ⇒ 量「C 做到底能救回多少」✓ ✓
        from app.services.vocabulary import query_terms as _qt
        gterms = [t for t in _qt(requirement.text or "") if len(t) >= 2]
        if (not ONLY or "g" in ONLY) and gterms:
            requirement.signals = gterms[:8]
            out = orig(requirement, evidences, *args, **kwargs)
            res["g"] = (out.state, out.score, out.gate_state)
            requirement.signals = old_signals

        # **(h) 学历/专业类要求**不适用时效锚点** ✓ ✓ ——
        # ⚠️ **这是 2026-12-04 挖出来的真缺陷** ✓ ✓ ——
        # 「本科及以上学历」判「部分满足/1」的根因**不是**「命中 ≥2」那条阈值
        # ⇒ 是「**全部证据来自 5 年前**」⇒ **学历 2018 年毕业 ⇒ 判「不新鲜」** ⇒ s=1 ⚠️⚠️
        # ⇒ ⇒ **学历/证书/专业永不过期** ⇒ 「时效」这条锚点**不该作用在它们身上** ✓ ✓
        # ⇒ ⇒ 这里把它当「没有时间信息」（`has_time_info=False`）⇒ 走 `recent_ok=True` ✓ ✓
        if (not ONLY or "h" in ONLY) and _no_time_anchor(requirement):
            from dataclasses import replace as _dc_replace
            import app.services.judging as _jm
            _orig_ca = _jm.compute_anchors

            def _ca(req, acc, role, _o=_orig_ca):
                f = _o(req, acc, role)
                return _dc_replace(f, is_stale=False, any_3_to_5=False,
                                   has_time_info=False)

            _jm.compute_anchors = _ca
            try:
                out = orig(requirement, evidences, *args, **kwargs)
                res["h"] = (out.state, out.score, out.gate_state)
            finally:
                _jm.compute_anchors = _orig_ca

        # **(e) 候选集纳入「相似召回」** ✓ ✓ ⇒ **这是口径 ② 的可落地版本** ✓ ✓
        # ⚠️ 口径 ③ 让**两条路径的档位算法**一致了 ⇒ 「两条路径状态不同」那个**对比**消失了 ✓ ✓
        # ⇒ 但**「纯计算路径的检索范围窄」这个事实没变** ✓ ✗
        # ⇒ ⇒ **要不要把 `similar` 召回纳入候选集 ⇒ 仍是活的口径决策** ⇒ 这就是 (e) ✓ ✓
        # ⇒ 相似召回是**字面词项重叠**（`covered_ratio`）⇒ 软素质要求（「沟通协作能力」）
        # ⇒ 与简历证据（「跨部门沟通协作」）**有词项重叠** ⇒ 捞得到 ✓ ✓
        from app.services.judging import build_candidates, compute_tier_from_matched, judge_gate
        rsh = kwargs.get("required_signals_hit", 2)
        cands = build_candidates(requirement, evidences)
        ext = cands.all  # strict ∪ similar
        if (not ONLY or "e" in ONLY) and ext:
            st, sc, _hit, _role, _f = compute_tier_from_matched(
                requirement, ext, rsh,
            )
            gs = None
            if requirement.is_gate:
                gs = judge_gate(requirement, evidences, ext)[0]
            res["e"] = (st, sc, gs)

        return res

    # ---- ③ 聚合 ----
    def wrap_aggregate(self, orig):
        def wrapper(results, weights, levels, *a, **kw):
            self.last_agg_inputs = (results, weights, levels)
            # ⚠️ **逐要求行的 weight / level 也留痕** ✓ ✓
            # （`JudgementResult.level/weight` = 生产聚合真正吃进去的那份，
            #   已含归一化 + must 地板压缩 ⇒ 离线重算变体的唯一合法输入 ✓✓）
            self.level_of = {r.req_code: r.level for r in results}
            self.weight_of = {r.req_code: r.weight for r in results}
            return orig(results, weights, levels, *a, **kw)

        return wrapper

    def rescore(self, option: str) -> Optional[float]:
        """用某个选项的状态重新聚合 ⇒ **分数** ✓ ✓。"""
        return self._rescore(option, analysis_mod.settings.COVERAGE_FLOOR)

    def rescore_raw(self, option: str) -> Optional[float]:
        """**摘掉覆盖度护栏**再算一遍 ⇒ **矩阵分** ✓ ✓。

        ⚠️ **为什么必须单独留一列** ✓ ✓ ——
        「覆盖度 < 0.60 就不出分」是**对外呈现**的护栏
        ⇒ ⇒ **跨族组（覆盖度 0.10–0.28）整组被挡掉** ⇒ ⇒ 一致率只落在 19 组上
        ⇒ ⇒ ⇒ **⇒ ⇒ 那 31 组的分数其实算得出来** ⇒ ⇒ **护栏挡掉的比留下的准** ✓ ✓
        ⇒ ⇒ 所以**每个口径都要同时记「对外分」和「矩阵分」** ✓ ✓
        """
        return self._rescore(option, 0.0)

    def _rescore(self, option: str, coverage_floor: float) -> Optional[float]:
        if not self.last_agg_inputs:
            return None
        results, weights, levels = self.last_agg_inputs
        new_results = []
        for r in results:
            alt = self.alt.get(r.req_code, {}).get(option)
            if alt is None:
                new_results.append(r)
            else:
                new_results.append(JudgementResult(
                    req_code=r.req_code, level=r.level, weight=r.weight,
                    state=alt[0], score=alt[1],
                    gate_state=alt[2] if alt[2] is not None else r.gate_state,
                    is_gate=r.is_gate,
                ))
        agg = aggregate(
            new_results, weights, levels,
            coverage_floor=coverage_floor,
        )
        self.last_coverage = agg.coverage
        self.last_unproven = sum(
            1 for r in new_results if r.state == "简历未证明"
        )
        return agg.score


def build_arg_parser() -> argparse.ArgumentParser:
    """探针的参数面 —— 抽出来给单测锁默认值（默认 = 逐位现制）✓ ✓"""
    ap = argparse.ArgumentParser(description="口径 ①（未对齐分支偏松）的量级探针")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument(
        "--fast", action="store_true",
        help="只跑现状、不跑备选尺子 ⇒ 快 4 倍 ✓ ✓（只为了抓「简历未证明」那批）",
    )
    ap.add_argument(
        "--out-dir", default=None,
        help="结果目录（默认 = 系统临时目录下的 aijm_caliber）✓ ✓ "
             "—— ⚠️ **不许写死盘符** ✓ ✓（repo_hygiene 那条用例盯着）✓",
    )
    ap.add_argument(
        "--with-vectors", action="store_true",
        help="with_vectors 采纳路径探针：词表带向量载入 + 样本查询算 embedding，"
             "向量分支（cosine 候选）参与挂靠竞争。**默认关 = 逐位现制**",
    )
    ap.add_argument(
        "--vector-sample", default="",
        help="样本查询 JSON（exp/build_vector_sample.py 的产物，含 queries 键）；"
             "--with-vectors 时必填",
    )
    ap.add_argument(
        "--align-variant", default="",
        help="立项卡 α：name 路径打分口径变体旗（vocabulary.ALIGN_SCORE_PRESETS "
             "之一，如 lenpen_k1 / f1 / tovl）；**默认空 = 现制逐位不变**。"
             "未知旗名启动即抛错",
    )
    return ap


def main() -> int:
    ap = build_arg_parser()
    args = ap.parse_args()
    global FAST, WITH_VECTORS, VECTOR_SAMPLE_FILE
    FAST = args.fast
    WITH_VECTORS = args.with_vectors
    VECTOR_SAMPLE_FILE = args.vector_sample
    out_dir = Path(args.out_dir) if args.out_dir else (
        Path(tempfile.gettempdir()) / "aijm_caliber"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False  # 纯计算路径 ⇒ 零模型调用
    # 立项卡 α：name 路径口径变体臂 —— 先验旗名（未知 ⇒ 这里就抛错，不跑到一半），
    # 再写进 settings（vocabulary._score_pool 调用时读）。
    # ⚠️ 默认空 = 不碰 settings ⇒ 现制逐位不变。
    if args.align_variant:
        from app.services.vocabulary import resolve_align_variant as _resolve_av
        _resolve_av(args.align_variant)
        analysis_mod.settings.ALIGN_SCORE_VARIANT = args.align_variant
        print(f"ALIGN_SCORE_VARIANT = {args.align_variant}（立项卡 α 变体臂）", flush=True)

    manifest = json.loads(_read(args.manifest))
    manifest_dir = Path(args.manifest).resolve().parent
    inputs = manifest["inputs"][: args.limit] if args.limit else manifest["inputs"]

    db = SessionLocal()
    vec_stats: Dict[str, int] = {
        "embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0,
    }
    try:
        user = db.query(User).filter(User.username == "admin").first()
        index = load_index(db, with_vectors=WITH_VECTORS)
        if WITH_VECTORS:
            if not VECTOR_SAMPLE_FILE:
                print("--with-vectors 需要 --vector-sample（样本查询 JSON）")
                return 2
            _sample = json.loads(_read(VECTOR_SAMPLE_FILE))
            _queries = sorted({_q for _q in (_sample.get("queries") or []) if _q})
            from app.services.llm import LLMClient as _VecLLM
            _vec_map = embed_sample_queries(_VecLLM(), _queries, vec_stats)
            index.search = make_vector_search(index, _vec_map, vec_stats)
            print(f"with_vectors=True：词表向量 {sum(1 for e in index.entries if e.vector)} 条；"
                  f"样本查询 {len(_queries)} 条，embedding 成功 {len(_vec_map)} / "
                  f"失败 {vec_stats['embedding_失败']}（失败 ⇒ 该查询退回现制）", flush=True)
        if GENERIC_FILE:
            # ⇒ ⇒ **(i)：把黑名单里的信号从词表里剔掉** ✓ ✓
            with open(GENERIC_FILE, encoding="utf-8") as f:
                _generic = set(json.load(f))
            _n_sig = 0
            for _e in index.entries:
                _before = len(_e.required_signals)
                _e.required_signals = [s for s in _e.required_signals
                                       if s not in _generic]
                _e.norm_signals = [normalize_for_match(s)
                                   for s in _e.required_signals if s]
                _n_sig += _before - len(_e.required_signals)
            print(f"(i) 已剔掉 {len(_generic)} 个泛用信号，"
                  f"共 {_n_sig} 处细项", flush=True)
    finally:
        db.close()

    from app.services.llm import LLMClient
    from app.services.analysis import run_analysis
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash
    from app.services.analysis import resume_hash

    orig_align = analysis_mod.align_requirements
    orig_judge = analysis_mod.judge_requirement
    orig_agg = analysis_mod.aggregate

    rows: List[Dict[str, Any]] = []
    skipped: List[str] = []
    all_unaligned: List[Dict[str, Any]] = []
    all_reqs: List[Dict[str, Any]] = []
    all_unproven: List[Dict[str, Any]] = []

    for item in inputs:
        name = item["name"]
        jd_text = _read(_resolve(manifest_dir, item["jd"]))
        cv_text = _read(_resolve(manifest_dir, item["resume"]))

        s = SessionLocal()
        try:
            reqs = load_jd_requirements(s, jd_hash(jd_text))
            evs = load_resume_evidences(s, resume_hash(cv_text))
        finally:
            s.close()
        if not reqs or not evs:
            skipped.append(name)
            continue

        probe = _Probe()
        probe._index = index  # 供 `_signals_of` 用
        analysis_mod.align_requirements = probe.wrap_align(orig_align)
        analysis_mod.judge_requirement = probe.wrap_judge(orig_judge)
        analysis_mod.aggregate = probe.wrap_aggregate(orig_agg)
        try:
            result = run_analysis(
                jd_text=jd_text, resume_text=cv_text, llm=LLMClient(),
                index=index, alpha=0.0,
                band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
                band_enabled=True, stability_enabled=False,
                stored_requirements=reqs, stored_evidences=evs,
            )
        finally:
            analysis_mod.align_requirements = orig_align
            analysis_mod.judge_requirement = orig_judge
            analysis_mod.aggregate = orig_agg

        n_total = len(probe.actual)
        n_aligned = sum(1 for v in probe.aligned.values() if v)
        unaligned_codes = [rc for rc, v in probe.aligned.items() if not v]
        for d in probe.unaligned_detail:
            d["组"] = name
            all_unaligned.append(d)
        # **每条要求挂到了哪个标签、那个标签的信号是什么** ✓ ✓
        for rc, st_sc in probe.actual.items():
            det = dict(probe.req_detail.get(rc, {}))
            det.update({
                "组": name, "req_code": rc,
                "state": st_sc[0], "score": st_sc[1],
                "is_gate": probe.is_gate.get(rc, False),
                "gate_state": probe.gate_state.get(rc),
                # 生产聚合真正用的层级与权重（归一化 + must 地板压缩后）✓✓
                "level": probe.level_of.get(rc),
                "weight": probe.weight_of.get(rc),
            })
            all_reqs.append(det)
        # **「简历未证明」的那批** ⇒ 覆盖度的杀手到底是谁 ✓ ✓
        n_unproven = 0
        for rc, (st, _sc) in probe.actual.items():
            if st == "简历未证明":
                n_unproven += 1
                all_unproven.append({
                    "组": name, "req_code": rc,
                    "text": probe.text.get(rc, ""),
                    "is_gate": probe.is_gate.get(rc, False),
                    "挂上词表": probe.aligned.get(rc, False),
                })
        # 未对齐的那批：**有没有最佳候选**（没候选 ⇒ 选项 (a) 对它无话可说）✓ ✓
        n_un_no_cand = sum(
            1 for rc in unaligned_codes if not probe.best_tag_id.get(rc)
        )
        changed_a = sum(
            1 for rc, alts in probe.alt.items()
            if "a" in alts and alts["a"] != probe.actual.get(rc)
        )
        changed_b = sum(
            1 for rc, alts in probe.alt.items()
            if "b" in alts and alts["b"] != probe.actual.get(rc)
        )
        changed_d = sum(
            1 for rc, alts in probe.alt.items()
            if "d" in alts and alts["d"] != probe.actual.get(rc)
        )
        changed_e = sum(
            1 for rc, alts in probe.alt.items()
            if "e" in alts and (alts["e"][0], alts["e"][1]) != probe.actual.get(rc)
        )
        changed_f = sum(
            1 for rc, alts in probe.alt.items()
            if "f" in alts and (alts["f"][0], alts["f"][1]) != probe.actual.get(rc)
        )
        changed_g = sum(
            1 for rc, alts in probe.alt.items()
            if "g" in alts and (alts["g"][0], alts["g"][1]) != probe.actual.get(rc)
        )
        changed_h = sum(
            1 for rc, alts in probe.alt.items()
            if "h" in alts and (alts["h"][0], alts["h"][1]) != probe.actual.get(rc)
        )
        opt_stats = {}
        for opt in ("a", "b", "d", "e", "f", "g", "h"):
            probe.rescore(opt)
            opt_stats[opt] = {
                "分数": probe.rescore(opt),
                "覆盖度": probe.last_coverage,
                "未证明条数": probe.last_unproven,
                # ⚠️ **矩阵分（摘掉覆盖度护栏）** ✓ ✓ ⇒ ⇒ 用来量「在 50 组上算」的数 ✓ ✓
                "矩阵分": probe.rescore_raw(opt),
            }
        # ---- **无覆盖度门槛的原始分** ✓ ✓ ⇒ ⇒ **覆盖度护栏到底挡住了什么** ✓ ✓
        # 现状分数 = None 有两种原因：**覆盖度 < 0.60**（护栏挡住）**或**真的没分
        # ⇒ ⇒ 这一行把护栏摘掉再算一遍 ⇒ ⇒ **差异就是「护栏挡掉的组」** ✓ ✓
        raw_score = None
        if probe.last_agg_inputs:
            _rs, _ws, _ls = probe.last_agg_inputs
            raw_score = aggregate(_rs, _ws, _ls, coverage_floor=0.0).score

        rows.append({
            "name": name,
            "各选项": opt_stats,
            "要求数": n_total,
            "挂上词表": n_aligned,
            "挂不上（派生短语）": n_total - n_aligned,
            "未对齐里没有候选的": n_un_no_cand,
            "换(a)动过的条数": changed_a,
            "换(b)动过的条数": changed_b,
            "换(d)动过的条数": changed_d,
            "换(e)动过的条数": changed_e,
            "换(f)动过的条数": changed_f,
            "换(g)动过的条数": changed_g,
            "换(h)动过的条数": changed_h,
            "现状分数": result.aggregate.score if result.aggregate else None,
            "无门槛分数": raw_score,
            "现状矩阵分": probe.rescore_raw("c"),
            "简历未证明条数": n_unproven,
            "选项a分数": probe.rescore("a"),
            "选项b分数": probe.rescore("b"),
            "选项d分数": probe.rescore("d"),
            "选项e分数": probe.rescore("e"),
            "选项f分数": probe.rescore("f"),
            "选项g分数": probe.rescore("g"),
            "选项h分数": probe.rescore("h"),
            "调用": getattr(result, "llm_calls", None),
        })
        r = rows[-1]
        print(
            f"[{name}] 要求 {r['要求数']}（词表 {r['挂上词表']} / 派生 {r['挂不上（派生短语）']}，"
            f"其中无候选 {r['未对齐里没有候选的']}）"
            f" 换(a)动 {r['换(a)动过的条数']}、换(b)动 {r['换(b)动过的条数']}、"
            f"换(d)动 {r['换(d)动过的条数']}、换(e)动 {r['换(e)动过的条数']}、"
            f"换(f)动 {r['换(f)动过的条数']}、换(g)动 {r['换(g)动过的条数']}、"
            f"换(h)动 {r['换(h)动过的条数']} 条"
            f" ⇒ 现状 {r['现状分数']} / a {r['选项a分数']} / b {r['选项b分数']} / "
            f"d {r['选项d分数']} / e {r['选项e分数']} / f {r['选项f分数']} / "
            f"g {r['选项g分数']} / h {r['选项h分数']}",
            flush=True,
        )

    out = {"rows": rows, "skipped": skipped}
    if WITH_VECTORS:
        # ⚠️ 向量统计**只在变体跑**里写 ⇒ 默认跑的产物逐字节不变 ✓ ✓
        out["with_vectors"] = True
        out["向量统计"] = dict(vec_stats)
    out_path = out_dir / "aijm_caliber_probe.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    un_path = out_dir / "aijm_caliber_unaligned.json"
    un_path.write_text(
        json.dumps(all_unaligned, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    req_path = out_dir / "aijm_caliber_reqs.json"
    req_path.write_text(
        json.dumps(all_reqs, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    up_path = out_dir / "aijm_caliber_unproven.json"
    up_path.write_text(
        json.dumps(all_unproven, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    print()
    print(f"有缓存并跑完的组：{len(rows)}　跳过的组（无缓存）：{len(skipped)}")
    if skipped:
        print(f"  跳过：{skipped}")
    tot_req = sum(r["要求数"] for r in rows)
    tot_al = sum(r["挂上词表"] for r in rows)
    tot_ca = sum(r["换(a)动过的条数"] for r in rows)
    tot_cb = sum(r["换(b)动过的条数"] for r in rows)
    tot_un_nocand = sum(r["未对齐里没有候选的"] for r in rows)
    print(f"要求总数 {tot_req}　挂上词表 {tot_al}（{tot_al / max(tot_req,1) * 100:.1f}%）"
          f"　挂不上 {tot_req - tot_al}")
    print(f"　⇒ 挂不上的那批里，**连最佳候选都没有**的：{tot_un_nocand} 条"
          f"（⇒ 选项 (a) 对它们无话可说）")
    print(f"换 (a) 会改状态/分数的：{tot_ca} 条（{tot_ca / max(tot_req,1) * 100:.1f}%）")
    print(f"换 (b) 会改状态/分数的：{tot_cb} 条（{tot_cb / max(tot_req,1) * 100:.1f}%）")
    flip_a = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项a分数"] is None))
    flip_b = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项b分数"] is None))
    flip_d = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项d分数"] is None))
    flip_e = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项e分数"] is None))
    scored_e = sum(1 for r in rows if r["选项e分数"] is not None)
    scored_f = sum(1 for r in rows if r["选项f分数"] is not None)
    scored_g = sum(1 for r in rows if r["选项g分数"] is not None)
    tot_cg = sum(r["换(g)动过的条数"] for r in rows)
    tot_ce = sum(r["换(e)动过的条数"] for r in rows)
    tot_cf = sum(r["换(f)动过的条数"] for r in rows)
    tot_ch = sum(r["换(h)动过的条数"] for r in rows)
    scored_h = sum(1 for r in rows if r["选项h分数"] is not None)
    scored_now = sum(1 for r in rows if r["现状分数"] is not None)
    scored_a = sum(1 for r in rows if r["选项a分数"] is not None)
    scored_b = sum(1 for r in rows if r["选项b分数"] is not None)
    scored_d = sum(1 for r in rows if r["选项d分数"] is not None)
    flip_f = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项f分数"] is None))
    print(f"**出分/不出分**会翻转的组：换(a) {flip_a}、换(b) {flip_b}、换(d) {flip_d}、"
          f"换(e) {flip_e}、换(f) {flip_f}")
    print(f"**能出分的组数**：现状 {scored_now}/50　(a) {scored_a}/50　(b) {scored_b}/50　"
          f"(d) {scored_d}/50　(e) {scored_e}/50　**(f) {scored_f}/50**")
    print(f"换 (e)（候选集纳入相似召回）会改状态/分数的：{tot_ce} 条"
          f"（{tot_ce / max(tot_req,1) * 100:.1f}%）")
    print(f"换 (f)（未对齐细项改原子词项）会改状态/分数的：{tot_cf} 条"
          f"（{tot_cf / max(tot_req,1) * 100:.1f}%）")
    print(f"换 (g)（**全部**要求用原子词项 = C 的上界）会改状态/分数的：{tot_cg} 条"
          f"（{tot_cg / max(tot_req,1) * 100:.1f}%）")
    print(f"**(g) 下的出分组数：{scored_g}/50**（现状 {scored_now}/50）")
    print(f"换 (h)（**学历/专业类不适用时效锚点**）会改状态/分数的：{tot_ch} 条"
          f"（{tot_ch / max(tot_req,1) * 100:.1f}%）　出分组数 {scored_h}/50"
          f"（现状 {scored_now}/50）")
    print(f"总模型调用：{sum(r['调用'] or 0 for r in rows)}（chat 档；探针吃缓存应恒 0）")
    if WITH_VECTORS:
        print(f"with_vectors：embedding 请求 {vec_stats['embedding_请求']} 次"
              f"（失败 {vec_stats['embedding_失败']}，单批 1 条 ≤ 10 条/请求）"
              f"　带向量的检索 {vec_stats['带向量的检索查询']} 次")
    print(f"汇总已写入 {out_path}")
    print(f"挂不上的那批的明细已写入 {un_path}")
    print(f"「简历未证明」那批的明细已写入 {up_path}")
    print(f"每条要求挂到哪个标签、标签的信号，已写入 {req_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
