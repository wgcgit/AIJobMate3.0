# SDD 进度台账 —— 逐项判定独立调模型

计划：`docs/superpowers/plans/2026-11-30-per-item-model-judging.md`
分支：master（本地仓库，无 remote）

基线：后端 280 条测试通过。目标：363 条。

| 任务 | 状态 | commit | 备注 |
|---|---|---|---|
| Task 1 抽出锚定表，并集口径 | ✅ 完成 | a03637d | 评审 Approved，零 Critical/Important。base=5550ccf |
| Task 2 候选集 + 信号全集 | ✅ 完成 | d2f7632 + b625d56 | 复审 Approved；309 通过；变异测试两条都咬住（复审者自行复现） |
| Task 3 计量器加锁 + high_cost 40 | ✅ 完成 | e996729 + 4e1f106 | 复审 Approved；347 通过；4/4 变异全咬住（复审者自行复现 3 个）；`_refused` 标志解决双口径 |
| Task 4 模型层结构/提示词/解析 | ✅ 完成 | fb1deaa + f9f599b + 776bed2 | 复审 Approved；小修 776bed2（提示词里开发者口吻挪进注释、role 断言不再空跑）；389 通过 |
| Task 5 四道校验与对账 | 评审中 | 05bd04e | base=776bed2；413 通过；新增 `evidence_haystack` 两条路径共用 |
| Task 6 judge_requirement_with_model | 待办 | — | |
| Task 7 并行执行 | 待办 | — | |
| Task 8 稳定性采样接模型 | 待办 | — | |
| Task 9 接进 run_analysis + 假 LLM | 待办 | — | |
| Task 10 high_cost 不写缓存（新增） | 待办 | — | 计划已补；PRD §性能与成本 的 clause，逐项判定上线后才第一次能触发 |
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

## 需要在最终整理时处理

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
14. `judge_gate` 自己拼 haystack（只小写化、不过滤），与判定层不是同一份。
    门槛三态（通过/不通过/未提及）不喂命中信号数，所以没有可比性要求；
    但若将来门槛也要算命中数，这里会是一处新的口径分裂。

**低成本项（8、9、12）建议在最终修复波里一起处理。**


## 备注

- 台账文件本身是 gitignore 的草稿；`git clean -fdx` 会删掉它，删了用 `git log` 恢复。
- 计划文档里的测试条数是逐任务累加的，改动测试数量时要同步改计划里那一串数字。
