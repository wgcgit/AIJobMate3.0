## Task 5: 四道校验与对账

**Files:**
- Modify: `backend/app/services/model_judging.py`
- Modify: `backend/app/services/judging.py`（抽出 `evidence_haystack`，两条路径共用）
- Modify: `backend/tests/test_model_judging.py`
- Modify: `backend/tests/test_judging.py`（`match_evidence` 改调共用函数）

**Interfaces:**
- Consumes: Task 4 的 `ModelJudgement` / `ModelEvidence`，Task 1 的 `AcceptedEvidence`，Task 2 的 `effective_signals`
- Produces:
  ```python
  # model_judging.py
  def map_signals(reported, requirement_signals, haystack) -> Tuple[List[str], List[str]]: ...
  def validate_citations(model, candidates, requirement
                         ) -> Tuple[List[AcceptedEvidence], List[Dict], List[Dict]]: ...
  def reconcile(model, canonical_state, canonical_score) -> Dict: ...
  ```

**背景（实现者必读）：**

四道校验，**任何一关不过，那部分证据就不算数**：

| 关 | 校验什么 | 不过怎么办 |
|---|---|---|
| 1 引用 | `ev_code` 必须在候选集里 | 整条证据丢弃 |
| 2 信号 | 报的信号要能映射回要求的规范信号，且能在引用的原文里命中 | 丢掉那个信号（不整条丢证据） |
| 3 锚点 | role / 时效 / 量化 —— 取证据块自带字段 | — |
| 4 锚定表 | 拿被认可的证据集算 state + score | — |

**第 1 关为什么只查 `ev_code`**：候选集里的每条证据在抽取阶段
（`evidence.extract_evidence`）已经**逐字回查过简历**，
找不到原文的直接剔除了。所以到判定层时，逐字性已经保证了。

**第 2 关为什么要映射回规范信号**：模型可能用自己的话说（报 "Java"，
而要求信号是 "Java开发"）。直接丢弃会把命中数算成 0，把满足判成未证明 ——
比纯计算路径还严。所以要**映射**：模型报的字眼能对上哪个规范信号，
就用那个规范信号。

**第 2 关的验证必须用与纯计算路径同一个匹配函数**（`vocabulary.signal_matches`）——
否则模型路径会比纯计算路径更严或更松，两条路径的命中数不可比。
纯计算路径的 `hit_signals` 用的是 `signal_matches(nq, ns, terms)`，
模型路径这里也用同一个。

**一个模型信号只对应一个规范信号。** 否则模型报一次 "Java"
可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

**第 2 关验证的对象，必须与纯计算路径匹配的对象是同一份。**
这条最容易漏 —— 见 Step 0。

- [ ] **Step 0: 先把「匹配对象」统一成一份（口径的地基）**

纯计算路径的信号命中，算在**「原文 + 动作 + 技术」**拼起来的串上
（`judging.py` 的 `match_evidence` 就是这么拼的）。

模型路径若只拿 `raw_quote` 去验证，就有一个**系统性偏差**：
抽取阶段模型会把简历里出现过的技术整理进 `tech` 字段
（原文「用 Java 与 Spring Cloud 开发订单系统」，
`tech` 可能是「Java, Spring Cloud, MySQL」）。
于是「MySQL」在纯计算路径算命中、在模型路径算没命中 ——
**模型路径的命中数系统性地少于纯计算路径，分数系统性偏低。**
那不是模型的判断，是换了一套口径。

**做法：把拼串抽成一个函数，两条路径都调它。**

`backend/app/services/judging.py` 加：

```python
def evidence_haystack(evidence) -> str:
    """这条证据用于信号匹配的全部文本。

    **两条路径必须调同一个函数** —— 纯计算路径（`match_evidence`）
    与模型路径（`validate_citations`）匹配的对象一旦不同，
    命中数就会系统性偏差：那不是判断差异，是口径差异。

    拼三样：原文、动作、技术。抽取阶段模型会把原文里出现过的技术
    整理进 `tech`（原文「用 Java 与 Spring Cloud 开发订单系统」，
    `tech` 可能是「Java, Spring Cloud, MySQL」），
    纯计算路径认这些，模型路径也得认。
    """
    return " ".join(filter(None, [
        evidence.raw_quote, evidence.action or "", evidence.tech or "",
    ]))
```

`match_evidence` 改成调它，`validate_citations` 也调它。

**同时，提示词里必须把动作与技术给模型看** ——
不能要求模型去命中它没见过的文本。
（那不是「不许编造信号」的反面：不是不许编，是不许考它没看过的东西。）

所以 `build_judge_prompt` 的候选行要补上动作与技术：

```python
        if ev.action:
            head += f"｜动作 {ev.action}"
        if ev.tech:
            head += f"｜技术 {ev.tech}"
```

`map_signals` 的第三个参数由 `quote` 改名为 `haystack`，
取值改成 `evidence_haystack(...)`。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_model_judging.py` 末尾加：

```python
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import MatchedEvidence  # noqa: E402
from app.services.model_judging import (  # noqa: E402
    map_signals,
    reconcile,
    validate_citations,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(signals=None):
    return StructuredRequirement(
        req_code="R01", text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric={},
    )


def _cand(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导",
          quant=None):
    ev = EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role=role, action="", tech="", scale=None, result_quant=quant,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )
    return MatchedEvidence(
        evidence=ev, hit_signals=[], signal_count=0,
        is_recent=True, is_stale=False,
    )


def _model(items, verdict="满足", score=5, reasoning="x"):
    return ModelJudgement(
        evidence=[ModelEvidence(ev_code=c, counts=ok, hit_signals=list(h), why=w)
                  for c, ok, h, w in items],
        reasoning=reasoning, verdict=verdict, score=score,
    )


class TestMapSignals:
    """信号映射 —— 模型可以用自己的话说，但系统只认规范信号。"""

    def test_exact_signal_maps(self):
        kept, dropped = map_signals(["Java"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == ["Java"]
        assert dropped == []

    def test_own_wording_maps_to_canonical(self):
        """模型报 "Java"，要求信号是 "Java开发" → 映射到 "Java开发"。

        直接丢弃会把命中数算成 0，把满足判成未证明 —— 比纯计算还严。
        """
        kept, _dropped = map_signals(["Java"], ["Java开发"], "使用 Java 开发")
        assert kept == ["Java开发"]

    def test_unknown_signal_is_dropped(self):
        """模型报了个要求里没有的信号 → 丢掉（模型编的）。"""
        kept, dropped = map_signals(["Rust"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Rust"]

    def test_signal_not_in_quote_is_dropped(self):
        """信号映射得上，但原文里没有 → 丢掉（模型眼花了）。"""
        kept, dropped = map_signals(["Spring Cloud"], ["Spring Cloud"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Spring Cloud"]

    def test_empty_requirement_signals_drops_everything(self):
        kept, dropped = map_signals(["Java"], [], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Java"]

    def test_one_reported_signal_maps_to_one_canonical(self):
        """报一次不能映射到两个规范信号 —— 命中数会虚高。"""
        kept, _dropped = map_signals(
            ["Java"], ["Java开发", "Java语言"], "使用 Java 开发")
        assert len(kept) == 1


class TestValidateCitations:
    """第 1、2 关。"""

    def test_unknown_code_is_dropped(self):
        m = _model([("E99", True, ["Java"], "编的")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E99"

    def test_known_code_is_accepted(self):
        m = _model([("E01", True, ["Java", "Spring"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java", "Spring"]
        assert rejected == []

    def test_counts_false_is_rejected(self):
        m = _model([("E01", False, [], "技能栏列过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E01"
        assert "技能栏列过" in rejected[0]["why"]

    def test_hallucinated_signal_is_dropped_but_evidence_kept(self):
        """信号编造 → 丢掉那个信号，**证据本身保留**。

        证据可能是真的，只是模型眼花了。
        """
        m = _model([("E01", True, ["Java", "Rust"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java"]
        assert dropped[0]["signal"] == "Rust"

    def test_signal_not_in_requirement_list_is_dropped(self):
        m = _model([("E01", True, ["Redis"], "做过")])
        accepted, _rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted[0].hit_signals == []
        assert dropped[0]["signal"] == "Redis"

    def test_evidence_omitted_by_model_is_not_accepted(self):
        """模型没提到的证据，不算数 —— 不能默认接受。"""
        m = _model([])
        accepted, _rejected, _dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []


class TestReconcile:
    """对账 —— 不一致时采信锚定表。"""

    def test_agreement(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 5), "满足", 5)
        assert d["agreed"] is True
        assert d["note"] == ""

    def test_disagreement_records_difference(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 4), "满足", 5)
        assert d["agreed"] is False
        assert d["canonical_score"] == 5
        assert "锚定表" in d["note"]

    def test_state_score_mismatch_flagged_invalid(self):
        """满足却给了 2 分 → 记为无效，不抛。"""
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 2), "满足", 5)
        assert d["model_score_valid"] is False
        assert d["agreed"] is False

    def test_score_out_of_range_flagged_invalid(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 7), "满足", 5)
        assert d["model_score_valid"] is False
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'map_signals'`

- [ ] **Step 3: 实现校验与对账**

在 `backend/app/services/model_judging.py` 的 import 段补上：

```python
from app.services.anchors import AcceptedEvidence
from app.services.judging import effective_signals
from app.services.scoring import STATE_SCORE_RANGE
from app.services.vocabulary import normalize_for_match, query_terms, signal_matches
```

（`from app.services.scoring import STATE_SCORE_RANGE` —— `scoring.py` 不依赖任何
`app` 模块，导入不会成环。）

在文件末尾加：

```python
# ---------------------------------------------------------------- 校验


def map_signals(
    reported: Sequence[str],
    requirement_signals: Sequence[str],
    haystack: str,
) -> Tuple[List[str], List[str]]:
    """把模型报的信号映射回要求的规范信号，并验证原文命中。

    返回 (保留下来的规范信号, 被丢掉的模型原话)。

    **映射**：模型可以用自己的话说（报 "Java"，而要求信号是 "Java开发"），
    系统只认要求信号列表里的**规范写法** ——
    这样两条路径（纯计算 / 模型）的命中数才可比。

    **验证**：用与纯计算路径**同一个**匹配函数
    （`vocabulary.signal_matches`）。模型路径不比纯计算路径更严，
    也不比它更松 —— 否则「降级」会给出不同的命中数。

    **一个模型信号只对应一个规范信号。** 否则报一次 "Java"
    可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

    **`haystack` 必须是 `judging.evidence_haystack(evidence)`** ——
    即「原文 + 动作 + 技术」拼起来的整条，与纯计算路径匹配的对象同一份。
    只拿 `raw_quote` 验证会漏掉 `tech` 里的信号（抽取阶段模型把技术
    整理进了 `tech`），模型路径的命中数就会系统性偏少。

    映射不上 → 丢掉（模型编的）。
    映射上了但证据文本里命中不了 → 丢掉（模型眼花了）。
    """
    nq = normalize_for_match(haystack)
    terms = query_terms(nq)

    kept: List[str] = []
    dropped: List[str] = []

    for raw in reported:
        r = normalize_for_match(raw)
        if not r:
            continue
        mapped: Optional[str] = None
        for sig in requirement_signals:
            ns = normalize_for_match(sig)
            if not ns:
                continue
            # 映射：模型的说法与规范信号相关即可
            if not (signal_matches(ns, r) or signal_matches(r, ns)):
                continue
            # 验证：规范信号在引用的原文里命中不了 → 不是这条证据的证据
            if not signal_matches(nq, ns, terms):
                continue
            mapped = sig
            break
        if mapped is None:
            dropped.append(raw)
        elif mapped not in kept:
            kept.append(mapped)

    return kept, dropped


def validate_citations(
    model: ModelJudgement,
    candidates: Sequence[MatchedEvidence],
    requirement: StructuredRequirement,
) -> Tuple[List[AcceptedEvidence], List[Dict], List[Dict]]:
    """第 1、2 关：引用校验 + 信号校验。

    返回 (被采纳的证据, 被否决的证据, 被丢掉的信号)。

    **第 1 关只查 `ev_code`**：候选集里的每条证据在抽取阶段
    （`evidence.extract_evidence`）已经**逐字回查过简历**，
    找不到原文的直接剔除了。所以到判定层时逐字性已经保证。

    **第 2 关丢掉信号但不丢证据** —— 证据本身可能是真的，
    只是模型眼花了。把整条证据丢掉会白扣一档。
    """
    by_code = {m.evidence.ev_code: m for m in candidates}
    requirement_signals = effective_signals(requirement)

    accepted: List[AcceptedEvidence] = []
    rejected: List[Dict] = []
    dropped: List[Dict] = []

    for item in model.evidence:
        if item.ev_code not in by_code:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why or "模型引用了候选集之外的证据",
                "reason": "候选集里没有这条证据",
            })
            continue
        if not item.counts:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why,
                "reason": "模型不认为这条能证明本条要求",
            })
            continue

        quote = evidence_haystack(by_code[item.ev_code].evidence)
        kept, lost = map_signals(item.hit_signals, requirement_signals, quote)
        for raw in lost:
            dropped.append({
                "ev_code": item.ev_code,
                "signal": raw,
                "reason": "该信号在要求的信号列表里没有对应项，或原文里没出现过",
            })

        accepted.append(AcceptedEvidence(
            evidence=by_code[item.ev_code].evidence,
            hit_signals=kept,
        ))

    return accepted, rejected, dropped


# ---------------------------------------------------------------- 对账


def reconcile(
    model: ModelJudgement,
    canonical_state: str,
    canonical_score: Optional[int],
) -> Dict:
    """对账：模型说的与锚定表算的对不上时，采信锚定表。

    返回差异记录，落进检索轨迹。
    """
    allowed = STATE_SCORE_RANGE.get(model.verdict, set())
    score_valid = model.score in allowed

    agreed = (
        model.verdict == canonical_state
        and model.score == canonical_score
        and score_valid
    )

    note = ""
    if not agreed:
        note = (
            f"模型判断「{model.verdict}／{model.score} 分」与锚定表算出的"
            f"「{canonical_state}／{canonical_score} 分」不一致，已采信锚定表"
        )

    return {
        "model_verdict": model.verdict,
        "model_score": model.score,
        "model_score_valid": score_valid,
        "canonical_state": canonical_state,
        "canonical_score": canonical_score,
        "agreed": agreed,
        "note": note,
    }
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: PASS（37 + 16 + 3 = 56 条）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 408 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/model_judging.py backend/tests/test_model_judging.py
git commit -m "feat(判定): 四道校验与对账

**第 1 关（引用）只查 ev_code。** 候选集里的每条证据在抽取阶段
已经逐字回查过简历，找不到原文的直接剔除了 ——
到判定层时逐字性已经保证，不用再查一遍。

**第 2 关（信号）丢掉信号但不丢证据。** 证据本身可能是真的，
只是模型眼花了；整条丢掉会白扣一档。

**信号要映射回规范写法。** 模型可能用自己的话说（报 "Java"，
而要求信号是 "Java开发"），直接丢弃会把命中数算成 0，
把满足判成未证明 —— 比纯计算路径还严。

**验证用与纯计算路径同一个匹配函数**（signal_matches）——
模型路径不比纯计算路径更严，也不比它更松。
**一个模型信号只对应一个规范信号** —— 否则报一次 Java
可能映射到两个规范信号，命中数会虚高。

对账不一致时采信锚定表，差异记进轨迹。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

