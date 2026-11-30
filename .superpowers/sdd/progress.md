# SDD 进度台账 —— 逐项判定独立调模型

计划：`docs/superpowers/plans/2026-11-30-per-item-model-judging.md`
分支：master（远端 `origin` = wgcgit/AIJobMate3.0，私有；**本轮开始时本地领先远端 12 个提交**，收尾时再决定推不推）

基线：后端 280 条测试通过。目标：363 条。

| 任务 | 状态 | commit | 备注 |
|---|---|---|---|
| Task 1 抽出锚定表，并集口径 | ✅ 完成 | a03637d | 评审 Approved，零 Critical/Important。base=5550ccf |
| Task 2 候选集 + 信号全集 | ✅ 完成 | d2f7632 + b625d56 | 复审 Approved；309 通过；变异测试两条都咬住（复审者自行复现） |
| Task 3 计量器加锁 + high_cost 40 | ✅ 完成 | e996729 + 4e1f106 | 复审 Approved；347 通过；4/4 变异全咬住（复审者自行复现 3 个）；`_refused` 标志解决双口径 |
| Task 4 模型层结构/提示词/解析 | ✅ 完成 | fb1deaa + f9f599b + 776bed2 | 复审 Approved；小修 776bed2（提示词里开发者口吻挪进注释、role 断言不再空跑）；389 通过 |
| Task 5 四道校验与对账 | ✅ 完成 | 05bd04e + 6f783ed + 9b8a939 | 三轮：首评 Needs fixes（5 Important + 5 Minor）→ 修复轮 → 第二轮（报告层影响面更正）→ 复审 **Approved**。439 通过。复审者独立复现 9 条变异全部真修 |
| Task 6 judge_requirement_with_model | ✅ 完成 | c4f8ebc + 6c13274 | 复审 **Approved**：12 条变异实测全咬；判定逻辑文件一字未动。后端 475 / 前端 35 通过 |
| Task 7 并行执行 | ✅ 完成 | 445f30a + a130b46 | 493 通过。复审未做（实现者自审 + 我的抽查）；两条额外要求已做：并集口径用例（改 max 必红）、非原子计量器并发用例 |
| Task 8 稳定性采样接模型 | ✅ 完成 | 9727649 + cc6624f | 复审 **Approved**：300 组随机输入差分实验（不传新参数时逐字节相同）、复现 4 条变异全咬。2 条 Minor（见下） |
| Task 9 接进 run_analysis + 假 LLM | ✅ 完成 | f9b0915 + 00349ac | 修复轮后端 535 / 前端 40；7 轮变异全咬。阶梯现在用独立的 `sampling_band_enabled`（只管加采），报告档位不受影响 |
| Task 10 high_cost 不写缓存（新增） | ✅ 完成（控制器已自审） | e6fe909 | 530 通过；6 条变异全咬。纯函数 `is_rerun_cache_hit` + API 接线，查询未动 |
| Task 11 真跑验收 + 文档 | 待办 | — | 原 Task 10，已重编号 |

## 并行会话告警 ⚠️

**同一个仓库里有另一个会话在同时干活。** 2026-11-30 21:33:43 有个我没发起的提交
`d23b5da test(e2e): 补上 Playwright 套件与 CI，留痕补上设计文档与缺口清单`，
把工作区里一直脏着的 e2e 相关文件（`.github/`、`backend/exp/seed_e2e.py`、
`backend/exp/stub_fixtures.py`、`backend/exp/stub_llm_server.py`、
`frontend/e2e/`、`frontend/package.json`、`.gitignore`）一次性提交了。
它还往 `.superpowers/sdd/` 里写了 `global-constraints.md`、`progress-e2e-suite.md`
和它自己的 task brief/report —— **与我的台账 `progress.md` 不重名，没冲突**。

影响：
- `d23b5da` 只碰了 `backend/exp/`、`frontend/`、`tools/`、`.github/`，
  **没碰 `backend/app/` 与 `backend/tests/`** → 本轮 10 个任务的工作不受影响。
- 但 Task 9 要改 `backend/exp/stub_fixtures.py` 与 `backend/exp/stub_llm_server.py`
  —— 这两个文件现在已经在版本控制里了，改动会正常进 diff。
- **每个任务派单前先看 `git status` 与 `git log`**，确认没有别人改了
  `backend/app/` 或 `backend/tests/`。发现重叠立刻停下来核对，不要盲合并。

### 并行会话又动了 Task 10 的目标文件（21:52 起，未提交）

并行会话在做一件**大改**：把 `JobSnapshot` 的创建从「分析结束后」提前到「提交时」
（修「两个 id 空间」导致报告页 404 的主链路断点）。
它未提交的改动落在：

| 文件 | 与本轮任务的关系 |
|---|---|
| `backend/app/api/v1/analysis.py` | **正是 Task 10 要改的文件** |
| `backend/app/services/persistence.py` | **正是 Task 10 要改的文件** |
| `backend/tests/test_report_response.py` | 本轮不碰 |
| `backend/tests/test_analysis_id_space.py`（新，未跟踪） | 18 条测试，且**偶发失败**（12 次里 2 次挂 4 条），与本轮改动无关（stash 后同样复现） |

**决定：Task 10 往后放。** 等并行会话把它的活提交掉再做，
否则「我方提交 `persistence.py`」会把对方的未提交改动一起卷进我的 commit。
先做不冲突的 Task 4–9。

### 提交纪律（每个实现者都要遵守）

- 只用 `git add <具体路径>`，**绝不用 `git add -A`** —— 并行会话可能也在暂存区里动手。
- 提交前必须跑 `git diff --cached --name-only`，确认暂存区里**只有**本次任务的文件。
- 动文件前先 `git status`：如果目标文件已有**别人未提交的改动**，
  立刻停下来报告，不要把自己的改动叠上去、更不要连别人的一起提交。

### 测试条数链已含并行会话的测试

计划里的条数现在是**全量实测值**，其中含并行会话那 18 条
（`test_analysis_id_space.py` + `test_hard_constraints.py`）。
所以全量条数会随对方增删而漂移 —— **以实现者当场跑出来的数字为准**，
计划里的数字只是参考值。

## Task 5 复审（第二轮）发现 —— 记录

复审者独立复现了 9 条变异，**每一条都精确落在报告所写的那一条上，无虚报**。
代码侧判定：5 Important + 5 Minor **全部真修**；两条附加约束
（`map_signals` 公开两元组、映射逻辑单一实现）都守住。

未过的 1 条 Important 是**文档层**，根子是我的判断错误（见下）。

### 删除兜底后，除 state/score 外还有两处可见变更（复审者实测，我原报告漏了）

1. **`gate_state` 翻转**：门槛 `required_signals` **为空**时，
   改前 `gate_state=通过`、改后 `未提及`（因为 0 命中短路到了未证明路径）。
   门槛 `required_signals` 非空时不变（仍是「通过」）。
2. **候选集构成收缩**：靠兜底进 `strict` 的证据，删掉兜底后**同时掉出 `strict`、
   又进不了 `similar`**（`covered_ratio` 也按词边界判）——
   它**根本不再出现在送给模型的候选集里**，模型再也没机会否它。
   实测：`capability="Go"`、证据「使用 Golang 重构网关」→
   改前 `strict=['E01']`，改后 `strict=[]`、`similar=[]`。
   用户看到的「可展开查看检索范围」会少这一条。
   方向是**更严**（这条证据本来就没任何信号命中），两条路径同步收紧，
   所以「两条路径可比」这条约束没被破坏。

### 复审提出的其余 Minor

- M-1 两条新测试在**通过态下是空断言**（断言循环在 `matched == []` 时一次都不执行）。
  变异下确实变红，不是假测试，但要补一条**命中集非空**的子集断言。
- M-2 计划 Task 5 一节的参考实现快照过期（旧的 `quote` 参数名、旧的单一文案）。
  → **控制器已处理**（Task 5 节顶部加了「本节快照已过期，以代码为准」的说明）。
- M-3 重复 `ev_code` 的第二条，它报的 `hit_signals` 在检索轨迹里彻底消失
  （既没进 `accepted` 也没进 `dropped`）→ 补 `hit_signals` 字段。
- M-4 `map_signals` 在生产代码里已无调用方（为守公开签名保留的薄包装）→ 补 docstring 说明。

## 计划里自己的 bug（第 3 次了 —— 留给最终审查）

计划文档的参考实现里**又出现三处跑不通/自相矛盾的代码**，
都是实现者发现后绕开的。三处都已改计划：

| 位置 | 问题 | 后果 |
|---|---|---|
| Task 7 的 import 块 | import 了 `_build_missing`，实际公开名是 `build_missing`（Task 1 改过名） | 照抄 → ImportError |
| Task 6 的实现片段 | `validate_citations(model, candidates, requirement)` —— `CandidateSet` 不可迭代 | 照抄 → TypeError |
| Task 6 的测试夹具 | 只报 `["Java"]` 却断言 `canonical_score == 5`（5 分要命中 ≥2） | 照抄 → 用例必挂 |

**第 1、2 次**是 Task 4 的信号全集口径与信号规则过严，
**第 3 次**是这一批。规律：**计划里的参考实现片段从没被当成代码跑过**。
最终审查时要考虑：计划里的片段到底该不该继续留着当参考 ——
留着就会一直被照抄，而它从来没人跑过。

## ⚠️ Task 8 必须处理：轨迹会随 API 出到浏览器

`search_trace` **是出 API 的**（`api/v1/analysis.py` → `schemas/analysis.py`）。
今天轨迹里已经有 `model_reasoning_raw`（含禁词的模型原文）、
`accepted_detail[].why`、`rejected[].why` —— 前端不渲染轨迹，所以用户看不到，
但**这些字串现在就会进浏览器**（devtools 里能看）。

**Task 8 一旦要渲染轨迹给用户**，必须：
1. 渲染前过 `judging.sanitize_model_reasoning`；
2. **考虑别把 `model_reasoning_raw` 下发给客户端**（它是内部可查区，
   PRD 的文案规范管的是「用户看到什么」，不是「落库什么」）。

## Task 6 修复轮 —— 实现者提的三个待办

1. **`trace["model_reasoning"]` 的语义变了** —— 现在是**守过禁词之后**的文本，
   原文在 `model_reasoning_raw`。谁读这个键要认得。
2. **禁词守卫只覆盖 `reasoning`，不覆盖 `why`** —— `why` 目前只进轨迹、不进报告，
   但**将来轨迹若渲染给用户，禁词会从 `why` 漏出去**。
3. **M4（前端 `white-space: pre-line`）没有前端测试** ——
   jsdom 不加载 SFC 的 `<style>`，`getComputedStyle` 断言会**假绿**。
   → 已写进 Task 11 的验收清单：**必须真机看**（Edge/Chromium 里确认
   报告页那条理由真的分行显示）。看不到分行就算没生效。

另外：提示词 bump 到 v4 后，模型可能写得更短甚至空的 reasoning
（只留系统摘要）。Task 11 真跑时留意这一项。

## Task 6 修复轮 —— 实现者提的三个待办

1. **`trace["model_reasoning"]` 的语义变了** —— 现在是**守过禁词之后**的文本，
   原文在 `model_reasoning_raw`。谁读这个键要认得。
2. **禁词守卫只覆盖 `reasoning`，不覆盖 `why`** —— `why` 目前只进轨迹、不进报告；
   轨迹会出 API，见上面那条 ⚠️。
3. **M4（前端 `white-space: pre-line`）没有前端测试** ——
   jsdom 不加载 SFC 的 `<style>`，`getComputedStyle` 断言会**假绿**。
   → 已写进 Task 11 的验收清单：**必须真机看**（Edge/Chromium 里确认
   报告页那条理由真的分行显示）。看不到分行就算没生效。

### 复审留的两条 Minor（已折进 Task 7 派单）

- **`pure_hit_count` 的测试钉不住「并集」口径** —— 现有场景（一条证据命中
  Java+Spring）在并集与 `max` 下取值相同，改成 `max` 测试仍全绿。
  → Task 7 补一条「两条证据各命中一项」的用例（并集 = 2、max = 1）。
- **PRD 镜像禁词清单**（`test_model_judging.py` 里那份）**保留** ——
  它是「PRD 点名的词一个都不能漏」的双向检查，生产清单少一个词它就红。
  不是第二份生效清单。

## Task 6 评审发现 —— 记给 Task 7/9 的两条账

评审判定「模型少报一项信号就掉一档」是**设计意图**（全局约束写死「模型说了算」），
但留了两个后果，**Task 7 之前要有说法**：

1. **漏报不可观测** —— 轨迹记的是「模型报了但没通过验证的信号」，
   **不记模型压根没报的东西** → 「掉了一档」在轨迹里解释不了。
2. **降级反而分更高**（评审实测）—— 同一条证据，模型少报一项 →
   模型路径 `部分满足 / 2 分`，纯计算路径 `满足 / 5 分`。
   也就是说「模型没调成 → 退回纯计算」会让用户**分数变高**。

**Task 6 修复轮已在轨迹里补一个事实**（`pure_hit_count` = 纯计算路径的命中数，
并集口径），让「模型命中数 vs 纯计算命中数」能直接比。
**Task 7 还要做**：兜底到纯计算的那一条，必须在 `notes` 里讲明
「这条是模型失败后按纯计算判的」。

## 降级在报告里看得见吗 —— 查过了，**不够**（Task 9/9.5 要处理）

### 事实

- `degraded` 是**报告级**布尔（`schemas/analysis.py`），前端渲染成告警
  （`Report.vue:28`）与列表页的「降级」标签（`Reports.vue:17`）✓
- 告警文案写的是：「本次部分结论基于规则匹配（模型调用超预算），**已标注受影响的条目**。」
- **`notes` 不在报告 schema 里** —— `AnalysisResult` 响应模型没有 `notes` 字段，
  前端全仓也不引用 `notes`。所以服务层记的 notes **用户根本看不到**。
- 报告里**没有任何逐条标记**：`JudgementItem` 没有降级标志，
  前端也不渲染 `search_trace`。告警承诺的「已标注受影响的条目」**从来没兑现过**
  （`degraded` 在本功能之前就有三处会被置位：结构化降级、证据抽取降级、超预算）。

### 结论

**PRD 明写逐条标注** —— 失败处理表（PRD 第 338 行）那一行是：
> 降级完成 | 顶部灰条说明部分结论基于规则匹配 | **标注受影响的条目**

所以逐条标注**不是锦上添花，是 PRD 的要求**（我最初以为报告级标注就够，核了 PRD 才发现自己漏了）。
PRD §降级阶梯另外还要求「`degraded=true`，报告标注『部分结论基于降级判定』」——
报告级标注也保留 ✓（两个都要）。所以计划里的 Task 9 **合规**。

但既然告警文案已经承诺「已标注受影响的条目」，那就两条路选一条：
要么真标注，要么把文案改准。**控制器决定：真标注**（用户有权知道
哪几条的结论是模型失败后按规则算的）—— 代价很小：

- **不用加数据库字段**：`search_trace` 已经是每条判定都有的列，
  Task 9 在兜底那条上写 `search_trace["judge_path"]="pure_fallback"`
  + `fallback_error`（短、用户可读）+ 细节另存一个键。
- 前端按 `search_trace.fallback_error` 渲染一个小的「降级」标记。
- 告警文案顺手改准（「（模型调用超预算）」这个括号对结构化降级/证据降级是错的）。

→ 拆成 **Task 9.5**（前端 + 文案），Task 9 只管后端接线。

### `failures` 的形状（实现者问了，控制器定）

Task 7 的 `judge_many_with_model` 返回的 `failures` 是 `List[str]`（`"R02：这一条挂了（RuntimeError）"`）。
**改成结构化**：`List[Dict[str, str]]`，每项 `{"req_code": ..., "error": ...}`。
理由：Task 9/9.5 要**按 req_code** 标出受影响的条目，
拿字符串切「：」是脆的。`judge_many_with_model` 还没被别处消费，现在改零成本。

## ⚠️ PRD §降级阶梯**根本没实现**（Task 9 要补）

PRD 第 421 行：

> **降级阶梯**（超预算时按序执行）：① 关闭边界加采；② 稳定性采样从 must+前三项缩到
> must 项；③ 仍超限则该次评分标记 degraded=true，报告标注「部分结论基于降级判定」。

**控制器查过：`backend/app/services/analysis.py` 里这三步一步都没有**
（grep `budget`/`over_budget` 只有第 333 行那处统计，没有按预算改行为的分支）。
任务书 Task 9 开头把它写成「背景（实现者必读）：PRD 的降级阶梯（不许改）」——
**那是控制器写错了**，当时以为阶梯已经在了。

**为什么现在必须补**：逐项判定每条一次调用，N 条要求 = N 次。
21 条要求的 JD：2 + 8 + 21 + 2×K ≈ 47–51 次，预算上限 60；
要求再多（40+）就超了。没有阶梯的话，超预算的表现是
「采样轮自己抛 `LLMBudgetExceeded` → 那几条退回纯计算」
—— **在采样阶段悄悄换了一套口径**，而 PRD 明明给了更温和的手段。

→ 已写进 `task-9-addendum.md` 的 A3（含实现骨架与三条验收）。

## 控制器替实现者做的两个决定（Task 8 提出来的）

### 1. 采样轮里模型失败 → 退回纯计算，**在编排层抓住并记进 notes**

Task 8 实现者问：「采样轮里模型判定失败该不该静默降级成纯计算？」
实现者倾向「不静默降级、异常冒到编排层」。

**控制器决定：退回纯计算，但异常要冒到编排层（`analysis.py`）再兜底，并记进 notes。**

- 全局约束明写「模型调用失败必须抛给调用方，由调用方显式兜底成纯计算」——
  兜底到纯计算**是被许可的**；
- 「冒到编排层」正是这个兜底的正确落点 —— `analysis.py` 有 notes，采样层没有；
- 实现者担心的「中位数把降级当抖动吸收掉」不成立：中位数本来就该吸收单点异常；
  而且报告里**分数取采样中位数、理由取基线轮**
  （`analysis.py` 只改 `j.score`/`j.state`，不改 `j.reason`）—— 本来就是既有设计。

→ 写进 Task 9 派单 ✓（采样轮兜底要往 `result.notes` 追加一条，有上限）。

### 2. `base_scores` 覆盖不全 → 保持 Task 8 的默认（该轮走纯计算）

生产路径上 `base_scores` 由全部判定结果构成，覆盖每一条要求 ✓，
这个分支实际走不到。不用改。

### 3. `sampled_codes` 的两个空值语义（是我派单时写得含糊，已纠正）

`sampled_codes=None` = 不限定；`sampled_codes=[]` = 一条都不走模型。
Task 8 实现者按这个读了并写进了 docstring ✓。

## Task 8 复审的 2 条 Minor

1. **`sampled_codes=[]` 与 `None` 的语义没写进 docstring，也没有测试锁住** ——
   复审的变异 M5（把 `[]` 当作 `None`）**28 条全绿**。
   语义本身是对的（`None` = 不限定；`[]` = 一条都不走模型），
   缺的是**文档 + 钉住它的用例**。→ **待补**（等 Task 9 的 agent 跑完再动
   `stability.py` / `test_stability.py`，免得打断它的全量测试）。
2. **加采到 5 次时额外模型调用是 4×K，不是 2×K**，docstring 没提示。
   → 这条**直接改到 Task 9 的预算阶梯上了**：A3 的投影
   `need = 2 * len(sampled_codes)` 在 `band_enabled` 开着时**低估预算需求**
   → 阶梯不触发 → 预算照样吃满。已更正为
   `per_item = 4 if (band_enabled and band_thresholds) else 2` ✓
   （Task 9 的派单与 `task-9-addendum.md` 都已改）。

## Task 9 实现者提的三件事（控制器已处理）

1. **任务书里的桩代码有真 bug** —— `_CANDIDATE_LINE` 少了个 `re.MULTILINE`，
   桩读到**零条**候选证据 → 全部判成未证明。实现者发现并修了。
   → **这是计划/任务书里的参考代码第 5 次被照抄出错**（前四次：Task 4 信号口径、
   Task 5 的影响面判断、Task 6 的两处、Task 7 的 import）。
   规律不变：**任务书里的代码片段从没被当成代码跑过**。
2. **A3 的投影从 2 改成 4**（加采到 5 次时每个采样项要 4 次调用）——
   Task 8 复审查出来的，已改 ✓。
3. **模型路径的条目也加了 `judge_path="model"`**（A2 只要求兜底那条加
   `pure_fallback`）—— 用来区分「模型判的」与「兜底判的」✓ 合理。
   但**前端只读 `fallback_error`** → 模型路径的条目**不能**带 `fallback_error`
   （带了会给每一条都打「降级」标记）。→ 复审里专门让审这条。

## PRD「该次评分不写缓存」怎么读 —— 读法是被 PRD 自己的句子逼出来的

PRD §性能与成本：「单任务模型调用超过 40 次时，**该次评分不写缓存**，
并在报告快照中标记 `high_cost=true`」。

实现者问：这半句是指「不写快照」，还是「快照照写、只是不再被当成缓存命中」？
**控制器确认后者**，理由是 PRD 自己的句子就排除了前者：
如果快照不写，就**没法**在快照上标 `high_cost=true` —— 那半句会自相矛盾。
所以 PRD 里「缓存」与「报告快照」是两回事：
**快照照写（带 high_cost 标记），但这份结果不再被当成缓存命中直接返回。**

（另有一张独立的缓存表 `app/models/cache.py`，整张表还没接过读写 ——
设计文档推迟过。将来接上时必须带同一套 `high_cost` 口径。）

### Task 10 的一个可见后果（Task 11 要看一眼）

45 次调用的 JD 现在**每次提交都重跑并新写一份快照** ——
报告列表会堆重复条目。这是 PRD 要的行为（贵的评分不白拿），
但用户会看到重复，**Task 11 真跑时看一眼列表页**。

## Task 9 复审发现（修复单 `task-9-fix-brief.md`）

**Important 1（控制器已复核，成立）**：阶梯第①步写的是 `band_enabled = False`，
但 `band_enabled` **同时**驱动两件事 ——
① `stability.run_stability(..., band_enabled=)` = **边界加采**；
② `assign_band(...)` 与 `result.band_enabled` = **报告要不要给档位**。
→ 预算一紧，**用户的档位标签直接消失**。PRD 第 421 行只说「关闭边界加采」，
**没说撤档位**。修法：拆成两个变量（`sampling_band_enabled` 给采样用，
`band_enabled` 保持不动给档位用）。

**四条 Minor**：
1. 第③步的 `result.degraded = True` 单独删掉测试不红 ——
   被末尾 `meter.over_budget` 分支兜住了。要一条 `over_budget` 为假的用例。
2. A4 的异常类型没有断言（换成 `RuntimeError` 全绿）——
   生产代码按 `except Exception` 兜底、不看类型，所以「用真实类型」没有约束力。
   修法：让异常类名成为可观测事实（失败说明里有类名 → 断言它）。
3. **采样轮兜底只进 notes、不逐条标记** —— 那条的分数可能来自纯计算那一轮，
   但 trace 还写着 `judge_path="model"` → 前端不打「降级」标记。
   与 A2 是同一件事的两面，**漏了一半**（PRD 失败处理表第 338 行）。
   修法：另加 `sampling_fallback_error` 键（**别和 `fallback_error` 混成一个**），
   前端两个键都读。
4. `PER_ITEM_MODEL_JUDGING=False` 时阶梯仍按 2×K 投影 → 可能误缩采样、误标 degraded。
5. 前端两个新行为零用例；且 `task-9.5-report.md` 写着「报告页没有组件测试」——
   **这句是错的**，`frontend/tests/views/analysis/Report.spec.ts` 存在且已测降级告警。

## Task 9 修复轮 —— 实现者提的两件事（留给最终审查）

1. **M1 那条用例必须把 `run_stability` 包一层**（`round_judge_fn` 置 None）——
   「`over_budget` 为假 **且** 第③步触发」在真实采样轮下**数学上不可达**
   （第③步触发 ⇒ 采样必然把 calls 推过 budget ⇒ `over_budget` 为真）。
   隔离是必须的，不是偷懒；代价是这条用例**不覆盖真实采样轮**。
   → 顺带说明：阶梯第③步的 `degraded=True` 在真实链路里**总是**被
   `meter.over_budget` 分支兜住 —— 它是冗余但无害的保险 ✓。
2. **纯计算模式下阶梯整个不发**（M4 之后）—— 那个模式**没有稳定性降级保护网**了。
   判断上无风险（不调模型就没有成本压力）✓，但记一笔。

另外：**采样轮的 notes 不带异常类名**（主判定路径带）——
M2 只要求了主判定，没超范围改文案。要统一的话留给最终审查。

## 需要在最终整理时处理

- **Task 11 的对比基线要重测。** 68.08 / 21 要求 是**删兜底之前**的纯计算基线。
  `6f783ed` 删掉两条兜底后，纯计算路径的分数会变（凡是「唯一命中靠兜底」的要求
  从「部分满足」掉到「简历未证明」）。Task 11 必须**先在当前代码上重测纯计算基线**，
  再拿模型路径跟它比；跟 68.08 的差要拆成两段解释：
  ① 删兜底带来的收紧、② 模型判定本身的差异。
  不能把两段混在一个差值里。

- **`d2f7632` 的提交信息里有一句已被证伪的技术理由**：
  「严格匹配有个硬伤：信号是词表派生的复合短语（「Java开发」）……严格匹配一个都命中不了」。
  实测 `signal_matches(证据原文, "java开发") == True` —— 严格匹配能命中。
  计划文档与实现注释都已改正（`fee74cf`），但这条提交信息还在 git 历史里。
  **待办**：评审通过后 `git commit --amend` 改掉这句话（代码 diff 不变，
  改完要重新生成 review package 并更新本台账里的 sha 区间）。

## Minor 发现（留给最终整体审查分诊）

Task 1 评审提出，无 Critical/Important：

1. `judging.py:217,365,397` —— PRD 固定的未证明文案 `"简历中未找到相关描述，可展开查看检索范围"` 硬编码在三处。
   PRD 改文案要改三个地方，会漂。建议让 `_unproven_outcome` 走 `compose_reason`，
   并删掉 `_build_reason` 里那个已不可达的 `简历未证明` 分支。
2. `judging.py:378-399` —— `compose_reason` 的 `model_reasoning` / `rejected_count`
   两个参数目前没有调用方也没有测试，`rejected_count` 后缀走不到。
   计划强制了这个签名（非实现者的缺陷）。
   **缓解**：Task 6 会覆盖到这两个分支（`test_all_rejected_is_unproven` 与
   `test_reason_contains_model_reasoning`）。最终审查时确认一下覆盖到了。
3. `judging.py:96-100,143-149` vs `anchors.py:134-151` —— `MatchedEvidence` 的
   `signal_count` / `is_recent` / `is_stale` 不再被 `judging.py` 读了，
   `anchors.py` 从 `evidence.time_range` 重算同样的三个事实。
   两处推导同一事实，靠人工保持同步。
4. `judging.py:179` —— `role` 取自**单条最优证据**，不是所有采纳证据里的最高 role。
   默认锚点顺序下两者一致；扰动顺序（如 signals 优先）时 参与 可以压过 主导，
   分数上限从 5 掉到 3。
   PRD §三态判定写的是「命中证据按 role 取最高者」——
   今天这条规则**只在默认锚点顺序下成立**。
   计划强制了这个设计（「role 由调用方给出，它取自最优证据」），
   评审判定为「预存在的结构，与计划一致」。
   **要盯的点**：这正是稳定性采样要测的「顺序敏感」，
   但也可能意味着 PRD 的角色规则在采样轮被采样轮自己破坏了。
   最终审查要判定：这是「采样扰动的目的」还是「违反 PRD」。
5. `judging.py:195` —— 未证明路径现在也设 `conflict=bool(requirement.conflict)`，
   计划没要求。行为上与匹配路径一致，但属于计划之外的可见变更。
6. `tests/test_anchors.py:13` —— `import pytest` 未使用。
7. 覆盖缺口：`apply_anchor_table` 没测非默认 `required_signals_hit`；
   旁观 + 无近期 → s=1 那条分支没被钉住具体值 1（只有宽松的 allowed-set 断言）；
   `scale_meets` 的数字比较分支没有直接测试（只有子串路径被覆盖）。

Task 2 评审与复审提出：

8. `judging.py:229-231` —— `build_candidates` 的 docstring 说相似召回补的缺口是
   「要求原文与证据有重叠」，但查询串是 `normalize_for_match(requirement.capability or requirement.text)`，
   **capability 有值时算的是「能力名与证据重叠」**，不是要求原文。
   建议改成「查询串（能力名或要求原文）与证据有重叠」。
9. `test_judging.py:429-439` —— 测试类的 docstring 开头仍写着那个已被证伪的说法
   （「严格匹配一个都命中不了」），只在结尾的「注」里回撤；
   生产 docstring 已经改成先讲正确事实。两处现在顺序不同、说法打架。
   纯文案问题，但同样的坑这轮已经踩了两次（计划初稿、生产 docstring）。
10. `match_evidence` 的 capability 兜底分支现在基本是死代码
    （capability 已经在 `effective_signals` 里，走同一个匹配器）。
    留着就是**第二套 capability 匹配口径** —— 与全局约束
    「两条路径的信号全集必须同一份」同一类问题。
    评审建议删掉或断言与 `effective_signals` 等价。
    **没改**：改了会动 PRD 冻结的纯计算路径，留给最终审查一并判。
    → **已解决（`6f783ed`）**：首轮评审把这条升级为 Important 1
    —— 裸子串绕开了 `signal_matches` 的词边界（`Go` 命中 `Golang`、
    `Java` 命中 `JavaScript`），模型路径判不出这种命中，
    于是模型报了 `Go` 被系统用另一个匹配器驳回。**两条路径的命中数不可比。**
    已删。
11. `effective_signals` 现在对 `requirement.signals` 内部去重。
    对齐阶段（`alignment._signals_of`）本来就去重，所以实际不会触发；
    但它确实是一条「PRD 冻结路径上的口径变化」，且没有测试覆盖。
12. `task-2-report.md` 标题写「两条测试的夹具改了」，表里列的是三条。

Task 5 实现者提出、留给最终审查的两条：

13. **要求原文兜底分支是纯计算路径独有的。**
    `judging.py` 的 `match_evidence` 里，「要求的原文本身出现在证据里」
    这条兜底会产出**非规范信号** `requirement.text[:20]` ——
    模型路径永远产不出这种信号（模型报的是规范信号）。
    所以同一份简历，纯计算路径可能算出 1 命中（部分满足 2 分），
    模型路径算出 0 命中（简历未证明）。
    只在「一个信号都没命中、但要求原文逐字出现在证据里」时才触发。
    **方向：模型路径更严。**
    Task 11 真跑对比 68.08 纯计算基线时重点看这一项。
    → **已解决（`6f783ed`）**：这条兜底与能力名兜底都已删。
    不变量「纯计算路径命中集 ⊆ 有效信号全集」已写进计划的 Global Constraints。
    **对 V3.1 已上线纯计算路径的可见变更**：命中数 0↔1 **会改 state** ——
    `judging.judge_requirement` 有短路 `if not matched: return _unproven_outcome(...)`，
    0 条命中走不到锚定表，直接「简历未证明」(score=None)；
    1 条命中 → n=1 → 「部分满足」(score 1 或 2)。
    **凡「唯一命中靠兜底」的要求，状态从「部分满足」掉到「简历未证明」。**
    方向是收紧（命中数只可能变少）。
    ⚠️ 控制器初稿曾把影响面判成「0↔1 时 state/score 不变」——
    那是漏看了上面那个短路。已更正（修复单、台账、设计文档都已改）。
14. `judge_gate` 自己拼 haystack（只小写化、不过滤），与判定层不是同一份。
    门槛三态（通过/不通过/未提及）不喂命中信号数，所以没有可比性要求；
    但若将来门槛也要算命中数，这里会是一处新的口径分裂。

**低成本项（8、9、12）建议在最终修复波里一起处理。**


## 备注

- 台账文件本身是 gitignore 的草稿；`git clean -fdx` 会删掉它，删了用 `git log` 恢复。
- 计划文档里的测试条数是逐任务累加的，改动测试数量时要同步改计划里那一串数字。
