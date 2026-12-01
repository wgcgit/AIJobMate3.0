# 终审修复波 —— 修复报告

> 派单：`.superpowers/sdd/final-fix-brief.md`
> 终审报告：`.superpowers/sdd/final-review-report.md`（7 Important + 12 Minor）
> 台账：`.superpowers/sdd/progress.md`（本波追加了一节）
> 日期：2026-12-01
> **后端 610 → 649 通过；前端 43 → 54 通过。**

## 0. 一句话

7 条 Important 全部修完、9 条 Minor 全部处理完、5 条 PRD 澄清落到 PRD 原文；
**没做的**只有三件（端到端 90 秒目标、「超时按失败处理并允许重试」、降级阶梯 ① 步），
理由都写在 §6。

---

## 1. 逐条：改了什么、为什么

### I-1(a) 空词表分支静默退回旧口径

**位置**：`backend/app/services/alignment.py`（`align_requirements` 的空索引分支）

**缺陷**：词表为空（没跑过 seed / seed 失败）时，那个分支**不写 `search_trace`**
→ 判定层读不到计数分组 → `anchors.count_hit_signals` 退回旧口径（命中数 = 命中集合的大小）
→ **同一份简历，词表有没有 seed，分数不一样**，而且**没有任何痕迹**。

**改法**：空词表分支也写 `search_trace`，字段名与形状照着
`vocabulary.SearchTrace.to_dict()` 手写一份（`query` / `family_filter` /
`total_in_family` / `total_in_table` / `fallback_used` / `notes` / `candidates`），
并把 `COUNTING_GROUPS_KEY` 的计数分组带下去。
—— 前端的「展开查看检索范围」（I-6）与排障时读轨迹的人都在按那套字段读，
字段名必须一致。

**顺带**：判定层现在**每次落档都记一次口径**：
`anchors.mark_counting_basis()` 在 `search_trace` 里写
`counting_basis` = `vocab_groups`（按词表分组数）或 `legacy_flat_count`（读不到分组 → 旧口径）。
**退没退回旧口径从此看得见**，不再静默。
（终审的建议是「改成显式告警」；落成轨迹键而不是抛异常，是因为
抛异常会让整份分析失败 —— 用户什么都看不到。）

### I-1(b) 两条对齐分支的计数规则不同构

**位置**：`backend/app/services/alignment.py::_fallback_counting_groups`

**缺陷**：未对齐分支的 `aspects` = `r.signals + 门槛正向信号 + [能力名]`，
`identity` = 空 —— 于是**门槛信号被当成证据细项**、**能力名被当成细项**。
同一条要求、同一段证据，挂靠到词表反而掉一档。

**改法**：未对齐分支与 `_counting_groups_of` **同构** ——
门槛信号不计入细项（它是「门槛三态」的输入，不是能力细项），
能力名归 `identity`（身份写法合成一项）。

⚠️ **口径只有一份，命中集合各有来源** —— 这两件事要分开说：

| | 细项从哪来 | 身份写法从哪来 |
|---|---|---|
| 挂靠成功 | 词表条目的 `required_signals` | 标签名 + 同义词 |
| 挂靠不上 | 要求原文派生的短语 | 能力名 |

改完之后**计数规则同构**（同一个命中集合，两条分支数出来的项数一样，
有用例钉住）；但**命中集合来源不同**是事实 ——
未对齐分支的派生信号就是要求原文，证据里引用了要求原文就算命中，
所以两条分支**给同一条要求同一段证据仍可能给出不同的 n**。
这是设计，不是口径分裂。

### I-2 门槛「未提及」的项进了 S 的分子

**位置**：`backend/app/services/scoring.py::aggregate`

**缺陷**：`judged_idx` 只看 `state != "简历未证明"`，**不看 `gate_state`** ——
一条「满足/4」但门槛三态是「未提及」的项，照样贡献分子的全部权重。
探针实测（`D:/tmp/fr/probe_gate_numerator.py`）：`judged=['R15']`、分数 **75.0**。

**改法**：新增 `_is_unmentioned_gate()`，`judged_idx` 同时排除
「门槛且 `gate_state` 缺省或为『未提及』」的项。

⚠️ **分母没动**：PRD §聚合与护栏第 1 条「覆盖度分母固定用全量权重」——
分母一直是 `Σ_all w_i`，**没碰**。C 的分子少这一项（它不再算「已判定」）。
（终审报告的 M-2 说「文档把分母写反了，代码是对的」—— 本波改的是**文档**。）

### I-3 采样中位数只换分数，文案 / 缺失点 / 命中口径留在基线轮

**位置**：`backend/app/services/analysis.py`、`backend/app/services/stability.py`

**缺陷**：落中位数时只改 `j.score` 与 `j.state`，理由 / 缺失点 / 命中口径 / 引用
**仍是基线轮的那一份** → 报告里出现
「部分满足 1 分」配满足档的文案、「部分满足 1 分」配未证明档的文案，
以及与新分数对不上的命中口径 —— **三处自相矛盾**。

**改法**：
1. `stability.run_stability` 新增可选出参 `outcome_sink` ——
   把**中位数那一轮的完整判定结果**（`JudgementOutcome`）交回调用方。
   取哪一轮：**合并顺序里第一个分数等于中位数的、且算出了完整结果的那一轮**
   （基线轮复用基线分数、不重算 → 那一轮没有完整结果；
   中位数若就等于基线分，调用方那边分数没变，也就不需要替换）。
   **函数签名只加可选参数，返回值不变** —— 现有调用方（与测试）不受影响。
2. `analysis.py` 新增 `_adopt_sampled_outcome()` ——
   **整套替换**：状态、分数、理由、缺失点、命中数、引用、门槛三态、检索轨迹。
3. 新增 `_merge_search_trace()` —— 采样轮的轨迹**不许冲掉**主判定路径的降级标记
   （`judge_path` / `fallback_error` / `sampling_fallback_error`）。

### I-4 落库校验器「强制检查」从来没被调用过

**位置**：`backend/app/services/analysis.py`、`backend/app/services/persistence.py`

**缺陷**：PRD §三态判定写的是「state 与 score 一一对应，**落库校验器强制检查**」。
但 `scoring.validate_state_score` **在生产路径上一次都没被调用** ——
只有测试在调。`analysis.py` 那句「否则落库校验器会拦下」的注释，
引用的是一个**不存在的守卫**。

**改法**：两处接上（**都是降级，不是抛异常**）——
① 聚合之前（`analysis.py::_enforce_state_score`）：聚合用的就是这些 state/score，
不匹配的话分数与档位是按一份自相矛盾的数据算出来的；
② 落库时（`persistence.persist_analysis`）：最后一道，写进 `Judgement` 行之前。

### I-5 纯计算路径「命中 0 项」的文案方向写反

**位置**：`backend/app/services/judging.py::_build_reason` / `build_missing` / `compose_reason`

**缺陷**（探针 `D:/tmp/fr/probe_zero_pure2.py` 实测）：

```
n= 0 state= 部分满足 score= 1
reason  : 有相关经历，但只命中 0 项信号，证据不足      ← 「只命中 0 项」读起来像「什么都没找到」
missing : 缺少第二个证据信号                          ← 事实是一个都没有
```

**改法**：命中数为 0 时走「检索范围内找到 N 条相关经历，但都不足以证明本条要求」
（`_rejected_note`），缺失点走「缺少能直接证明本条要求的相关描述」；
`judge_requirement` 把候选证据条数（`len(matched)`）作为 `rejected_count` 传下去，
**纯计算路径与模型路径同一句话**。

### I-6 「可展开查看检索范围」——PRD 承诺了三处，报告页一处都没有

**位置**：后端 `app/schemas/analysis.py`（`GateItem`）、`app/api/v1/analysis.py`
（`build_report_response`）；前端 `src/api/analysis.ts`、
`src/components/searchTrace.ts`（新增）、`src/components/SearchTracePanel.vue`（新增）、
`src/views/analysis/Report.vue`

**缺陷**：PRD 在**三处**承诺这句话（门槛清单「未提及」项、判定「未证明」项、
门槛清单表格行），报告页**一个都没有**。判定项早就带 `search_trace` 了，
**门槛项没带** → 用户点开「不可投」那条，看不到它检索了什么。

**改法**：
1. 后端：`GateItem` 加 `search_trace`，`build_report_response` 把它带上去。
2. 前端：新增折叠面板组件，**门槛清单与证据矩阵两处都放**。
3. **白名单**（`src/components/searchTrace.ts`）：
   只有 `query` / `family_filter` / `total_in_family` / `total_in_table` /
   `fallback_used` / `notes` / `candidates[tag_name, match_type, matched_on,
   synonyms_checked, synonym_hits]` 能进面板。
   **白名单，不是黑名单** —— 以后 `search_trace` 多加一个键，默认不渲染。
   `model_reasoning_raw`（含禁词的模型原文）与 `accepted_detail[].why`
   **一个字都不渲染**，有用例钉住。

### I-7 采样轮并行化（只做安全的那一半）

**位置**：`backend/app/services/stability.py::run_stability`

**改法**：只并行「扰动轮」（第 2..n 轮）——
它们**互不依赖**（每一轮只由自己的 seed 决定扰动）。
基线轮（零模型调用）必须先跑完；「边界加采」那一段依赖中位数，必须留串行。
**合并永远按 seed 顺序串行做** → 中位数与 `item_scores` 的顺序与串行跑时逐位相同。

**并发度封顶 2**（`SAMPLING_PARALLEL_WORKERS = 2`）：
逐项判定阶段才是 8 路并发；**这把 key 与另外两个项目共用**，
在飞请求上去了就是别人的限流。

**没做**（控制器拍板）：端到端截止时间、「超时按失败处理并允许重试」。
见 §6。

### Minor（9 条）

| # | 落点 | 做了什么 |
|---|---|---|
| **M-1** | `backend/app/services/model_judging.py` 的 docstring + `docs/V3.1-交付状态.md` | 「两条路径口径必须完全一致」→ 改成实话：**共用同一张锚定表、同一个计数函数；命中集合各有来源**。⚠️ `judging.py:18/109/134` **没动**（那三处是真的） |
| **M-2** | `docs/V3.1-交付状态.md` §5 走查表 | 「未提及的门槛项**不进分母**」→ PRD 原话「**计入全量分母**（要求确实未被证明），**但不进入分子**」 |
| **M-3** | `docs/V3.1-交付状态.md` D 行 | 57.87 补一句「**系错挂未修时的数，不是基线**；在这句话加上之前，不要在任何对外材料里引用 57.87」 |
| **M-4** | `docs/superpowers/plans/2026-11-30-per-item-model-judging.md` 头部 | 标「**非规范、不要照抄**」，并列出三处已与生产代码失同步的片段 |
| **M-5** | `backend/app/services/judging.py::build_candidates` | docstring 改成实际查询串（`requirement.capability or requirement.text`） |
| **M-6** | `backend/tests/test_judging.py::TestCandidateSet` | 被证伪的说法（`signal_matches(证据原文, "java开发") == True`）改掉 |
| **M-7** | `backend/tests/test_anchors.py` | 删掉未使用的 `import pytest` |
| **M-9** | `backend/app/services/judging.py` | 五处硬编码的未证明文案 → 收成**三个常量**（`UNPROVEN_REASON` / `UNPROVEN_MISSING` / `MISSING_ZERO_HITS`） |
| **M-11** | `backend/tests/test_anchors.py` | 补 3 条断言：非默认 `required_signals_hit`、旁观+无近期 → s=1、`scale_meets` 的数字比较分支 |

**台账 14 条**的收尾见 `.superpowers/sdd/progress.md` 本波那一节
（#2 / #10 / #13 复核后标失效；**#3 只算部分失效** —— 见下；
#5 / #12 记进交付文档；#4 / #14 留给 V3.2 并写进交付文档）。

---

## 2. 每条新用例的红输出

规则：**先退回缺陷 → 跑 → 记下红的原文 → 立刻恢复**。
原始输出在 `D:/tmp/aijm14/red_*.txt`。

### 2.1 I-1(a)/(b) —— `D:/tmp/aijm14/red_I1.txt`

```
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_empty_index_writes_the_counting_groups
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_empty_index_keeps_the_new_counting_rule
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_the_legacy_fallback_is_visible_in_the_trace
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_the_vocabulary_counting_is_recorded_too
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_the_basis_key_lives_in_anchors
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_capability_goes_to_identity_not_to_aspects
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_gate_signals_are_not_aspects
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_two_branches_count_the_same_hit_set_the_same_way[hits2]
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_two_branches_count_the_same_hit_set_the_same_way[hits3]
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_a_gate_signal_alone_counts_zero_in_both_branches
10 failed, 3 passed, 1 warning in 3.34s
```

（`hits0` / `hits1` 两组在缺陷还在时也是绿的 —— 那两组命中集合在两条分支下**碰巧**数得一样。
用例保留它们是为了**锁住同构判据**，不是为了复现缺陷。）

### 2.2 I-2 —— `D:/tmp/aijm14/red_I2.txt`

```
FAILED tests/test_scoring.py::TestAggregate::test_unmentioned_gate_with_a_satisfied_state_does_not_enter_the_numerator
1 failed, 39 passed in 0.60s
```

### 2.3 I-3 —— `D:/tmp/aijm14/red_I3.txt`

```
FAILED tests/test_pipeline.py::TestSampledMedianAdoption::test_the_whole_landing_follows_the_median
1 failed, 2 passed, 53 deselected, 1 warning in 3.74s
```

红的原文（节选）：

```
E       AssertionError: 模型推理：桩模型：采纳 E01，逐条核对了候选证据
E         有明确证据支持：主导且有量化成果，命中 5 项信号
E       assert '都不足以证明本条要求' in '模型推理：……\n有明确证据支持：主导且有量化成果，命中 5 项信号'
```

—— 正是「换了分数、文案没换」。

### 2.4 I-4 —— `D:/tmp/aijm14/red_I4.txt`

```
FAILED tests/test_persistence_state_score.py::TestStateScoreIsCheckedOnPersist::test_a_mismatched_judgement_is_degraded_not_written_as_is
FAILED tests/test_persistence_state_score.py::TestStateScoreIsCheckedOnPersist::test_the_degradation_leaves_a_trace
2 failed, 2 passed, 6 warnings in 6.04s
```

### 2.5 I-5 —— `D:/tmp/aijm14/red_I5.txt`

```
FAILED tests/test_judging.py::TestPurePathZeroHitsCopy::test_the_reason_says_the_evidence_was_found_but_did_not_count
FAILED tests/test_judging.py::TestPurePathZeroHitsCopy::test_the_missing_point_is_not_the_second_signal
FAILED tests/test_judging.py::TestPurePathZeroHitsCopy::test_the_pure_path_uses_the_same_sentence_as_the_model_path
3 failed, 69 passed, 1 warning in 3.18s
```

### 2.6 I-6 —— 前端 `D:/tmp/aijm14/red_I6.txt` / 后端 `D:/tmp/aijm14/red_I6_backend.txt`

前端（把 `<search-trace-panel>` 从报告页摘掉）：

```
× 证据矩阵里每一条都要能展开查看检索范围 18ms
× 门槛项也要能展开查看检索范围 12ms
Tests  2 failed | 21 passed (23)
```

后端（把 `search_trace=j.search_trace` 从 `GateItem` 构造里摘掉）：

```
FAILED tests/test_report_response.py::TestGateItemCarriesTheSearchTrace::test_gate_item_carries_the_search_trace
1 failed, 1 passed, 22 deselected, 1 warning in 3.58s
```

### 2.7 I-7 —— `D:/tmp/aijm14/red_I7.txt`

把 `SAMPLING_PARALLEL_WORKERS` 临时改成 1（退回串行）：

```
FAILED tests/test_stability.py::TestParallelSampling::test_the_two_perturbation_rounds_really_run_at_the_same_time
FAILED tests/test_stability.py::TestParallelSampling::test_at_most_two_rounds_are_in_flight
2 failed, 2 passed, 32 deselected, 1 warning in 13.32s
```

红的原文（节选）：

```
app\services\stability.py:355: in run_stability
    rounds = [do_round(seed) for seed in perturb_seeds]
...
E       assert 1 == 2          ← 在飞轮数峰值
```

（`test_the_median_is_identical_with_and_without_parallelism` 在串行下**也是绿的** ——
它钉的是「并行不改变算法」这条不变量，本来就该在两边都绿。）

---

## 3. PRD 原文的改前 / 改后

文件：`V3.1 PRD：JD 与简历匹配度评分.md`（5 处，全部按 `D:/tmp/aijm14/prd-patch-draft.md` 落）

### 补丁 1 —— §三态判定状态表：「部分满足」补「命中 0 条但检索范围内有候选证据」

```diff
-|部分满足|命中 required_signals = 1 条；或命中 ≥2 但角色为旁观；或命中 ≥2 但使用时间在 3–5 年前（时效问题）|1—2|
+|部分满足|命中 required_signals = 1 条；或命中 = 0 条但等价检索范围内存在候选证据（判定后都不足以证明）；或命中 ≥2 但角色为旁观；或命中 ≥2 但使用时间在 3–5 年前（时效问题）|1—2|
```

### 补丁 2 —— §三态判定状态表：「简历未证明」的边界收紧为「检索为空」+ 加一段说明

```diff
-|简历未证明|完成等价检索后仍无任何对应证据|不参与打分|
+|简历未证明|完成等价检索后，**检索范围内没有任何候选证据**|不参与打分|
+
+「简历未证明」与「部分满足」的边界：**检索范围内没有候选证据**才是未证明；
+检索到了候选证据、但经逐项判定后一条都不足以证明的，是「部分满足」，
+按 §五档锚定表落 s=1（贡献 0、计入覆盖度分母 J）。
+理由：未证明的语义是「简历里没有」，检索到了却没算数是「有，但没证明」，
+两者的用户含义不同；后者若算作未证明，该项就完全不进 J，
+覆盖度会被压到 0.60 地板以下，整份报告连分数都不出。
```

⚠️ **这是本波唯一与原文字面冲突的一处** —— 原文「完成等价检索后仍无任何对应证据」
读起来也包含「检索到了但都不足以证明」的情形。改后的措辞把边界写死，
并写明**为什么**要这么分（未证明 = 简历里没有；检索到了却没算数 = 有，但没证明）。

### 补丁 3 —— §五档锚定表 s=1 行补「命中 = 0」

```diff
-|1|命中信号 ≤1 且无近期接触证据；或全部证据来自 5 年前；或角色=旁观且无主导/参与动作证据|证据存在但基本不构成当前能力证明|
+|1|**命中信号 = 0**（检索范围内有候选证据，但一条都没算数）；或命中信号=1 且无近期接触证据；或全部证据来自 5 年前；或角色=旁观且无主导/参与动作证据|证据存在但基本不构成当前能力证明|
```

### 补丁 4 —— §三态判定：新增「命中信号数按『能力』计，不按『写法』计」（状态表与锚定表之间）

```diff
+**命中信号数按「能力」计，不按「写法」计。**
+
+- 同一个能力的多种写法只算一项 —— 「是不是同一个写法」按与信号匹配**相同的归一化规则**判
+  （大小写、空白折叠、括号转半角），因此 `Python` 与 `python` 是同一个写法。
+- 标签名与同义词指向**同一个能力**，合成**一项**（不是每种写法各一项）。
+- 一个信号**既是细项又是身份写法**时，命中它按细项算一项，**身份项不再另计**。
+- **不按子串关系合并**：`MySQL建表` 与 `MySQL` 是**两个能力**（一个是具体动作，一个是通用能力），
+  两者都命中时算两项。
+- 判定用的信号全集（参与匹配的写法）与**计数单位**是两回事：
+  集合里的多种写法都要参与匹配（等价检索路径），但计数时同一个能力只算一项。
```

### 补丁 5 —— §分支与失败处理：模型输出与锚定表不一致**不算判定失败**

```diff
 |引用不在原文|该条降级为推测或不渲染|不计入分数|
+|模型输出与锚定表不一致（如「满足」但它自己给的证据一条都没算数）|**不判失败**：按锚定表落档，差异记入对账|不提示；受影响条目的轨迹里可见判定依据|
```

---

## 4. 实测数字（改前 / 改后）

测量命令（**只读快照，绝不写回**）：

```
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
    [--pure] --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out <out.json>
```

### 4.1 纯计算路径（0 次模型调用）

| 指标 | 改前 | 改后 |
|---|---|---|
| 分数 | 57.871064467766125 | **57.871064467766125（逐位相同）** |
| 覆盖度 | 0.6400274160383824 | **0.6400274160383824** |
| 档位 | 一般 | **一般** |
| 21 条逐条状态 | — | **逐条相同** |

**为什么没变**：这份快照 21 条里只有 **R16 一条未对齐**，而它是「简历未证明」
→ 命中数为 0 → 计数口径对它没有影响。I-1(b) 的效果在**有命中的未对齐项**上才显形
（见 §5）。

⚠️ **57.87 不是基线**（M-3）：它系错挂未修时的数。

### 4.2 模型路径（29 次调用，无配额报错）

| 指标 | 串行（对照） | 并行（2 路） |
|---|---|---|
| 分数 | 22.494110087813237 | 33.09595202398801 |
| 覆盖度 | 0.6400274160383824 | 0.6400274160383824 |
| 档位 | 一般 | 一般 |
| **判定+采样阶段耗时** | **47.0 秒** | **31.8 秒（−15.2 秒 / −32%）** |
| 模型调用数 | 29 | 29 |

> ⚠️ **两次的分数差不是并行化造成的。**
> 21 条里只有 **R05 / R10 / R11** 三条不同，且这三条**不在采样范围内**
> （采样范围 = must 项 + 权重前三 = R07 / R15 / R16 / R17），
> 它们的分数来自**基线轮** → 是**模型输出波动**。
> **采样范围内的 4 条两次逐位相同** —— 与「并行只改调度、不改算法」一致。

### 4.3 端到端

| 指标 | 数值 | 说明 |
|---|---|---|
| 全流程（未复用快照） | **146.5 秒** | Task 11a 那次实测；**本波没有重跑**（派单给模型路径的额度是 2 次，两次都用在判定+采样阶段的对照上了） |
| 判定+采样阶段 | **47.0 → 31.8 秒** | 并行化后的实测 |
| 剩余大头 | 约 **100 秒** | **结构化 + 证据抽取**（两个模型调用）—— 本波**不许碰**这两步 |
| PRD 目标 | 90 秒（端到端 95 分位） | **未达成** |

---

## 5. I-1(b) 的逐项状态对照

### 5.1 这份快照（21 条）

| 要求 | 改前 状态/分数 | 改后 状态/分数 | 变了？ |
|---|---|---|---|
| R01 / R02 / R03 / R04 | 满足/4 · 部分满足/2 · 未证明 · 未证明 | 同左 | 否 |
| R05 / R06 / R07 | 满足/3 · 满足/3 · 满足/4 | 同左 | 否 |
| R08 / R09 | 部分满足/2 · 部分满足/2 | 同左 | 否 |
| R10 / R11 / R12 | 满足/5 · 满足/5 · 满足/5 | 同左 | 否 |
| R13 / R14 | 满足/4 · 满足/4 | 同左 | 否 |
| R15 | 部分满足/2 | 同左 | 否 |
| R16 | **简历未证明**（**唯一未对齐的一条**） | 同左 | 否（命中数 0 → 口径对它无影响） |
| R17 / R18 / R19 / R20 / R21 | 未证明 ×5 | 同左 | 否 |

**21 条逐条相同，总分逐位相同。**

### 5.2 缺陷真正显形的地方（终审探针 `D:/tmp/fr/probe_asym.py`）

同一条要求「具备三年以上互联网后端开发经验」+ 同一段证据，
分别走「挂靠到词表」与「挂靠不上」两条分支：

| | 改前：细项组 | 改前：身份组 | 改前 n | 改前状态/分数 | 改后：细项组 | 改后：身份组 | 改后 n | 改后状态/分数 |
|---|---|---|---|---|---|---|---|---|
| 挂靠成功 | 接口开发 / 服务端实现 / 性能优化 | 后端开发 / backend | 1 | 部分满足 / 2 | 同左 | 同左 | 1 | 部分满足 / 2 |
| **挂靠不上** | 具备三年以上互联网后端开发经验 / 三年以上互联网后端开发经验 / 后端开发 | **（空）** | **3** | **满足 / 4** | 具备三年以上互联网后端开发经验 | **后端开发** | **2** | 满足 / 4 |

- **改前**：门槛信号被当成细项、能力名被当成细项 → n 被抬高到 3。
- **改后**：计数规则与对齐分支**同构**（门槛信号不是细项、能力名归身份）。
- ⚠️ **两条分支的 n 仍不同（1 vs 2）** —— 因为**命中集合来源不同**：
  未对齐分支的派生信号就是**要求原文**，证据里引用了要求原文就算命中；
  对齐分支的细项是词表标签的 `required_signals`，这段证据**一个都没命中**。
  **这是设计，不是口径分裂** —— 但它说明「挂靠不上」时判定偏松，
  要不要收紧是**一条口径决策**，本波没做（记进 §6）。

---

## 6. I-4 第一问：「state ↔ score 对不上时怎么办」——我的取舍

**问题**：PRD 说「落库校验器强制检查」，但没写**不匹配时该干什么**。
三个选择：

| 选项 | 后果 | 判断 |
|---|---|---|
| **抛异常** | 整份分析失败，用户看到「分析失败」，**什么都拿不到** | ❌ 不选 |
| **原样落库** | 报告里出现「部分满足 1 分」配满足档文案这类自相矛盾 | ❌ 不选（这就是今天的现状） |
| **降级**（选中） | 丢掉这条的分数（state → 简历未证明，score → null），**报告仍然出得来** | ✅ 选它 |

**具体怎么降级**：

1. **不匹配的那一条**：`state = "简历未证明"`、`score = null`，
   在 `search_trace` 里写 `state_score_degraded`（说明原值是什么、为什么降）。
2. **别的条目不受影响**：只降级那一条，整份报告照常出。
3. **降级要留痕**：不留痕的话事后没人知道这一条被改过。
4. **两处都查**：
   - **聚合之前**（`analysis.py`）：聚合用的就是这些 state/score，
     不匹配的话分数与档位是按一份自相矛盾的数据算出来的 → 先修好再聚合；
   - **落库时**（`persistence.py`）：最后一道防线 —— 老数据、老路径、
     将来新加的写入点都在这里兜住。
5. **为什么不选「抛异常」**：用户的诉求是「拿到一份报告」。
   一条判定自相矛盾，**不值得让整份报告消失**。
   降级丢掉的是**这一条**的分数（保守方向：不给它贡献分子），
   保留的是**整份报告**。
   ⚠️ 降级会让这条**从 J 里出去** → 覆盖度略降 —— 这是保守方向，可以接受。

**「降级」这个动作本身对分数的影响**：这一条原本贡献 `w_i·(s_i−1)/4`，
降级后贡献 0（且从 J 里出去）→ **总分只会变低不会变高** → 保守 ✓。

---

## 7. 没解决的（如实记）

1. **端到端 90 秒目标 —— 未达成。**
   判定+采样阶段已从 47.0 秒降到 31.8 秒；
   全流程 146.5 秒里约 100 秒是**结构化 + 证据抽取**（本波不许碰这两步，
   也没做缓存）。**没有重跑全流程**（模型路径的额度是 2 次，两次都用完在对照上了）。
2. **「超时按失败处理并允许重试」服务端没有实现**（PRD §性能与成本）。
   没有超时判定、没有重试、没有 95 分位统计。
   **理由**（控制器给的判断）：这两件事要动请求生命周期与配额策略，
   而这把 key 与另外两个项目共用 —— 加上重试会让在飞请求翻倍。
   **下一轮做。**
3. **降级阶梯第 ① 步在生产里是死代码**：
   `api/v1/analysis.py:379` 恒传 `band_enabled=False` →
   ① 步（`analysis.py:491`「关闭边界加采 → 回到 2 次/项」）**什么也没关**。
   ② ③ 仍然有效。→ 下一轮决定是删还是把 API 的开关接上。
4. **未对齐分支的命中集合仍比对齐分支「松」**（见 §5.2）——
   I-1(b) 修的是**计数规则**，不是**命中来源**。需要一条口径决策。
5. **模型路径的分数随模型输出波动**（两次真跑 22.49 / 33.10）——
   派单只给 2 次额度，**无法用多次采样坐实**。
6. ~~台账 #3 只算「部分失效」~~ ⚠️ **本条已被复审推翻（2026-12-01 更正）** ——
   终审说 `MatchedEvidence` 的 `signal_count` / `is_recent` / `is_stale`
   三个字段都是死字段；**我当时的复核说 `signal_count` 有读者**
   （`anchors.py:313` 的同分决胜 `-item.signal_count`）→ **不能删**。
   **那个读者是 `AcceptedEvidence.signal_count` —— 另一个类的 property**
   （`anchors.py:150`，`len(self.hit_signals)`），
   **不是 `MatchedEvidence.signal_count`（judging.py:98 的普通字段）**。
   → **终审是对的，复审的 grep 也对**：这三个字段在生产里**确实是死字段**，
   `MatchedEvidence.signal_count` **没有任何读者**。
   → 台账 #3 应标**完全失效**（不是「部分失效」）。
   （行号也变了：`anchors.py:313` → 现在的 `anchors.py:356`。）
7. 词表/检索那一波的两笔债（`covered_ratio` 方向反了、细项串味）**没动**。
8. 串味普查（词表内容活）**留给下一波**（派单明确不动词表数据本身）。

---

## 8. 提交与纪律

- 提交只用 `git add <具体路径>`，**没有 `git add -A`**（索引与并行会话共用）。
- 提交前 `git diff --cached --name-only` 确认只有本单文件，
  并跑敏感文件扫描（`.env` / `.key` / `.pem` / `shots/` / `.png`）**无输出**。
- **`.env` 的内容一个字都没有出现在本报告、提交信息与终端输出里。**
- 临时脚本与探针都在 `D:/tmp/aijm14/` 与 `D:/tmp/fr/`（只读复用）。
- 测量全部带 `--snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write`
  —— **那个快照一个字节都没被写回**。
- 模型路径**只跑了 2 次**（派单上限），**无配额报错**，没有重试。

### 改过的既有断言（不是「改断言让测试变绿」）

| 用例 | 改了什么 | 为什么必须改 |
|---|---|---|
| `test_anchors.py::…::test_unaligned_requirement_has_aspects_but_no_identity` → 改名 `test_unaligned_requirement_has_aspects_and_the_capability_as_identity` | 断言从「身份组为空」改成「身份组 = 能力名」，并断言能力名**不在**细项组里 | **它钉住的正是 I-1(b) 要修的那个缺陷** —— 未对齐分支把能力名当细项、不给身份组。断言不改，I-1(b) 就永远红 |
| `test_stability.py::test_baseline_is_one_of_the_three_samples` | 判分回调从「按调用次序」改成「按**扰动后的证据顺序**」 | 扰动轮现在**并发**跑 → 调用次序不再确定。断言的**意图**（基线分是三个采样值之一）原样保留 |
| `test_stability.py::test_base_round_makes_zero_model_calls` | 断言从「四次调用的次序」改成「共 4 次、R01 两次、R02 两次」 | 同上：次序不再确定。**意图**（基线轮零模型调用）原样保留 |
