# Task 12 报告 —— 让模型路径产出一份能用的报告，并把命中口径对齐 PRD

> 日期：2026-12-01
> 改动范围：`backend/app/services/{anchors,alignment,judging,model_judging}.py`
> + `backend/tests/{test_anchors,test_judging,test_model_judging}.py`
> + 两份 docs + 本台账
> **前端一行没动**（`frontend/src/`、`frontend/e2e/` 都没碰）。
> **没加数据库列、没改表结构、没改匹配器**（`vocabulary.py` 的任何函数、
> `match_evidence` 的匹配规则一字未动）。
> **没有新增模型调用**（纯计算路径仍然只有结构化 1 + 证据抽取 1）。

---

## 0. 一句话

模型路径现在**出分数、出档位**了（分数 33.87 / 档位 一般 / 覆盖度 **0.6400**，
原来是 `None / None / 0.4624`）；
命中口径换成了 PRD §三态判定的字面口径（`required_signals` 计数），
纯计算路径的分数从 65.68 降到 57.87（档位 良好 → 一般），
**21 条里只有 1 条的状态变了**（R15 满足/4 → 部分满足/2）。

---

## 1. 改了什么

### 1.1 12-A —— 模型「否决全部」不再写死「简历未证明」

**改在哪**：`app/services/model_judging.py::judge_requirement_with_model`
的落档分支，从两分支变三分支。

| 情形 | 改前 | 改后 |
|---|---|---|
| 模型采纳了证据 | 锚定表算 | 不变 |
| 候选集非空、模型一条都没采纳 | **写死「简历未证明 / None」** | **锚定表算（命中 0 项）→ 部分满足 / 2 分** |
| 候选集为空 | 「简历未证明 / None」 | 不变 |

**为什么**：PRD §三态判定写的是「简历未证明 = 完成等价检索后**仍无任何对应证据**」。
检索**找到了**候选证据、模型否掉它们 —— 那是「找到了，都没算数」，不是「没找到」。
写死「未证明」的后果不是文案难看，是这一条不进 J →
覆盖度被压到 0.4624 < 0.60 地板 → **报告里既没有分数也没有档位**（Task 11a 实测）。

**PRD 依据**：§三态判定（未证明的定义）+ §聚合与护栏第 2 条
（覆盖度 < 0.60 不出分的前提是「未证明 = 真的没有」）。

**怎么落档的**：把「命中 0 项」这个事实交给 `apply_anchor_table` ——
它本来就有 `n ≤ 1` 的分支（没有时间信息 → `recent_ok=True` → 部分满足 2 分）。
**状态与分数仍然由同一张锚定表算**，两条路径不各算各的。

**轨迹**：新增 `hits_basis` 键，说清命中数是怎么来的：

| 情形 | `hits_basis` |
|---|---|
| 模型采纳了证据 | 「模型采纳 N 条证据，按词表细项口径命中 M 项信号」 |
| 候选集非空、模型全否 | 「检索范围内找到 N 条候选证据，模型一条都没采纳，命中数按 0 项计」 |
| 候选集为空 | 「等价检索没有找到候选证据，命中数按 0 项计」 |

**`hit_signal_count` 仍然是 0** —— 模型确实一个信号都没报，
**没有为了好看改成 1**（那是伪造证据）。

**文案**（`app/services/judging.py`）：

- `compose_reason`：`部分满足` + `hit_count == 0` + `rejected_count > 0` 时，
  不再出现「有相关经历，但只命中 0 项信号，证据不足」——
  用户读到的是「系统没找到」，而事实是「找到了，都没算数」。
- `build_missing`：同样不再写「缺少第二个证据信号」
  （那是在说「已经有一个、缺第二个」）。
- **没有另抄一份文案**：新抽出来的 `_rejected_note(rejected_count)`
  就是「简历未证明」分支原来那句
  「检索范围内找到 N 条相关经历，但都不足以证明本条要求」，
  两个分支共用它 —— 抄两份就会漂。

**一处顺带改的口径**：`compose_reason` / `build_missing` 收到的
`rejected_count` 从 `len(rejected)` 改成 **`len(candidates.all)`**。
理由：那句文案说的是「**检索范围内**找到 N 条」，
而 `rejected` 里混着「模型引用了候选集之外的证据」——
那不在检索范围内。候选集才是检索范围。

### 1.2 12-B —— 提示词 v5

**版本号**：`JUDGING_PROMPT_VERSION` `v4` → `v5`（落库的 `prompt_ver` 跟着变）。

三处新约束（都在 `JUDGING_SYSTEM` 里）：

1. **列全信号**：`hit_signals` 要把这条证据能对上的信号**全部**列出来，
   不要只列第一个想到的 —— 只报一项，锚定表就以为只看到一项，判定会凭空掉一档。
   同时说明：**同一个能力只列一种写法**（信号列表里同一个能力往往有多种写法，
   例如 `mysql` / `MySQL数据库开发` / `mysql数据库` 说的是同一件事），
   **只列最贴切的那一种** ——「你报的是『能力》，不是『写法』」（与 12-C 配套）。
2. **差一点也算命中**：证据只差一点（少一个词、少一层描述）也算命中，
   并在 `why` 里**说清差在哪**。
   把一条只差一点的相关经历整条丢掉，等于把「有接触但证据不足」
   说成「简历里没有」—— 那是两句不同的话。
3. **结论与证据自洽**：`counts` 全是 false 时，`verdict` 不能是「满足」。

**顺带改了旧提示词里一句自相矛盾的话**：原来写的是「宁可少认，不可乱认」，
它把模型往「少报」推，与第 2 条直接打架 → 改成
「**宁可漏认，不可乱认** —— 乱认比漏认更糟……（但**只差一点的不算漏认**，见第 6 条）」。

**校验层也拦一道**（`check_verdict_consistency`）：
`counts` 全是 false 却判「满足」→ **抛异常**，由调用方退回纯计算。

- **为什么是抛异常而不是改状态**：猜一个默认值会被当成模型的判断，
  而它其实什么都没说。模块的既有约定是「结构/语义不可用就抛，由编排层兜底」。
- **为什么不在 `parse_judge_response` 里抛**：解析层只管「读得出来」，
  语义自洽归语义那一层；而且解析层有一条既有约定
  ——「分数不合理不抛，留到对账记差异」，`parse_judge_response` 的既有用例
  （分数越界、状态与分数不匹配）都建立在「不抛」上，
  放进解析层会把它们一起推翻。
- **一条证据都没给（`evidence` 为空）不拦**：那不是「全否」，是「没报」——
  锚定表会按命中 0 项算，差异照常记进对账。

### 1.3 12-C —— 命中计数单位改成 `required_signals`

**口径**（PRD §三态判定的字面口径）：

```
命中数 = |命中 ∩ 细项| + (1 if 命中 ∩ 身份写法 else 0)
```

- **细项** = 词表条目的 `required_signals`，各自算一项。
- **身份写法** = 标签名 + 该标签的同义词，**合成一项**（它们是同一个能力）。
- **判定用的信号全集一个字都没改** —— 标签名与同义词仍然参与匹配
  （它们是等价检索路径，去掉会把「没写」判成「不会」）。
  **改的只是计数。**

**分组从哪来**：对齐阶段就知道（`alignment._signals_of` 拿得到词表条目）。
分组**随要求一起带下去**，落在 `r.search_trace["counting_groups"]`：

```python
{"aspects": ["MySQL建表", "索引优化", ...],   # 细项
 "identity": ["MySQL数据库开发", "mysql", ...]}  # 身份写法
```

- 落在 `search_trace` 的理由：它最后会落进 `judgements.search_trace`（JSON 列），
  **落库白拿，不用加数据库列**；判定层读它不用新开依赖。
- **按 `capability_tag_id` 取词表条目，不按标签名取** ——
  同一个标签名可能出现在两个族里（「SQL性能优化」在「后端开发」与「数据分析」
  各有一份，名字相同但 `required_signals` 不同），按名字找会取错那一份。
- **未挂靠标签的要求（R16）**：没有身份组，细项 = 全部派生信号
  （= 派生信号 + 门槛正向信号 + 能力名，与 `effective_signals` 一致）。
- **门槛的正向信号不算细项**：`gate_rule.required_signals` 是
  「这条硬性条件怎么算通过」的判据，不是证据细项 ——
  它照样参与匹配，但不参与「命中了几项证据信号」的计数。
  门槛的状态由门槛三态判定说了算，不用命中数。

**落点**：命中数在 `anchors.compute_anchors` 里算 ——
**这是唯一的一份实现**，模型路径不再自己数一遍。

- 新增 `anchors.count_hit_signals(hit_signals, groups)`：
  两条路径（纯计算的 `compute_anchors` 与模型路径的 `pure_hit_count`）都调它。
- 新增 `anchors.extract_counting_groups(requirement)`：
  从 `search_trace` 读分组；**读不到就返回 None → 退回旧口径（命中数 = |命中|）**，
  不许崩、不许静默算成 0（老数据、没对齐过的要求走这条）。
- `AnchorFacts.hit_signal_count` 从 `len(self.hit_signals)` 改成
  `count_hit_signals(self.hit_signals, self.counting_groups)`
  —— 没分组时两者完全等价。

### 1.4 顺带的一处（不在派单的三条里，但 12-C 的同口径不变量要求它）

**信号映射改成「精确的规范写法优先」**（`model_judging._map_and_verify`）。

**为什么必须改**：模型报的信号要映射回**规范写法**，
映射规则是「找第一个与它相关的规范信号」。
信号全集的顺序是「细项在前、身份写法在后」，于是模型报 `mysql`
（一个同义词）会被映射到排在它前面的 `MySQL建表`（一个细项）——
**同一个能力的身份写法被算成了细项**。
结果：同一份证据，模型路径数出 2 项、纯计算路径数出 3 项 ——
**同口径不变量破了**。

**改法**：先找**逐字相同**的规范信号（找到且能在证据里对上就用它），
找不到再走原来的「相关即可」那条路。原来的路完全保留。

**实测影响**：R11（熟悉 MySQL 性能优化）在模型路径上的命中数
从 1 变成 3，**与纯计算路径逐位相同**（都是 3，状态都是 满足/5）。

### 1.5 明确没做的事

- 没改前端（`frontend/src/`、`frontend/e2e/` 一行没动）。
- 没加数据库列、没改表结构。
- **没改匹配器**：`vocabulary.py` 的任何函数、`match_evidence` 的匹配规则
  （词边界、term 匹配、`signal_matches`）一律没动。
- 没改纯计算路径的**检索**逻辑（`build_candidates` / `match_evidence`），
  只改**计数**。
- 没合并逐项判定调用（PRD §性能与成本：不允许通过合并调用来降级）。
- 没动门槛判定（`judge_gate`）。
- 没合并模型路径与纯计算路径的调用次数。
- **纯计算路径的文案一个字都没动**（派单明令「纯计算路径不动」）：
  `compose_reason` / `build_missing` 的新分支只在
  `rejected_count > 0` 时才生效，而纯计算路径**从不传** `rejected_count`
  → 纯计算路径的输出逐字不变。
  （副作用：纯计算路径若出现「命中了证据但计出 0 项」（只可能来自门槛的正向信号
  —— 它不是词表细项），仍会显示旧文案「只命中 0 项信号」。
  这次真跑没有触发（21 条里没有这种情况），留着给文案轮。）

---

## 2. 每条新用例「在缺陷还在的代码上」怎么红的

规矩：先写会红的测试。本单的做法是**把修复退回成缺陷状态**再跑一遍
（退回脚本在 `D:/tmp/t12_defect.py`，改完立刻恢复，
全程没有把缺陷代码留在工作区）。

### 2.1 12-A（退回：模型全否 → 写死「简历未证明」+ 文案写「只命中 0 项信号」）

```
$ .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_judging.py -q
FAILED tests/test_model_judging.py::TestJudgeRequirementWithModel::test_all_rejected_is_unproven
FAILED tests/test_model_judging.py::TestRejectedAllIsNotUnproven::test_state_is_not_unproven
FAILED tests/test_model_judging.py::TestRejectedAllIsNotUnproven::test_score_is_not_none
FAILED tests/test_model_judging.py::TestHitsBasisIsRecorded::test_basis_says_the_model_rejected_everything
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_all_false_with_partial_is_fine
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_reason_does_not_say_zero_signals
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_unproven_and_partial_share_one_sentence
7 failed, 210 passed, 1 warning in 3.35s
```

红的内容（节选）：

```
E       AssertionError: assert '简历未证明' != '简历未证明'
E        +  where '简历未证明' = JudgementOutcome(req_code='R01', state='简历未证明', score=None, ...)

E       AssertionError: assert '只命中 0 项信号' not in '有相关经历，但只命中 0 项信号，证据不足'
E         '只命中 0 项信号' is contained here:
E             有相关经历，但只命中 0 项信号，证据不足
```

### 2.2 12-B（退回：提示词回到 v4 + 去掉一致性校验）

```
$ .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
FAILED tests/test_model_judging.py::TestPromptVersion::test_version_is_bumped
FAILED tests/test_model_judging.py::TestPromptV5Rules::test_prompt_asks_for_all_matching_signals
FAILED tests/test_model_judging.py::TestPromptV5Rules::test_prompt_says_one_spelling_per_capability
FAILED tests/test_model_judging.py::TestPromptV5Rules::test_prompt_says_a_near_miss_still_counts
FAILED tests/test_model_judging.py::TestPromptV5Rules::test_prompt_forbids_satisfied_when_counts_all_false
FAILED tests/test_model_judging.py::TestPromptV5Rules::test_version_is_v5
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_all_false_with_satisfied_is_blocked
7 failed, 145 passed, 1 warning in 3.23s
```

红的内容：

```
E         Failed: DID NOT RAISE <class 'ValueError'>
```

### 2.3 12-C（退回一：计数退回旧口径「命中数 = |命中|」）

```
$ .venv/Scripts/python.exe -m pytest tests/test_anchors.py tests/test_model_judging.py -q
FAILED tests/test_anchors.py::TestPrdSignalCounting::test_multiple_spellings_of_one_capability_count_as_one
FAILED tests/test_anchors.py::TestPrdSignalCounting::test_one_aspect_plus_identity_counts_two
FAILED tests/test_anchors.py::TestPrdSignalCounting::test_aspects_and_identity_are_counted_independently
FAILED tests/test_anchors.py::TestPrdSignalCounting::test_compute_anchors_counts_with_the_groups
FAILED tests/test_model_judging.py::TestBothPathsCountTheSame::test_model_and_pure_paths_report_the_same_hit_count
FAILED tests/test_model_judging.py::TestBothPathsCountTheSame::test_pure_path_uses_the_same_count
6 failed, 174 passed, 1 warning in 4.10s
```

### 2.4 12-C（退回二：对齐阶段不写分组）

```
$ .venv/Scripts/python.exe -m pytest tests/test_anchors.py -q
FAILED tests/test_anchors.py::TestAlignmentProducesTheGroups::test_groups_follow_the_aligned_tag_id
FAILED tests/test_anchors.py::TestAlignmentProducesTheGroups::test_unaligned_requirement_has_aspects_but_no_identity
2 failed, 26 passed, 1 warning in 3.06s
```

### 2.5 改完之后

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
571 passed, 6 warnings in 8.86s
```

（基线 535 → **571**，本单新增 **36** 条。）

**改了哪三条既有断言**（行为按派单变了，不改就红）：

| 断言 | 改前 | 改后 | 为什么 |
|---|---|---|---|
| `test_model_judging.py::TestJudgeRequirementWithModel::test_all_rejected_is_unproven` | 模型全否 → 未证明 / None | 模型全否 → 部分满足 / 1~2 分 | **12-A 就是改这条行为** |
| `test_model_judging.py::TestUnprovenMissingIsIdenticalAcrossPaths::test_model_path_missing_equals_pure_path_missing` | 候选集非空、模型全否 → 未证明 | 改成**空候选集**（真的检索为空）才未证明 | 12-A 之后，模型路径的「未证明」只剩「检索为空」一个入口；I1（未证明的 `missing` 两条路径逐字相等）**仍然守住了**，只是入口换了 |
| `test_model_judging.py::TestPromptVersion::EXPECTED_VERSION` | `v4` | `v5` | 提示词正文改了，版本号必须一起 bump |

**没有改任何一条纯计算路径的既有断言** —— 12-C 的口径变更没有碰断言。

---

## 3. 实测数字

**怎么量的**：结构化与证据抽取都调模型，每次输出都不一样，
两次跑的分数差减掉的是要求集的差异。所以两次跑都在**同一份快照**
（`D:/tmp/aijm11a/snap.json`，Task 11a 留下的）上量，
且都加了 `--no-snapshot-write`（那个快照是反复用的基准，写回会毁掉后续所有对比）。
**快照文件没有被改动**（跑完 mtime 与内容都不变）。

### 3.1 三组数字（新旧对照）

| 指标 | 旧 | 新 | 说明 |
|---|---|---|---|
| **纯计算 分数** | 65.6832298136646 | **57.871064467766125** | −7.81（唯一变的状态：R15） |
| **纯计算 覆盖度** | 0.6400274160383824 | 0.6400274160383824 | 不变（R15 仍在 J 里） |
| **纯计算 档位** | 良好 | **一般** | 跟着分数走 |
| 纯计算 命中信号合计 | 40 | 26 | 12-C 的口径（同一个能力只算一次） |
| 纯计算「简历未证明」条数 | 8 | 8 | 不变 |
| 纯计算 模型调用 | 2（结构化 1 + 证据 1） | 2（结构化 1 + 证据 1） | **没新增调用**（本次带快照复用，计量器显示 0 次新调用） |
| **模型 分数** | **None**（内部加权分 37.2739） | **33.86699507389163** | **出分了** |
| **模型 覆盖度** | 0.46237148732008226 | **0.6400274160383824** | **过了 0.60 地板** |
| **模型 档位** | **None** | **一般** | **出档位了** |
| 模型 命中信号合计 | 11 | 15 | |
| 模型「简历未证明」条数 | 12 | **8** | 与纯计算路径**完全一致**（同一批 R03/R04/R16–R21） |
| 模型 调用次数 | 29 | 29 | **没新增调用** |
| 模型 端到端耗时 | 52.2 秒 | 42.9 秒 | 同一份快照上的 29 次调用 |
| 模型否决证据条数 | 10 | **5** | 提示词 v5 的效果：模型不再动不动就否 |
| 对账不一致 | 10 / 21 | 10 / 21 | 不变 |
| 掉落的信号 | 2 | 2 | 不变 |
| **兜底条目** | 0 | **0** | 一致性校验没有把任何一条打成降级 |
| 稳定性（3 次采样极差） | 50.1 分 | **16.2 分** | 仍 > 8 分阈值 → 仍判**低稳定** |

**两条路径的差距**：

| | 旧 | 新 |
|---|---|---|
| 命中信号总数（纯计算 → 模型） | 40 → 11（**差 29**） | 26 → 15（**差 11**） |
| 分数（纯计算 → 模型） | 65.68 → 37.27（**−28.41**，模型那份不出分） | 57.87 → 33.87（**−24.00**，模型那份出分） |
| 覆盖度 | 0.6400 vs 0.4624（**差 0.178**） | **0.6400 vs 0.6400（差 0）** |
| 「未证明」的条数 | 8 vs 12（**差 4**） | **8 vs 8（差 0）** |

**差距明显收窄**：命中信号差 29 → 11，覆盖度差 0.178 → 0，
「未证明」的集合两条路径完全一致了。

### 3.2 纯计算路径：逐条对照（同一份快照）

| 要求 | 旧（状态/分/命中数） | 新（状态/分/命中数） | 状态变了吗 |
|---|---|---|---|
| R01 主导订单系统后端架构设计 | 满足 / 4 / 3 | 满足 / 4 / **2** | 否 |
| R02 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 否 |
| R03 | 简历未证明 / None / 0 | 同 | 否 |
| R04 | 简历未证明 / None / 0 | 同 | 否 |
| R05 | 满足 / 3 / 2 | 满足 / 3 / 2 | 否 |
| R06 | 满足 / 3 / 2 | 满足 / 3 / 2 | 否 |
| R07 精通 Java | 满足 / 4 / 4 | 满足 / 4 / **2** | 否 |
| R08 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 否 |
| R09 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 否 |
| R10 熟悉 MySQL 数据库设计 | 满足 / 5 / 6 | 满足 / 5 / **3** | 否 |
| R11 熟悉 MySQL 性能优化 | 满足 / 5 / 6 | 满足 / 5 / **3** | 否 |
| R12 具备慢查询治理经验 | 满足 / 5 / 3 | 满足 / 5 / **2** | 否 |
| R13 熟悉 Redis 缓存设计 | 满足 / 4 / 5 | 满足 / 4 / **3** | 否 |
| R14 了解分布式锁 | 满足 / 4 / 4 | 满足 / 4 / **3** | 否 |
| **R15 3 年以上互联网后端开发经验** | **满足 / 4 / 2** | **部分满足 / 2 / 1** | ✅ **变了** |
| R16–R21 | 简历未证明 / None / 0 | 同 | 否 |

**21 条里只有 1 条的状态变了（R15）**，与控制器复核后的预期一致：

- **R12「具备慢查询治理经验」**：命中数 3 → **2**，状态 **满足 → 满足（不变）**。
  挂靠的是**数据分析**族的 `SQL性能优化`（`capability_tag_id = 418`），
  细项含 `慢查询优化`（简历里「慢查询从 1.2 万条降到 30 条」命中它）
  → 1 项细项 + 1 项身份写法（`SQL性能优化` / `sql性能`）= **2**。
  （控制器先前那张表把 R12 也标成「状态会变」，是**按标签名**找词表条目找错了 ——
  `SQL性能优化` 在「后端开发」与「数据分析」两个族里各有一份，
  名字相同但 `required_signals` 不同。按 `capability_tag_id` 复核后 R12 不变。）
- **R15「3 年以上互联网后端开发经验」**：命中数 2 → **1**，满足 → 部分满足。
  它挂靠到「跨团队协作沟通」（`tag_id = 235`），
  细项是 `['后端','测试','高效协作','推动项目落地']`。
  简历里「高级后端工程师」命中了细项 `后端`（1 项）；
  另一个命中是**门槛的正向信号** `3年以上互联网后端开发经验`
  —— 它不是词表细项，**不参与计数**（见 §1.3），所以命中数是 1。

### 3.3 模型路径：逐条对照（同一份快照）

| 要求 | 旧模型 | 新模型 | 新纯计算 | 说明 |
|---|---|---|---|---|
| R01 | 简历未证明 / None / 0 | **部分满足 / 2 / 1** | 满足 / 4 / 2 | 12-A：模型全否 → 不再写死未证明 |
| R02 | 部分满足 / 2 / 0 | 部分满足 / 2 / 0 | 部分满足 / 2 / 1 | |
| R05 | 简历未证明 / None / 0 | **部分满足 / 2 / 1** | 满足 / 3 / 2 | 12-A |
| R06 | 简历未证明 / None / 0 | **部分满足 / 2 / 0** | 满足 / 3 / 2 | 12-A |
| R07 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 满足 / 4 / 2 | |
| R09 | 简历未证明 / None / 0 | **部分满足 / 2 / 1** | 部分满足 / 2 / 1 | 12-A |
| R10 | 满足 / 5 / 2 | **部分满足 / 2 / 1** | 满足 / 5 / 3 | 模型这轮少报了一项 |
| R11 | 部分满足 / 2 / 1 | **满足 / 5 / 3** | 满足 / 5 / 3 | **与纯计算路径逐位相同**（提示词 v5「列全」的效果） |
| R12 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 满足 / 5 / 2 | |
| R13 | 满足 / 4 / 2 | 满足 / 4 / 2 | 满足 / 4 / 3 | |
| R14 | 满足 / 4 / 2 | 满足 / 4 / 2 | 满足 / 4 / 3 | |
| R15 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 三方一致 |
| R03/R04/R16–R21 | 简历未证明 | 简历未证明 | 简历未证明 | 检索为空，三方一致 |

**「模型否决全部」的那 4 条（R01/R05/R06/R09）现在全是「部分满足」** ——
派单 §5.2 的第 2 条要求达成。

### 3.4 全量测试

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
571 passed, 6 warnings in 8.86s
```

---

## 4. 没解决的（如实写，不粉饰）

1. **「泛用词点亮多个细项」是词表内容问题，没解决。**
   `required_signals` 写的是「MySQL建表」「Java基础语法」这类
   **简历里不会逐字出现的复合短语**，而匹配是词项级的 ——
   于是 `sql` 一个泛用词能点亮「SQL编写 / 事务调优 / 执行计划分析」好几个细项，
   `后端` 能点亮「3年以上互联网后端开发经验」。
   派单 §2 明确说这是词表那摊活、**本单不碰**，留给词表内容轮。
   派单原话：「不许改匹配器（词边界、term 匹配、`vocabulary.signal_matches` 一律不动）」。
2. **R16/R17（学历/专业）在快照里一条证据都没命中**（检索层的问题），没解决。
   两条仍然是「简历未证明 / None」，门槛「未提及」。
3. **对齐把几条要求挂到了不对的标签上**，本单没碰对齐：
   R02「开展订单系统后端开发」→ `Python后端开发`、
   R05/R06「设计并落地 MySQL…」→ `数据库测试`、
   R15「3 年以上互联网后端开发经验」→ `跨团队协作沟通`（族是「前端开发」）。
   **R15 的状态变化（满足/4 → 部分满足/2）就是这条错挂的直接后果** ——
   它挂到了「跨团队协作沟通」，细项是 `后端/测试/高效协作/推动项目落地`，
   与「3 年以上后端经验」根本不是一回事。
   修它要动对齐（改词表或改检索），不在本单范围。
4. **端到端耗时没有重新量全流程。**
   本单按派单 §5.2 的命令跑的是**复用快照**的那一次（29 次调用 / 42.9 秒）。
   Task 11a 记的 146.5 秒是**全流程**（43 次调用，含结构化与证据抽取，且要求集是新的）。
   全流程这一次**没跑** —— 一是派单给的命令就是快照版，
   二是这把 key 与另外两个项目共用、配额有限（派单上限两次，本单只用了**一次**）。
   **90 秒目标仍然没有实测结论。**
5. **模型路径的分数仍然远低于纯计算路径**（33.87 vs 57.87，差 −24.00）。
   差距收窄了（原来 −28.41）但没消除。
   剩下的差距几乎全在**模型少报信号**上：
   命中信号合计 26（纯计算）vs 15（模型）。
   提示词 v5 已经改善了一部分（R11 从 1 项变 3 项，与纯计算逐位相同），
   但模型仍然系统性少报 —— 这是模型的判断力问题，
   **提示词能做的已经做了**，再往下要靠模型本身或靠「模型与纯计算取并集」的口径决策。
6. **稳定性仍然判「低稳定」**（3 次采样极差 16.2 分 > 8 分阈值）。
   比原来（50.1 分）好很多，但没达标。
7. **模型给的分数与状态仍然对不上**（「部分满足 / 3 分」出现多次）。
   本单只禁了「`counts` 全 false 却判满足」这一种自相矛盾；
   「部分满足却给 3 分」属于「分数不合理」，按既有约定留到对账记差异，不抛。
   **没改。**
8. **`hits_basis` 是新增的轨迹键**，前端**没有**渲染它（前端一行没动）。
   用户在报告页看不到这句，只能在 `judgements.search_trace` 里查。

---

## 5. 留给最终审查的两条

1. **PRD 原文要不要补一句「未证明的边界 = 检索为空」？**
   本单事实上就是按这个口径做的（12-A 把「模型全否」从「未证明」里摘出去），
   但 **PRD 原文没这么写**。派单 §8 也留了这条。
   → 建议在 PRD §三态判定补一句，否则代码与原文仍有出入。
2. **「纯计算路径的分数从 65.68 降到 57.87、档位 良好 → 一般」是可见变更。**
   这是「修 PRD 不合规」（命中口径本来就不合 §三态判定）
   还是「动已上线路径」？本单的判断是**前者**：
   改之前，纯计算路径把「同一个 MySQL 能力的 6 种写法」当成 6 项独立命中，
   「命中 ≥2 才算满足」那条阈值实际上被自己的口径架空了。
   但这确实是**已上线路径的可见变更**，请最终审查拍板。

---

## 6. 复现方式

```bash
# 1) 纯计算路径（零模型调用；快照是 Task 11a 留下的，别写回）
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --pure --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm11a/pure_t12.json

# 2) 模型路径（真调模型，29 次调用）
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm11a/model_t12.json

# 3) 全量测试
cd backend && .venv/Scripts/python.exe -m pytest -q     # 571 passed
```

`.env` 的内容一个字都没进本报告、提交与终端输出（跑完 grep 过日志：
`grep -icE "api[_-]?key|sk-|minimax" model_t12.log` → 0）。
