# Task 2 Report: signal 挂靠门槛旋钮（默认 1 = 基线不变）

**Status:** DONE
**Commit:** `e43adb8` feat(词表): signal 挂靠门槛旋钮 SIGNAL_ALIGNMENT_MIN_HITS（默认1=基线不变，波1 Task2）

（注：本文件原是上一波「候选集」Task 2 的报告（commit `d2f7632`），按本轮指示被本报告覆盖。）

## Files Changed
- `backend/app/core/config.py` — 新增 `SIGNAL_ALIGNMENT_MIN_HITS: int = 1`，注释块照 brief 逐字抄，位置紧跟 `EDU_NO_TIME_ANCHOR` 值行之后。
- `backend/app/services/vocabulary.py` — (1) import 块加 `from app.core.config import settings`（stdlib 之后，文件原本没 import settings）；(2) `_score_pool` 内 `if sig_hits:` → `if len(sig_hits) >= settings.SIGNAL_ALIGNMENT_MIN_HITS:`（一行，唯一改点）。
- `backend/tests/test_signal_alignment_min_hits.py` — 新增，4 个测试。

## TDD Evidence

**RED**（实现前跑新测试文件）：
```
FAILED tests/test_signal_alignment_min_hits.py::test_default_is_one_baseline_unchanged
FAILED tests/test_signal_alignment_min_hits.py::test_one_generic_hit_does_not_form_candidate_when_min_is_2
FAILED tests/test_signal_alignment_min_hits.py::test_two_hits_still_form_candidate_when_min_is_2
3 failed, 1 passed, 1 warning in 1.09s
```
失败形态与 brief 预测一致：`AttributeError: Settings(...) has no attribute 'SIGNAL_ALIGNMENT_MIN_HITS'`。min=1 行为那条预先通过（现状本就如此）。

**GREEN**（实现后同文件）：`4 passed, 1 warning in 0.45s`

**Focused**（新文件 + 词表/判定相关 8 个文件）：
`test_signal_alignment_min_hits / test_vocabulary / test_vocabulary_index / test_judging / test_vocab_signal_overrides / test_vocab_over_general_signals / test_vocab_contamination / test_gate_signals` ⇒ `178 passed, 1 warning in 3.31s`

**Full suite**：`828 passed, 6 warnings in 13.19s`（基线 824 + 新增 4 = 828，零回归）

## 与 brief 的偏差（均为「按实际代码调整」授权范围内的机械调整）

1. **`VocabularyService` 不存在** —— backend 全仓 grep 无此类；实际类是 `VocabularyIndex(entries=[...])`（`vocabulary.py:339`）。测试改用 `VocabularyIndex`。
2. **`TagEntry` 字段** —— `id: int`（不是 str）；无 `core` 字段（`norm_core` 由 `name_core(name)` 派生，剥掉尾缀「管理」后核心词是「绩效」）。构造改为 `id=1058, name="绩效管理", family_id="hr", synonyms=[], required_signals=["绩效","考核","结果"]`。
3. **≥2 命中测试的查询从「负责绩效考核结果复核」改成「负责考核结果复核」** —— 语义不变（≥2 条泛用命中在 min=2 时成立），原因：原查询含「绩效」，而「绩效」恰是该标签的 name 核心词 ⇒ name 路径先成立且分更高（可达 1.00 > signal 上限 0.95），`offer()` 按标签取最高分会把 signal 候选挤掉 ⇒ 原查询在任何阈值下都测不出 signal 路径。新查询命中「考核」「结果」恰 2 条、避开 name 核心词，测试注释里写明了这一点。
4. brief 测试里 import 的 `normalize_for_match` 实际未使用，删掉（避免无用 import）。
5. 四个测试名与断言语义逐字保留；monkeypatch settings 的写法与既有 `test_edu_no_time_anchor.py` 同款。

## Self-Review
- 完整性：setting + import + 一行改点 + 4 测试，全齐。
- 基线不变：默认 1 时 `len(sig_hits) >= 1` ⟺ `sig_hits` 非空，与原行为逐位等价；既有词表/判定测试全绿证实。
- YAGNI：无多余改动；注释块逐字照抄 brief。
- 测试输出干净：唯一 warning 是 pydantic class-based config 的弃用告警，来自 site-packages，RED 阶段就已存在，与本改动无关。
- 安全：staged 文件 secret 检查（`grep -iE "\.env$|\.key|\.pem|shots/|\.png$"`）无输出（exit 1 = 无匹配）；`.env` 未读未提交；显式路径 `git add`；commit 未夹带 `.superpowers/` 下与本任务无关的脏文件。
- 循环依赖：`config.py` 只 import pydantic_settings/functools/os/typing，`vocabulary.py` 反向引 settings 无环。
