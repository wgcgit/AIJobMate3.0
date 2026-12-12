### Task 2: signal 挂靠门槛旋钮（默认 1 = 基线不变）

**Files:**
- Modify: `backend/app/core/config.py`（`EDU_NO_TIME_ANCHOR` 设置块之后）
- Modify: `backend/app/services/vocabulary.py:475`（`if sig_hits:` 一行）
- Test: `backend/tests/test_signal_alignment_min_hits.py`

**Interfaces:**
- Produces: `settings.SIGNAL_ALIGNMENT_MIN_HITS: int`（默认 1）。Task 7 的实测脚本靠把它调到 2 量化影响；若实测通过则默认翻 2。
- 语义：signal 路径候选**只有命中条数 ≥ 该值才成立**；name / synonym 两条路径不受影响。

- [ ] **Step 1: 写失败测试**

```python
"""signal 挂靠门槛：命中条数 < SIGNAL_ALIGNMENT_MIN_HITS ⇒ 不产生 signal 候选 ✓

⚠️ 默认 1 ⇒ 与现状逐位一致（基线不变）；翻 2 是波 1 的口径活，实测通过才翻。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.services.vocabulary import VocabularyService, normalize_for_match


def _service():
    """一个只有「绩效管理」一个标签的最小词表 ✓（TagEntry 字段以 tag.py:246-262 为准）"""
    from app.services.vocabulary import TagEntry
    entry = TagEntry(
        id="1058", name="绩效管理", family_id="hr",
        synonyms=[], core="绩效管理",
        required_signals=["绩效", "考核", "结果"],
    )
    return VocabularyService(entries=[entry])


def test_default_is_one_baseline_unchanged():
    assert settings.SIGNAL_ALIGNMENT_MIN_HITS == 1


def test_one_generic_hit_forms_signal_candidate_when_min_is_1():
    svc = _service()
    cands, _trace = svc.search("对产品版本结果负责")     # 只命中泛用信号「结果」
    assert any(c.match_type == "signal" for c in cands)


def test_one_generic_hit_does_not_form_candidate_when_min_is_2(monkeypatch):
    monkeypatch.setattr(settings, "SIGNAL_ALIGNMENT_MIN_HITS", 2)
    svc = _service()
    cands, _trace = svc.search("对产品版本结果负责")
    assert not any(c.match_type == "signal" for c in cands)


def test_two_hits_still_form_candidate_when_min_is_2(monkeypatch):
    monkeypatch.setattr(settings, "SIGNAL_ALIGNMENT_MIN_HITS", 2)
    svc = _service()
    cands, _trace = svc.search("负责绩效考核结果复核")   # 命中「绩效」「考核」「结果」≥2
    assert any(c.match_type == "signal" for c in cands)
```

⚠️ `TagEntry` / `VocabularyService` 的构造签名以 `app/services/vocabulary.py:240-330` 实际代码为准调整（先 Read 那段再定测试构造参数）；语义不变：1 条泛用命中在 min=1 时成立、min=2 时不成立。

- [ ] **Step 2: 跑测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/test_signal_alignment_min_hits.py -q`
Expected: FAIL（`AttributeError: settings has no attribute SIGNAL_ALIGNMENT_MIN_HITS`）

- [ ] **Step 3: 最小实现**

`config.py`（紧跟 `EDU_NO_TIME_ANCHOR` 块之后）：

```python
    # ---- signal 路径挂靠门槛 ✓ ✓ ——
    # ⚠️ **默认 1 = 与现状逐位一致**（基线不变）✓ ✓
    # ⇒ 波 1 规则侧：泛用词 1 条命中就挂上标签是「挂错标签」的机制
    #   （「对产品版本结果负责」靠「结果」挂上「绩效管理」，`exp/vocab_signal_audit.py` 毒标签榜）
    # ⇒ 翻 2 之前必须先实测（exp/measure_alignment_threshold.py，波 1 Task 7）✓ ✓
    SIGNAL_ALIGNMENT_MIN_HITS: int = 1
```

`vocabulary.py`：确认已 `from app.core.config import settings`（没有就加）；把 `:475` 的

```python
            if sig_hits:
```

改为

```python
            if len(sig_hits) >= settings.SIGNAL_ALIGNMENT_MIN_HITS:
```

- [ ] **Step 4: 跑测试 + 全量（含既有词表/判定测试不许红）**

Run: `.venv/Scripts/python.exe -m pytest tests/test_signal_alignment_min_hits.py tests/test_vocabularies.py tests/test_judging.py -q`（文件名以 `ls tests/ | grep -i "vocab\|judg"` 实际为准）
Run: `.venv/Scripts/python.exe -m pytest -q` ⇒ 无 fail
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/config.py backend/app/services/vocabulary.py backend/tests/test_signal_alignment_min_hits.py
git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"
git commit -m "feat(词表): signal 挂靠门槛旋钮 SIGNAL_ALIGNMENT_MIN_HITS（默认1=基线不变，波1 Task2）"
```

---

