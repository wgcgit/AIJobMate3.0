# 收尾前最后一波 —— 修复报告（3 Important + 7 Minor）

> 派单：`.superpowers/sdd/last-fix-brief.md`
> 被审对象：`7721541`（终审修复波）
> 复审报告：`.superpowers/sdd/final-fix-review-report.md`
> 本报告：2026-12-01

复审结论：**还要再修 —— 3 Important、7 Minor**。
上一波的 7 条 Important 里 **5 条完全修对**（I-2 / I-3 / I-5 / I-6 + I-7 的实现），
**2 条只修一半**（I-1 的 a / b），而 **I-4 的降级路径引出一条新的 Important（N-1）**。

---

## 0. 这一波的原则

1. **不动判定语义** —— 「未对齐分支偏松」与「纯计算路径的检索范围窄」是**口径决策**，
   **控制器已拍：进 V3.2**。这一波只做「让它**看得见**、把话说**说准**」。
2. **同一件事只许一份实现** —— 降级文案用现成常量，不新造第二份；
   口径名只有一个来源（分组自带的 `source` 标记）。
3. 每条新用例都**先证明它在缺陷还在的代码上会红**。

**结果：纯计算路径的分数逐位不变 —— 57.871064467766125**（见 §3）。

---

## 1. N-1【Important】降级后 reason/missing 不自洽，且痕迹在页面上完全静默

### 改了什么

| 文件 | 改动 |
|---|---|
| `backend/app/services/judging.py` | 新增 `degrade_to_unproven(state, score, reason, missing)` —— **全仓一份实现**，返回 `("简历未证明", None, UNPROVEN_REASON, UNPROVEN_MISSING)`。文案用的是**现成的** `UNPROVEN_REASON` / `UNPROVEN_MISSING`，**没新造第二份** |
| `backend/app/services/analysis.py` | `_enforce_state_score` 的降级体改成调 `degrade_to_unproven` —— **状态、分数、文案一起降** |
| `backend/app/services/persistence.py` | 落库降级体同样调它；`Judgement` 行的 `reason`/`missing` 改用降级后的局部变量（以前写的是 `j.reason`/`j.missing`，**永远拿不到降级后的文案**） |
| `frontend/src/components/searchTrace.ts` | 白名单加 `state_score_degraded`（标签「一致性降级」） |
| `frontend/src/components/SearchTracePanel.vue` | 值翻成人话（`TRACE_VALUE_LABELS`） |

### 为什么必须改文案

只降状态不降文案，落库行就是：

| 字段 | 值 |
|---|---|
| state | 简历未证明 |
| score | null |
| reason | **有明确证据支持：主导，命中 4 项信号** |
| missing | **缺少可量化的成果或达标的规模证明** |

→ 报告页上状态、正文、缺失**三处自相矛盾**。

### 为什么痕迹必须进白名单

降级 note 进了 `result.notes` → `ReportSnapshot` 没有 notes 列 → **不落库**；
API 响应里没有 notes 字段 → **不进响应**；
唯一落库的 `state_score_degraded` **不在前端白名单里** → **页面不显示**。
⇒ 整件事**页面上一个字都没有**。

### 用例

- `tests/test_degradation_copy.py::TestTheDegradationRewritesTheCopy::test_the_aggregation_stage_degrades_the_copy_too`
- `tests/test_persistence_state_score.py::TestTheDegradationRewritesTheCopy::test_the_persisted_row_keeps_no_satisfied_tier_copy`
- `tests/test_persistence_state_score.py::TestTheDegradationRewritesTheCopy::test_the_degradation_trace_is_still_written`
- `tests/test_degradation_copy.py::TestTheUnprovenCopyHasOnlyOneImplementation::*`（两处降级用同一个函数）
- 前端 `tests/components/searchTrace.spec.ts::计数口径与降级痕迹要看得见::一致性降级要显示出来`

---

## 2. I-1(a)【Important】`counting_basis` 分辨不出「真词表细项」与「派生细项」

### 改了什么

**根因**：以前的口径名是拿「**有没有分组**」推出来的 ——
`COUNTING_BASIS_VOCAB if groups else COUNTING_BASIS_LEGACY`。
而空词表分支**也有分组**（派生短语）⇒ 被标成 `vocab_groups` ⇒
排障的人打开轨迹看到的是一个**假的**口径名。

**修法（一份实现）**：

1. 分组**自带来源标记** —— `counting_groups["source"]` = `vocab` | `derived`
   （`anchors.COUNTING_SOURCE_KEY` / `COUNTING_SOURCE_VOCAB` / `COUNTING_SOURCE_DERIVED`）；
   写分组的两个函数各自标自己的来源：
   `_counting_groups_of` → `vocab`，`_fallback_counting_groups` → `derived`；
2. `mark_counting_basis` **只认这个标记**，不许拿「有没有分组」去猜：
   - `derived` → `derived_groups`
   - `vocab` → `vocab_groups`
   - 有分组但没来源标记（**老数据**）→ `vocab_groups`（向前兼容）
   - 没有分组 → `legacy_flat_count`
3. 口径痕迹**跟分组写在同一个地方** —— `alignment.py` 写分组时顺手调
   `mark_counting_basis(r)`（**分组从哪来，这一层是唯一知道的**）；
   `compute_anchors` 里那次调用保留，作为「没走过对齐层的老数据」的兜底
   （同一个函数、幂等，不会漂）。

### 顺带解决的 M-F（8 条「简历未证明」一条都没留痕）

以前 `mark_counting_basis` 只在 `compute_anchors` 里调，
而判定层在未证明分支**提前返回** ⇒ 那 8 条**没有** `counting_basis`。
现在写在 `alignment.py`，**每一条走过对齐的要求都有**（无论判定落在哪一档）。

### 顺带解决的 M-B（旧口径兜底页面上完全看不见）

`counting_basis` 进前端白名单（标签「计数口径」），
值翻成人话：`vocab_groups` → 词表细项 / `derived_groups` → 派生细项（要求原文）/
`legacy_flat_count` → 旧口径（读不到分组）。
以前那条只有这一个键 → 白名单一个都不匹配 → **折叠面板整个不出现**。

### 用例

- `tests/test_counting_alignment.py::TestTheSourceOfTheCountingBatch::*`（3 条）
- `tests/test_counting_alignment.py::TestTheUnprovenItemsAlsoCarryTheBasis::*`（2 条）
- `tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_the_vocabulary_counting_is_recorded_too`
  —— ⚠️ **断言改了**：以前断言 `vocab_groups`（**那是错的**），现在断言 `derived_groups`。
- 前端 `tests/components/searchTrace.spec.ts::计数口径与降级痕迹要看得见::*`（3 条）

---

## 3. I-1(b)【Important】「口径只有一份」打了折扣 —— 改成实话

### 事实（复审实测）

两条对齐分支的**计数规则**是同构的（突变测试证明有牙齿），
但**细项批次不是同一批**：

| 分支 | 细项 `aspects` | 身份写法 `identity` |
|---|---|---|
| 挂靠成功 | 词表条目的 `required_signals` | 标签名 + 同义词 |
| 挂靠不上 | 要求原文派生的短语 | 能力名 |

同一条要求、同一段证据：挂上词表 → n=1 → **部分满足/2**；
挂不上 → n=2 → **满足/4** —— **差一档**，
而走哪条分支取决于**词表内容**（词表一改，分数跟着变）。

### 改了什么

统一改成：

> **计数规则只有一份；命中的细项批次各有来源，同一条要求走不同分支会差一档。**

改的地方：
- `anchors.py` 模块 docstring（:20）与 `mark_counting_basis` 的 docstring；
- `anchors.py` 的 `COUNTING_BASIS_*` 常量注释；
- `alignment.py` `_fallback_counting_groups` 的 docstring（原话是祈使句
  「两条分支的差别只应该有『命中集合从哪来』这一个」—— 读者会当成已做到）；
- `model_judging.py` `judge_requirement_with_model` 的 docstring；
- `docs/V3.1-交付状态.md`（两处）+ `docs/superpowers/plans/...` 的历史施工图标注；
- `.superpowers/sdd/progress.md`。

**没改的**：`judging.py:18/109/134` 那三处 ——
「信号全集同一份」「匹配对象同一个函数」这两条**是真的**。
**PRD 也不用改** —— PRD 新增的那段讲的是「判定用的信号全集 vs 计数单位」，
**没有**宣称两条路径的命中集合相同。

### 口径本身：留给 V3.2

复审明确说「**要不要让未对齐分支也用词表细项 / 或让未对齐要求不进分子** ——
这是一条**口径决策**，必须由控制器拍」。控制器决定：

| 问题 | 决定 |
|---|---|
| 未对齐分支偏松 | **进 V3.2**。这一波只做「让来源看得见」+ 把事实写进交付文档。**不许**为了让两条分支分数一样去改计数规则 |
| 纯计算路径的检索范围窄（M-E） | **进 V3.2**。与错挂整改耦合，要一起排 |

**登记位置**：`docs/V3.1-交付状态.md` §「没做的（明确记下来）」第 3、4 条；
`.superpowers/sdd/progress.md` 本波小节「这一波**没做**什么」。

---

## 4. Minor（7 条）

| # | 改了什么 |
|---|---|
| **M-A** | `judging.py` 的锚定表 docstring 与 PRD `:249` 的 s=1 行**逐字对齐**（补「命中信号 = 0（检索范围内有候选证据，但一条都没算数）」） |
| **M-B** | 旧口径兜底在页面上看得见（见 §2） |
| **M-C** | 「47.0 → 31.8 秒」的归因改软 —— **本轮自己比对了两份实测输出**（`model_serial.json` / `model_parallel.json`）：**21 条里 11 条判定细节有差异**（状态/分数变的是 R05/R10/R11 三条，`rejected`/`dropped_signals`/`model_score` 等还有 8 条不同），**采样范围内 R07 的 `sampling_fallback_error` 也不同** ⇒ 修复波报告里「采样范围内 4 条两次逐位相同」**是错的**。→ **15.2 秒里有多少是并行化、多少是模型波动，说不清** |
| **M-D** | `counting_basis` 三个值（见 §2） |
| **M-E** | **这一波不动**（口径决策）→ 写进交付文档「还没做 / 有风险」+ 台账，**留给 V3.2** |
| **M-F** | 未证明分支也留痕（见 §2） |
| **M-G** | 交付文档 4 处数字：① 命中信号合计 **26 → 25**（本波实测）；② 极差 **16.2 → 35.4 / 17.0**（16.2 是 Task 12 那次的数，**本波两次都更差**）；③ **65.68 有两个来源**（有词表+旧口径 / 空词表+派生细项 —— 逐条状态不同、加权贡献精确抵消）；④「口径只有一份」改成实话 |

**另有一条台账更正**：复审 grep 确认**终审对、修复波报告错** ——
`anchors.py` 里读 `item.signal_count` 的那个 `item` 是 **`AcceptedEvidence`**，
`signal_count` 是**那个类的 property**（`len(self.hit_signals)`），
**不是** `MatchedEvidence.signal_count`（`judging.py` 的普通字段）。
⇒ `MatchedEvidence` 的三个字段在生产里**确实是死字段** ⇒ 台账 #3 改成**完全失效**。
修复波报告里那句已更正（`final-fix-report.md` §6 第 6 条）。

---

## 5. 实测

| 指标 | 值 | 说明 |
|---|---|---|
| **纯计算路径分数** | **57.871064467766125** | 与修复波测的**同一个数** ⇒ 这一波**没碰计数规则** |
| 覆盖度 | 0.6400274160383824 | 同上 |
| 命中信号合计 | **25** | 旧文档写 26，**已更正** |
| 「简历未证明」条数 | 8 | 与上一波一致 |
| 后端测试 | **659 通过** | +10 |
| 前端测试 | **57 通过** | +3 |

命令：

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --pure --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm14/pure_last.json
```

**模型路径本轮没跑**（配额有限，且这一波不涉及模型行为）。

---

## 6. 变异复现（每条新用例都先证明它在缺陷还在的代码上会红）

| 退回的缺陷 | 变红的用例 |
|---|---|
| 降级不改文案（`analysis.py` + `persistence.py` 同时退回） | `test_the_aggregation_stage_degrades_the_copy_too`、`test_the_persisted_row_keeps_no_satisfied_tier_copy` —— **2 failed, 7 passed** |
| `alignment.py` 不写 `source` 标记 + 不写口径痕迹 | `test_the_aligned_branch_marks_the_vocabulary_source`、`test_the_fallback_branch_marks_the_derived_source`、`test_an_unproven_aligned_item_carries_the_basis`、`test_an_unproven_item_in_the_empty_vocabulary_branch_carries_the_basis`、`test_the_vocabulary_counting_is_recorded_too` —— **5 failed, 13 passed** |
| 前端白名单去掉 `counting_basis` / `state_score_degraded` | 3 条前端新用例**全红** —— **3 failed, 7 passed** |

每次变异后都立刻恢复，恢复后重跑**全绿**。

---

## 7. 没解决的（如实记）

1. **两条口径决策**（未对齐分支偏松 / 纯计算路径的检索范围窄）→ **V3.2**（见 §3）。
2. **端到端 90 秒目标、端到端超时与重试、降级阶梯 ① 死代码** —— 上一波就记了，**没动**。
3. **词表/检索那一波的两笔债**（`covered_ratio` 方向反了、细项串味）—— 没动。
4. **模型路径的耗时归因** —— 本轮没跑模型路径，**没有新的对照数据**；
   上一波那两次的结论已按 M-C 改软。
