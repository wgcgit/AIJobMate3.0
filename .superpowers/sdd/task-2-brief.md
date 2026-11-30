## Task 2: 候选集 —— 严格命中 ∪ 词面相似 Top-K；信号全集统一

**Files:**
- Modify: `backend/app/services/judging.py`
- Modify: `backend/tests/test_judging.py`

**Interfaces:**
- Consumes: Task 1 的 `AcceptedEvidence` 等
- Produces:
  ```python
  # judging.py
  SIMILAR_RECALL_K: int = 5

  def effective_signals(requirement: StructuredRequirement) -> List[str]: ...

  @dataclass
  class CandidateSet:
      strict: List[MatchedEvidence] = field(default_factory=list)
      similar: List[MatchedEvidence] = field(default_factory=list)
      @property
      def all(self) -> List[MatchedEvidence]: ...
      def codes(self) -> List[str]: ...

  def build_candidates(requirement, evidences, similar_k=SIMILAR_RECALL_K) -> CandidateSet: ...
  ```

**背景（实现者必读）：**

两件事。

**(a) 候选集 = 严格命中集 ∪ 词面相似 Top-K。**
`match_evidence` 用信号短语做**词面**匹配。信号是词表派生的复合短语时
（`Java开发`），简历写的是「使用 Java 与 Spring Boot 搭建下单链路」，
**一个候选都匹配不上** → 那条要求直接判未证明，模型连看的机会都没有。

两类都进模型，但**检索轨迹里分开记** —— 轨迹要诚实：用户要能看到
「哪些是搜到的、哪些是相似召回的、模型最终认了哪几条」。
相似召回**不是放宽标准** —— 它只把证据送到模型面前，模型仍然可以否掉它。

**(b) 信号全集必须只有一份。**
`match_evidence` 现在自己拼信号列表（`requirement.signals` +
门槛的 `required_signals`），模型路径也要用同一份 ——
否则同一次评分里「模型判的」和「降级判的」命中数会不一样。
抽成 `effective_signals(requirement)`，两边都调它。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_judging.py` 末尾加：

```python
class TestCandidateSet:
    """候选集 = 严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    信号是词表派生的复合短语（「Java开发」），
    简历写的是「使用 Java 与 Spring Boot 搭建下单链路」——
    严格匹配一个都命中不了，那条要求直接判未证明，模型连看都没机会看。
    """

    def test_strict_hit_goes_to_strict(self):
        req = _req(signals=["Java"])
        ev = _ev(quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [ev])
        assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
        assert cands.similar == []

    def test_similar_recall_when_strict_misses(self):
        """严格命中为空时，相似召回把「差一点」的证据捞回来。"""
        req = _req(signals=["Java开发"])
        ev = _ev(quote="使用 Java 与 Spring Boot 搭建下单链路")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert len(cands.similar) == 1
        assert cands.similar[0].evidence.ev_code == "E01"

    def test_similar_recall_does_not_duplicate_strict(self):
        """已经在严格命中里的证据不重复出现在相似召回里。"""
        req = _req(signals=["Java"])
        ev = _ev(quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [ev])
        assert "E01" not in [m.evidence.ev_code for m in cands.similar]

    def test_similar_recall_is_capped(self):
        req = _req(signals=["Java开发"])
        evs = [_ev(code=f"E{i:02d}", quote=f"使用 Java 搭服务 {i}") for i in range(1, 9)]
        cands = build_candidates(req, evs)
        assert len(cands.similar) <= SIMILAR_RECALL_K

    def test_unrelated_evidence_is_not_recalled(self):
        """毫不相干的证据不该被捞进来 —— 相似召回要有底线。"""
        req = _req(signals=["Kubernetes"])
        ev = _ev(quote="负责公司前台页面的 CSS 样式调整")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert cands.similar == []

    def test_all_keeps_strict_before_similar(self):
        req = _req(signals=["Java", "Kubernetes"])
        a = _ev(code="E01", quote="使用 Kubernetes 做编排")
        b = _ev(code="E02", quote="使用 Java 写服务")
        cands = build_candidates(req, [a, b])
        assert cands.codes()[0] == "E01"


class TestEffectiveSignals:
    """信号全集只有一份 —— 两条路径必须用同一份。"""

    def test_includes_requirement_signals(self):
        req = _req(signals=["Java", "Spring"])
        assert effective_signals(req) == ["Java", "Spring"]

    def test_includes_gate_required_signals(self):
        """门槛的正向信号也要算数 —— 否则门槛恒为「未提及」。"""
        req = _req(signals=["Java"], is_gate=True,
                   gate_rule={"required_signals": ["本科及以上学历"]})
        assert "本科及以上学历" in effective_signals(req)

    def test_no_duplicates(self):
        req = _req(signals=["Java", "Spring"], is_gate=True,
                   gate_rule={"required_signals": ["Java", "本科"]})
        sigs = effective_signals(req)
        assert len(sigs) == len(set(sigs))
```

并在该文件的 import 段加上：

```python
from app.services.judging import (  # noqa: E402
    SIMILAR_RECALL_K,
    build_candidates,
    effective_signals,
    judge_requirement,
    match_evidence,
)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py::TestCandidateSet -q
```
Expected: FAIL —— `ImportError: cannot import name 'build_candidates'`

- [ ] **Step 3: 实现 `effective_signals` 与候选集**

在 `backend/app/services/judging.py` 里，`match_evidence` 之前加上：

```python
def effective_signals(requirement: StructuredRequirement) -> List[str]:
    """这条要求判定时实际可用的信号全集。

    **两条路径必须用同一份。** 纯计算路径（`match_evidence`）与模型路径
    （把模型报来的信号映射回规范写法）如果用不同的信号列表，
    同一次评分里「模型判的」和「降级判的」会给出不同的命中数 ——
    那不是降级，那是换了一套口径。

    三部分：
    1. 词表回填的 `signals`（对齐阶段写的）
    2. 门槛的 `required_signals` —— 门槛项的正向信号也参与匹配，
       否则门槛要求的证据（如「本科学历」）永远匹配不上，门槛恒为「未提及」
    3. 能力名 —— 能力名直接出现在证据里也算命中
    """
    signals: List[str] = []
    for s in (requirement.signals or []):
        if s and s not in signals:
            signals.append(s)
    if requirement.is_gate and requirement.gate_rule:
        for s in requirement.gate_rule.get("required_signals") or []:
            if s and s not in signals:
                signals.append(s)
    cap = requirement.capability
    if cap and cap not in signals:
        signals.append(cap)
    return signals
```

把 `match_evidence` 里拼信号的那几行改成调用它：

```python
    signals = effective_signals(requirement)
    capability = normalize_text(requirement.capability or "")
    text = normalize_text(requirement.text)
```

（`capability` / `text` 那两行保留 —— 下面「要求原文出现在证据里」那个兜底还在用。）

在 `match_evidence` 后面加：

```python
# 相似召回的条数上限。
#
# 5 条是权衡出来的：太少救不回「差一点」的证据，
# 太多会把不相关的经历塞给模型，模型要一条条否，提示词也变长。
SIMILAR_RECALL_K = 5


@dataclass
class CandidateSet:
    """候选证据集 —— 送进模型判定的范围

    **两个来源，分开记**

    - `strict`：信号词面命中的（`match_evidence` 的结果）
    - `similar`：词面相似度召回的

    分开记是因为检索轨迹要诚实：
    用户要能看到「哪些是搜到的、哪些是相似召回的、模型自己否了哪些」。
    """

    strict: List[MatchedEvidence] = field(default_factory=list)
    similar: List[MatchedEvidence] = field(default_factory=list)

    @property
    def all(self) -> List[MatchedEvidence]:
        return self.strict + self.similar

    def codes(self) -> List[str]:
        return [m.evidence.ev_code for m in self.all]


def build_candidates(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    similar_k: int = SIMILAR_RECALL_K,
) -> CandidateSet:
    """组候选集：严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    信号是词表派生的复合短语（「Java开发」），
    简历写的是「使用 Java 与 Spring Boot 搭建下单链路」——
    严格匹配一个都命中不了，那条要求直接判未证明，模型连看都没机会看。

    相似召回把「差一点」的证据送到模型面前，模型仍然可以否掉它 ——
    候选集不是「放宽标准」，只是「把门开大一点，让模型自己判」。
    """
    strict = match_evidence(requirement, evidences)
    strict_codes = {m.evidence.ev_code for m in strict}

    query = normalize_for_match(requirement.capability or requirement.text)
    terms = query_terms(query)

    scored: List[Tuple[float, MatchedEvidence]] = []
    for ev in evidences:
        if ev.ev_code in strict_codes:
            continue
        hay = normalize_for_match(" ".join(filter(None, [
            ev.raw_quote, ev.action or "", ev.tech or "",
        ])))
        ratio = covered_ratio(query, hay, terms)
        if ratio <= 0:
            continue
        tr = ev.time_range or {}
        scored.append((ratio, MatchedEvidence(
            evidence=ev,
            hit_signals=[],
            signal_count=0,
            is_recent=bool(tr.get("recent_3y")),
            is_stale=bool(tr.get("all_before_5y")),
        )))

    # 排序：覆盖率高的在前；同分按 ev_code 排，保证可复现
    scored.sort(key=lambda pair: (-pair[0], pair[1].evidence.ev_code))
    similar = [m for _ratio, m in scored[:similar_k]]
    return CandidateSet(strict=strict, similar=similar)
```

并在该文件的 `from app.services.vocabulary import (...)` 里补上 `covered_ratio`：

```python
from app.services.vocabulary import (
    contains_signal,
    covered_ratio,
    normalize_for_match,
    normalize_text,
    query_terms,
    signal_matches,
)
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py -q
```
Expected: PASS（49 条 = 原有 38 + 并集口径 2 + 候选集 6 + 信号全集 3）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 309 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/judging.py backend/tests/test_judging.py
git commit -m "feat(判定): 候选集加相似召回，信号全集统一成一份

**候选集 = 严格命中 ∪ 词面相似 Top-K**，两类分开记进检索轨迹。

严格命中有个硬伤：信号是词表派生的复合短语（「Java开发」），
而简历写的是「使用 Java 与 Spring Boot 搭建下单链路」——
严格匹配一个都命中不了，那条要求直接判未证明。
有了模型之后，这一层不该在门口就把门关上。

相似召回不是放宽标准：它只把证据送到模型面前，
模型仍然可以逐条否掉，否掉的理由记进轨迹。

**信号全集抽成 effective_signals()**，纯计算路径与模型路径共用。
两边用不同的信号列表，同一次评分里「模型判的」和「降级判的」
命中数会不一样 —— 那不是降级，那是换了一套口径。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

