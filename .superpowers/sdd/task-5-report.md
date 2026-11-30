# Task 5 报告：四道校验与对账

## 实现内容

### Step 0：把「匹配对象」统一成一份（口径的地基）

- `backend/app/services/judging.py` 新增 `evidence_haystack(evidence)`：
  拼「原文 + 动作 + 技术」，空的部分用 `filter(None, ...)` 跳过。
- `judging.match_evidence` 改为调它：`normalize_for_match(evidence_haystack(ev))`
  —— 拼串的**部分、顺序、分隔符与改动前逐字一致**（同一个 `" ".join(filter(None, [...]))`），
  只是搬进了共用函数；纯计算路径的既有行为零变化。
- `judging.build_candidates` 里那处同样的内联拼串也一并改调共用函数
  （字符串完全等价，行为不变）—— 避免「拼串有第二份实现」这件事留在原地。
- `model_judging.validate_citations` 的验证对象改为 `evidence_haystack(...)`，
  不再只拿 `raw_quote`。
- `model_judging.map_signals` 第三个参数由 `quote` 改名为 `haystack`，语义与取值同步改为整条拼串。
- `model_judging.build_judge_prompt` 的候选行补上动作与技术：
  `｜动作 {action}`、`｜技术 {tech}`（有值才出）。模型不能去命中它没见过的文本。

### 第 1、2 关：`map_signals` / `validate_citations`

- `map_signals(reported, requirement_signals, haystack) -> (kept, dropped)`
  - 映射：模型的自有说法映射回要求的**规范写法**（报 "Java" → 规范信号 "Java开发"）。
    直接丢弃会把命中数算成 0，把满足判成未证明 —— 比纯计算路径还严。
  - 验证：用与纯计算路径**同一个** `vocabulary.signal_matches`，
    对象是 `evidence_haystack` 的整条。
  - **一个模型信号只对应一个规范信号**（循环里 `break`），
    且 `kept` 去重 —— 命中数不会被虚高。
  - 映射不上 → 丢进 `dropped`；映射上了但证据文本里命中不了 → 也丢进 `dropped`。
- `validate_citations(model, candidates, requirement) -> (accepted, rejected, dropped)`
  - 第 1 关只查 `ev_code`（候选集的证据在抽取阶段已逐字回查过简历）。
  - 第 2 关**丢掉信号但不丢证据**（证据本身可能是真的，只是模型眼花）。
  - `accepted` 是 `anchors.AcceptedEvidence` 列表，可直接喂给锚定表。

### 第 4 关与对账：`reconcile`

- `reconcile(model, canonical_state, canonical_score) -> Dict`
  - 分数合法性用 `scoring.STATE_SCORE_RANGE`（满足↔{3,4,5}，部分满足↔{1,2}，未证明↔{None}）。
  - 不一致时**采信锚定表**，把差异写进 `note`（含「锚定表」字样）。
  - 返回 `model_verdict / model_score / model_score_valid / canonical_state /
    canonical_score / agreed / note`，供落进检索轨迹。

## 测试

新增 24 条测试（brief 给的 16 条 + 本任务补的 8 条）：

- `tests/test_model_judging.py`
  - `TestMapSignals`（6）、`TestValidateCitations`（6）、`TestReconcile`（4）—— brief 原文。
  - `TestTwoPathsAgree`（3）—— **两条路径互相校验**，见下。
  - `TestPromptShowsActionAndTech`（2）—— 提示词给出动作与技术；空字段不出。
- `tests/test_judging.py`
  - `TestEvidenceHaystack`（3）—— 拼三样、跳过空部分、只在 `tech` 里的信号也算命中。

### 两条路径一致的证据

`tests/test_model_judging.py::TestTwoPathsAgree::test_tech_only_signal_hits_in_both_paths`
拿**同一条证据**（原文「使用 Java 与 Spring Cloud 开发订单系统」，
`tech` = 「Java, Spring Cloud, MySQL」；MySQL 不在原文里）：

- 纯计算路径：`judging.match_evidence(req, [ev])` → `hit_signals` 里含 `MySQL`；
- 模型路径：`model_judging.map_signals(pure_hits, effective_signals(req), evidence_haystack(ev))`
  → `kept == pure_hits`，`dropped == []`。

另有一条**反向守卫** `test_quote_only_validation_would_have_dropped_it`：
只拿 `raw_quote` 验证就会丢掉 `MySQL`（`kept == []`、`dropped == ["MySQL"]`）——
证明这条用例测的确实是「口径」而不是巧合。

## TDD Evidence

### RED（实现前）

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_judging.py -q
```

```
ERROR collecting tests/test_model_judging.py
ImportError: cannot import name 'evidence_haystack' from 'app.services.judging'
ERROR collecting tests/test_judging.py
ImportError: cannot import name 'evidence_haystack' from 'app.services.judging'
2 errors in 4.99s
```

（失败原因符合预期：`evidence_haystack`、`map_signals`、`reconcile`、
`validate_citations` 都还不存在。）

### GREEN（实现后）

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_judging.py -q
115 passed, 1 warning in 2.30s

cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
413 passed, 6 warnings in 8.22s
```

全量 413 = 开工前的 389 + 本任务新增的 24。（brief 写的 408 是参考值；
本仓库另有会话在同时改动，计数会漂移，这里报实际数。）
warning 全部是既有的 pydantic / fastapi / pytest-asyncio 弃用告警，
本次改动没有引入新告警。

## 改动文件

- `backend/app/services/judging.py` —— 新增 `evidence_haystack`；
  `match_evidence` 与 `build_candidates` 改调它（拼串逐字不变）。
- `backend/app/services/model_judging.py` —— 新增 `map_signals`、
  `validate_citations`、`reconcile`；提示词候选行补动作与技术；补 import。
- `backend/tests/test_judging.py` —— 新增 `TestEvidenceHaystack`（3 条）。
- `backend/tests/test_model_judging.py` —— 新增 21 条（16 + 5）。

## 自查

- **口径唯一**：判定层只有 `evidence_haystack` 一处拼串；
  门槛判定（`judge_gate`）另有一份，因为门槛不走命中信号数，两者不要求一致；
  `hit_signals`（纯计算）与 `map_signals`（模型）用的是同一个
  `signal_matches(nq, ns, terms)`，且 `nq` 都来自同一份拼串。
- **命中数不会被虚高**：一个模型信号只映射一个规范信号，`kept` 去重。
- **信号丢了证据不丢**：第 2 关只丢信号。
- **提示词与验证对象对齐**：模型能看到的动作与技术，与验证时用的拼串一致。
- **未越界**：只改了计划允许的四个文件；未改 `anchors.py` / `scoring.py` /
  `vocabulary.py`；未加计划外的抽象。

### 仍存的口径差异（已知，未修，属计划外）

1. ~~`judging.match_evidence` 有两个兜底分支：能力名整串命中、
   要求原文整串命中（`hits = [requirement.text[:20]]`）。~~
   **已在评审修复轮删除**（见文末「## 评审修复轮」一节）。
   能力名本身在 `effective_signals` 里，模型路径能映射到；
   但**要求原文兜底产生的那一条不是规范信号**，模型路径无法产生 ——
   这正是「纯计算路径比模型路径更松」的来源。
   删掉后纯计算路径的命中集恒为 `effective_signals` 的子集。
2. `judging.judge_gate` 自建 haystack（`raw_quote + " " + action + " " + tech`，
   不过滤空、不做归一）。门槛是**通过/不通过/未提及**这条独立轴，
   不参与「命中信号数→分数」，与模型路径无可比性要求，未动。

## 问题与顾虑

无阻塞问题。仅提示：`map_signals` 的「一个模型信号只对应一个规范信号」
在实现上体现为：候选规范信号按 `requirement_signals` 的顺序逐个试，
第一个**既映射得上又验证通过**的胜出（brief 原样）。
若首个候选映射得上但验证不通过，会继续试下一个 —— 最终仍只映射一个。

---

## 评审修复轮

base：`05bd04e`（Task 5 实现提交）
修复单：`.superpowers/sdd/task-5-fix-brief.md`
原报告：`.superpowers/sdd/task-5-report.md`

**这一轮是修评审发现，不是新功能。** 评审结论 5 Important + 5 Minor，全部处理完毕，
每条新测试都做了变异检查（改坏 → 必红 → 改回 → 必绿）。

---

### 实现内容

#### Important 1 —— 删掉「能力名裸子串」兜底

`backend/app/services/judging.py` 的 `match_evidence` 里删掉：

```python
# 能力名直接出现在证据里也算命中
if not hits and capability and len(capability) >= 2 and capability in haystack:
    hits = [requirement.capability]
```

这条兜底用的是**另一套匹配器**（裸子串），绕开了 `vocabulary.signal_matches` 的词边界：
`Go` 命中 `Golang`、`Java` 命中 `JavaScript`。而模型路径走的是 `signal_matches`，
判不出这种命中 —— 于是**纯计算路径比模型路径更松**，两条路径的命中数不可比。

能力名本来就在 `effective_signals` 里（第 3 条），已经由 `hit_signals` → `signal_matches`
按词边界匹配过。删掉兜底，两条路径就共用同一个匹配函数、同一份信号全集。

顺带把 `effective_signals` docstring 第 3 条从「能力名直接出现在证据里也算命中」
改成「能力名 —— 也算一条待证明的信号」（删掉兜底后原措辞不准，它没说「按词边界」）。

同时删掉 `normalize_text` 的 import（删兜底后已无用）。

#### Important 2 —— 删掉「要求原文整串」兜底

同函数里删掉：

```python
# 要求的原文本身出现在证据里（保守兜底）
if not hits and len(text) >= 4 and text in haystack:
    hits = [requirement.text[:20]]
```

`requirement.text[:20]` **不在** `effective_signals` 里 —— 模型路径永远产不出这种信号
（模型报的是规范信号，且校验会把它丢掉）。纯计算路径产得出、模型路径产不出，
这就是口径分叉的第二处来源。

删掉之后，纯计算路径的**命中集恒为 `effective_signals` 的子集** —— 本单的核心不变量。

#### Important 3 —— 提示词与验证对象对齐

`backend/app/services/model_judging.py` 的 `JUDGING_SYSTEM` 第 4 条：

- 「这条证据**原文**能对上」→「这条证据的**原文／动作／技术**能对上」；
- 例子补一段：原文写「搭建数据链路」、技术栏是 `MySQL`，那么信号 `MySQL` 对这条证据就算数；
- 「原文里对不上的词不要填」→「对不上的词不要填」。

校验对象早已是 `evidence_haystack`（原文 + 动作 + 技术），提示词却还写「原文」——
照着提示词走的合规模型会**漏报只在技术里出现的信号**，模型路径系统性更严。

#### Important 4 —— 给 `validate_citations` 的接线加测试保护

`validate_citations` 里 `haystack = evidence_haystack(by_code[item.ev_code].evidence)`
这一行此前**没有任何测试保护**（所有夹具的 `action`/`tech` 都是空串，
把它改回 `raw_quote` 全绿）。新增一条**走全程**的用例：
证据 `tech="MySQL"`、`raw_quote` 里**不含** `MySQL`，模型报 `hit_signals=["MySQL"]`
→ 断言 `accepted[0].hit_signals == ["MySQL"]`、`rejected == []`、`dropped == []`。

另加一条守卫 `test_quote_only_validation_would_have_dropped_it`：
只拿 `raw_quote` 验证就会丢掉 `MySQL` —— 证明这条用例测的确实是「口径」而不是巧合。

#### Important 5 —— bump 提示词版本

`JUDGING_PROMPT_VERSION`：`"v2"` → `"v3"`（在 3、4 落地之后才 bump）。
版本号是落库追溯用的 —— 不 bump 就查不出哪批快照用的是哪版提示词。

#### Minor 1 —— kept 去重加测试

模型报两个词、映射到**同一个**规范信号时，`kept` 只有一项。两条用例：
「Java」与「Java语言」都映射到「Java语言」；同一个词报两次。

#### Minor 2 —— 丢信号的原因拆成两个可区分的原因

新增两个常量：

```python
DROP_REASON_NOT_IN_UNIVERSE = "模型报了一个不在信号全集里的词"   # 模型编的
DROP_REASON_NOT_IN_EVIDENCE  = "信号在全集里，但这条证据对不上"   # 模型眼花了
```

**「公开两元组签名不许改」这条约束怎么满足的**：
新增内部函数 `_map_and_verify(reported, requirement_signals, haystack)
-> Tuple[List[str], List[Tuple[str, str]]]`，它是映射逻辑的**唯一一份实现**；
`map_signals` 做成**薄包装**，仍返回 `(kept: List[str], lost: List[str])`
（`lost` 仍是模型原话），公开签名与计划里写死的一致；
`validate_citations` 调详细版拿原因。

`validate_citations` 的返回形状 `(accepted, rejected, dropped)` **未变**。
`dropped` 里每条的 `reason` 字段现在能区分「模型编的」与「模型看漏了」。

判据：映射阶段找到对应规范信号但验证不通过 → `in_universe=True` →
原因记 `DROP_REASON_NOT_IN_EVIDENCE`；连对应信号都找不到 → `DROP_REASON_NOT_IN_UNIVERSE`。

**丢信号只丢信号，不丢模型的整段推理**（Task 4 定的口径）——
`accepted` 里证据仍在，`model.reasoning` 完整保留，有专门用例钉住。

#### Minor 3 —— 重复 `ev_code` 只产出一条

`validate_citations` 里加 `accepted_codes` 集合：模型把同一个 `ev_code` 报两次时，
第二条记进 `rejected`，原因写「模型重复引用了这条证据」，不重复进锚定表
（否则同一条证据算两遍，命中数虚高）。

#### Minor 4 —— 报告里那句不准确的话（改报告，不改代码）

`task-5-report.md` 的「自查」一节原写「全仓只有 `evidence_haystack` 一处拼串」——
**不准确**：`judging.py` 的 `judge_gate`（第 372 行一带）仍自己拼 haystack
（`raw_quote + " " + action + " " + tech`，不过滤空、不做归一）。

按修复单：**改的是这句话，不改 `judge_gate` 的行为** —— 门槛三态是 PRD 冻结的判定，
它不走命中信号数，与模型路径没有可比性要求。原报告该句已改为：

> 判定层只有 `evidence_haystack` 一处拼串；门槛判定（`judge_gate`）另有一份，
> 因为门槛不走命中信号数，两者不要求一致。

`judge_gate` 的代码**一行未动**。

#### Minor 5 —— 6 条 warning 的归属

见下「测试结果 → warning 原文」一节：6 条全部是 pydantic / fastapi 的既有弃用告警，
**本单没有引入新告警**，也不需要修。

---

### 测试

#### 新增 / 修改了哪些测试、各自钉住什么

`backend/tests/test_judging.py` —— 新增 `TestHitSignalsStayInsideUniverse`（**5 条**）：

| 用例 | 钉住什么 |
|---|---|
| `test_three_evidence_with_different_signals` | 三条信号各不相同的证据，每一项命中都 ∈ `effective_signals(req)`，且集合恰为 `{Java, Spring, MySQL}` |
| `test_capability_substring_does_not_create_a_hit` | `capability="Go"` + 原文「使用 Golang 重构网关」→ `match_evidence == []`（Important 1） |
| `test_capability_still_hits_when_word_boundary_allows` | `capability="Java开发"` + 原文「独立完成 Java开发相关模块」→ 命中 `["Java开发"]`（删的是绕开词边界的裸子串，不是能力名本身） |
| `test_requirement_text_fallback_is_gone` | `signals=["Redis"]`、`text="熟悉Java开发"` → `match_evidence == []`（Important 2） |
| `test_hit_set_is_a_subset_after_text_fallback_removal` | 两条兜底都删掉后，命中集恒为全集的子集（不变量） |

`backend/tests/test_model_judging.py` —— 新增 6 个测试类（**16 条**）：

| 测试类 | 用例数 | 钉住什么 |
|---|---|---|
| `TestPromptVersion` | 1 | `JUDGING_PROMPT_VERSION == "v3"`（Important 5） |
| `TestPromptMatchesValidationObject` | 3 | 提示词写「原文／动作／技术」、不再写「这条证据原文能对上」、例子含 `MySQL`（Important 3） |
| `TestValidateCitationsUsesWholeEvidence` | 2 | `tech="MySQL"` 且原文不含 MySQL → `accepted[0].hit_signals == ["MySQL"]`；守卫用例证明只拿 `raw_quote` 会丢掉它（Important 4） |
| `TestKeptIsDeduplicated` | 2 | 两个模型词映射到同一个规范信号 → `kept` 只有一项（Minor 1） |
| `TestDroppedReasonIsDistinguishable` | 4 | 「模型编的」与「模型眼花了」两个原因分别可辨；丢信号不丢证据也不丢推理（Minor 2） |
| `TestDuplicateEvidenceReference` | 2 | 重复 `ev_code` 只产出一条 `AcceptedEvidence`，重复那条进 `rejected`；命中数不虚高（Minor 3） |
| `TestCrossPathConsistency` | 2 | 跨路径一致性：`Go`/`Golang` 用例**两条路径都必须是空**；反向用例两条路径都非空且一致（不变量） |

夹具改动：`_cand()` 增加 `action=""`、`tech=""` 两个 kwarg（原来写死空串）。

计数：`test_judging.py` 52 → 57，`test_model_judging.py` 63 → 79，合计**新增 21 条**。

#### 全量测试结果（实际输出）

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
...
438 passed, 6 warnings in 7.24s
```

> 注：任务书写的命令是 `python -m pytest -q`。本机的裸 `python` 是不带项目依赖的
> 另一套解释器（uv 管的 CPython 3.12），跑全量会 15 条 collection error
> （`ModuleNotFoundError: No module named 'app.data'`）。
> `.venv/Scripts/python.exe` 是本仓库能跑通的那一套，等价。

**基线对照**：把本单四个文件恢复到 HEAD（其余不动）跑全量是 **417 passed, 6 warnings**；
本单之后是 **438 passed, 6 warnings**。差值 21 = 本单新增的 21 条测试。
（本仓库另有会话在同时改动，计数会漂移，这里报实际数。）

分文件：
```
$ .venv/Scripts/python.exe -m pytest tests/test_judging.py -q
57 passed, 1 warning in 2.09s
$ .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
79 passed, 1 warning in 2.17s
```

#### warning 原文（Minor 5）

```
============================== warnings summary ===============================
.venv\Lib\site-packages\pydantic\_internal\_config.py:295
  D:\Software\ClaudeCodeProject\AIJobMate3.0\backend\.venv\Lib\site-packages\pydantic\_internal\_config.py:295: PydanticDeprecatedSince20: Support for class-based `config` is deprecated, use ConfigDict instead. Deprecated in Pydantic V2.0 to be removed in V3.0. See Pydantic V2 Migration Guide at https://errors.pydantic.dev/2.10/migration/
    warnings.warn(DEPRECATION_MESSAGE, DeprecationWarning)

app\main.py:58
  d:\Software\ClaudeCodeProject\AIJobMate3.0\backend\app\main.py:58: DeprecationWarning: 
          on_event is deprecated, use lifespan event handlers instead.
          
          Read more about it in the
          [FastAPI docs for Lifespan Events](https://fastapi.tiangolo.com/advanced/events/).
          
    @app.on_event("startup")

.venv\Lib\site-packages\fastapi\applications.py:4495
  D:\Software\ClaudeCodeProject\AIJobMate3.0\backend\.venv\Lib\site-packages\fastapi\applications.py:4495: DeprecationWarning: 
          on_event is deprecated, use lifespan event handlers instead.
          
          Read more about it in the
          [FastAPI docs for Lifespan Events](https://fastapi.tiangolo.com/advanced/events/).
          
    return self.router.on_event(event_type)

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
```

**归属确认**：4 条来自 pydantic（`class-based config` 弃用），2 条来自 fastapi
（`app/main.py:58` 的 `@app.on_event("startup")` 与 fastapi 自己的
`router.on_event`）。全部在**本单未触碰的文件**里
（`app/main.py`、pydantic 与 fastapi 的第三方包内），与 `judging.py` /
`model_judging.py` 无关。**是既有的弃用告警，不是本单引入的。**
（以上为 pytest 原始输出，未做删改。）

本单新增测试未引入任何新 warning：跑这两个文件的 warning 数始终是 1
（那 1 条是 pydantic 那条，被 `-W` 折叠后只计一次）。

---

### 变异检查证据

方法：对**被钉住的那处代码**做最小改动 → 跑测试 → 必须红 → 改回 → 必须绿。
每条都跑了实际命令、贴实际输出。

#### Important 1 —— 把能力名裸子串兜底加回去

改坏：`judging.py` 的 `match_evidence` 里重新插入

```python
        capability = (requirement.capability or "").strip()
        if not hits and capability and len(capability) >= 2 and capability.lower() in haystack:
            hits = [requirement.capability]
```

**红**：
```
FAILED tests/test_judging.py::TestHitSignalsStayInsideUniverse::test_capability_substring_does_not_create_a_hit
FAILED tests/test_model_judging.py::TestCrossPathConsistency::test_both_paths_are_empty_for_go_in_golang
2 failed, 134 passed, 1 warning in 3.12s
```
断言细节：
```
E       AssertionError: assert [MatchedEvide..._stale=False)] == []
E         Left contains one more item: MatchedEvidence(..., hit_signals=['Go'], signal_count=1, ...)
```
即：把裸子串兜底加回去，`Go` 又命中了 `Golang` —— 正是本单要消除的假阳性。

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Important 2 —— 把要求原文兜底加回去

改坏：`judging.py` 的 `match_evidence` 里重新插入

```python
        text = (requirement.text or "").strip()
        if not hits and len(text) >= 4 and text.lower() in haystack:
            hits = [requirement.text[:20]]
```

**红**：
```
FAILED tests/test_judging.py::TestHitSignalsStayInsideUniverse::test_requirement_text_fallback_is_gone
FAILED tests/test_judging.py::TestHitSignalsStayInsideUniverse::test_hit_set_is_a_subset_after_text_fallback_removal
2 failed, 134 passed, 1 warning in 3.48s
```
断言细节：
```
E       AssertionError: assert [MatchedEvide..._stale=False)] == []
E         Left contains one more item: MatchedEvidence(..., hit_signals=['熟悉Java开发'], signal_count=1, ...)
E               AssertionError: assert '熟悉Java开发' in {'Go', 'Redis'}
```
即：加回去就产出了**不在信号全集里**的伪信号。

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Important 3 —— 把提示词措辞改回「原文能对上」

改坏：`model_judging.py` 的 `JUDGING_SYSTEM` 第 4 条改回旧措辞、删掉技术栏的例子、
把「对不上的词不要填」改回「原文里对不上的词不要填」。

**红**：
```
FAILED tests/test_model_judging.py::TestPromptMatchesValidationObject::test_system_prompt_names_action_and_tech
FAILED tests/test_model_judging.py::TestPromptMatchesValidationObject::test_system_prompt_does_not_say_quote_only
FAILED tests/test_model_judging.py::TestPromptMatchesValidationObject::test_system_prompt_example_covers_tech_field
3 failed, 133 passed, 1 warning in 3.33s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Important 4 —— 把验证对象改回 `.raw_quote`

改坏：`model_judging.py` 的 `validate_citations` 里

```python
        haystack = evidence_haystack(by_code[item.ev_code].evidence)
```
改成
```python
        haystack = by_code[item.ev_code].evidence.raw_quote
```

**红**（恰好只有这一条红 —— 就是新加的那条保护用例）：
```
FAILED tests/test_model_judging.py::TestValidateCitationsUsesWholeEvidence::test_signal_only_in_tech_is_accepted
1 failed, 135 passed, 1 warning in 3.32s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Important 5 —— 把版本号改回 `v2`

**红**：
```
FAILED tests/test_model_judging.py::TestPromptVersion::test_version_is_bumped
1 failed, 135 passed, 1 warning in 3.11s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Minor 1 —— 删掉 `kept` 去重

改坏：`_map_and_verify` 里 `elif mapped not in kept:` → `else:`。

**红**：
```
FAILED tests/test_model_judging.py::TestKeptIsDeduplicated::test_two_words_mapping_to_one_canonical_signal
FAILED tests/test_model_judging.py::TestKeptIsDeduplicated::test_duplicate_reported_word_keeps_one
2 failed, 134 passed, 1 warning in 3.63s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Minor 2 —— 把两个原因合成一个

改坏：`reason = (...)` 的三元表达式换成单一文案
「该信号在要求的信号列表里没有对应项，或原文里没出现过」。

**红**：
```
FAILED tests/test_model_judging.py::TestDroppedReasonIsDistinguishable::test_invented_signal_is_reported_as_invented
FAILED tests/test_model_judging.py::TestDroppedReasonIsDistinguishable::test_missed_signal_is_reported_as_missed
2 failed, 134 passed, 1 warning in 3.42s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

#### Minor 3 —— 删掉重复 `ev_code` 的去重

改坏：`validate_citations` 里 `if item.ev_code in accepted_codes: ... continue` 整块删掉。

**红**：
```
FAILED tests/test_model_judging.py::TestDuplicateEvidenceReference::test_duplicate_ev_code_yields_one_accepted
1 failed, 135 passed, 1 warning in 3.64s
```

**绿**（改回）：
```
136 passed, 1 warning in 2.42s
```

> 全部变异都改在同一处最小面上（如 `normalize_text` 改用等价的 `normalize_for_match`，
> 避免引入 `NameError` 让「红」变成导入错误而不是断言失败），
> 改完立刻 `diff` 确认工作区与改前逐字一致（`IDENTICAL - restore clean`）。

---

### 对纯计算路径的影响

**这一轮有意改了 V3.1 已上线的纯计算路径行为** —— 删了两条兜底。
影响面如下。

#### 变了什么

| 场景 | 改前 | 改后 |
|---|---|---|
| 要求原文整串出现在证据里，但没有任何信号命中（例：`text="熟悉Java开发"`、`signals=["Redis"]`、证据含「熟悉Java开发经验，负责订单系统」） | `hit_signals == ["熟悉Java开发"]`（**全集外的伪信号**） | `hit_signals == []` |
| 能力名裸子串命中（例：`capability="Go"`、原文「使用 Golang 重构网关」） | `hit_signals == ["Go"]` | `hit_signals == []` |

实测（脚本跑出来的实际输出）：

```
A: effective_signals = ['Redis']
A: matched now = []
A: state/score now = 简历未证明 None

B: effective_signals = ['Go']
B: matched now = []
B: state/score now = 简历未证明 None

C: state/score = 满足 4 2        # 正常命中，未受影响
```

> ⚠️ 上面 C 组是**多信号**夹具（命中 2 个信号 → 满足 4 分），
> 与下面新表最后一行「正常命中（`signals=["Java"]`）→ 部分满足 / 2」**不是同一个夹具**
> —— 一个命中 2 个信号、一个命中 1 个。相邻出现容易以为前后打架，不是矛盾。

#### 影响有多大 —— **按实测重写（第二轮更正）**

> **更正声明**：上一版这一节写的是
> 「单条证据的兜底命中从 1 变 0，**state/score 不变**（n≤1 与 n=0 同档）」。
> **这句话是错的。**
> 它来自控制器修复单里的一句影响面判断，实现者原样抄进了报告；
> 而报告**自己实测出来的输出**（`state/score now = 简历未证明 None`）
> 就与这句散文矛盾 —— 把一次会把「部分满足」掉到「简历未证明」的
> 可见行为变更说成无影响，比代码缺陷更危险。
> 下面按实测表重写。

**实测表（OLD→NEW）**：

| 场景 | 改前 | 改后 |
|---|---|---|
| 文本兜底唯一命中（`text="熟悉Java开发"`、`signals=["Redis"]`） | 部分满足 / 2 | **简历未证明 / None** |
| 能力名兜底唯一命中（`capability="Go"` /「Golang」） | 部分满足 / 2 | **简历未证明 / None** |
| 一条真命中 + 一条兜底命中（`signals=["Redis"]`，证据一「使用 Redis 缓存订单数据」、证据二「熟悉Java开发经验…」） | 满足 / 4 | 部分满足 / 2 |
| 门槛 `required_signals` **为空** + 能力名兜底 | 部分满足 / 2，`gate_state=通过` | 简历未证明 / None，**`gate_state=未提及`** |
| 门槛 `required_signals` 非空 | 通过 | 通过（不变） |
| 正常命中（`signals=["Java"]`，证据「使用 Java 开发订单系统」） | 部分满足 / 2 | 部分满足 / 2（不变） |

复现方式（不是凭推理，是并排跑出来）：把 `6f783ed^` 的 `judging.py` 取成临时模块，
与当前 `judging.py` 对同一组夹具各跑一遍 `match_evidence` + `judge_requirement`，
逐行打印 `matched` / `state` / `score` / `gate_state`。上表与复审者的实测表**逐行一致**。

**四条要点**：

1. **state 与 score 都变** —— 不是「只影响跨过 `required_signals_hit=2` 的那类」。
   根因在 `judging.judge_requirement`：

   ```python
   matched = match_evidence(requirement, evidences)
   if not matched:
       return _unproven_outcome(requirement, evidences)
   ```

   0 条命中**根本走不到** `apply_anchor_table`。
   （`apply_anchor_table` 里 n≤1 与 n=0 同档这句话**本身没错** ——
   但纯计算路径的最终 outcome **不经过那一层**：短路先返回「简历未证明」。）
   所以凡是「唯一命中靠兜底」的要求：
   **部分满足(score 1–2) → 简历未证明(score None)**，state 与 score 都变。
2. **还有第四处可见变更：`gate_state` 的翻转。**
   门槛 `required_signals` 为空时，`judge_gate` 判「`hits` 非空**或** `matched` 非空 → 通过」。
   删掉兜底后 `matched` 变空，而 `required_signals` 为空时正向命中必然为空，
   于是 `gate_state` 从 `通过`翻成 `未提及`。
   门槛 `required_signals` **非空**时不变（`judge_gate` 扫全部证据，不看 `matched`）。
3. **方向是收紧**：命中数只可能变少，不会变多。
4. **删掉上一版那句方向写反的断言**：
   「改前可能被兜底捞成 1 个命中（**多半仍是「简历未证明」**…）」——
   改前 1 命中进锚定表是「**部分满足**」(score 1 或 2)，不是「简历未证明」。

#### 候选集构成也在收缩（第二轮新增 —— 上一版没写这条）

`build_candidates` 的两个来源是分开的：

- `strict` 来自 `match_evidence`（信号词面命中）
- `similar` 来自 `covered_ratio`（相似召回）

删掉兜底后，一条原本**靠兜底**进 `strict` 的证据，
可能**同时掉出 `strict`、又进不了 `similar`** ——
因为 `covered_ratio` 也按词边界判，`go` 不覆盖 `golang`。

实测（`capability="Go"`、证据「使用 Golang 重构网关」）：

```
改前: strict=['E01']  similar=[]   → 候选集 = ['E01']
改后: strict=[]       similar=[]   → 候选集 = []
```

**后果：这条证据整条从模型视野里消失 —— 模型再也没机会否它。**
纯计算路径上它同样从「有命中」变成「无命中」，
所以**两条路径是同步收紧的** —— 「两条路径可比」这条约束**没有被破坏**。

**这是面向用户的可见变更**：用户展开「可展开查看检索范围」时，
检索轨迹里少了这条证据。方向是**更严**，不是漏搜 ——
这条证据本来就没有任何信号命中。

#### 什么时候会看到差别

- **唯一命中靠兜底的要求**（没有任何信号词面命中，
  靠「要求原文整串」或「能力名裸子串」捞出那一次命中）：
  改前「部分满足」(score 1–2)，改后「简历未证明」(score None)。
- **兜底凑出了第 2 个命中**的要求：改前「满足 / 4」，改后「部分满足 / 2」。
- **门槛 `required_signals` 为空**的要求：`gate_state` 由「通过」翻成「未提及」。
- **候选集里靠兜底进来的证据**：从检索轨迹里消失（见上一节）。

方向明确是收紧：命中数只可能变少，不会变多。

---

### 改动文件

- `backend/app/services/judging.py` —— 删两条兜底；`effective_signals` docstring 第 3 条改措辞；
  `match_evidence` docstring 写明不变量；去掉不再用的 `normalize_text` import。
- `backend/app/services/model_judging.py` —— `JUDGING_PROMPT_VERSION` v2→v3；
  `JUDGING_SYSTEM` 第 4 条改「原文／动作／技术」并补技术栏例子；
  抽出 `_map_and_verify`（映射逻辑的唯一实现，返回带原因的丢弃明细）；
  `map_signals` 改为薄包装（**公开两元组签名不变**）；
  `validate_citations` 用 `_map_and_verify` 拿原因、`dropped` 的 `reason` 可区分；
  重复 `ev_code` 去重（重复那条进 `rejected`）。
- `backend/tests/test_judging.py` —— 新增 `TestHitSignalsStayInsideUniverse`（5 条）。
- `backend/tests/test_model_judging.py` —— 新增 6 个测试类（16 条）；`_cand()` 夹具加
  `action`/`tech` kwarg。
  （**以上是第一轮修复的数字。第二轮又加了 3 条**：两条补成「正例上也咬合」的子集断言、
  一条钉住重复 `ev_code` 的 `hit_signals` 字段。全量从 438 → **439 passed**。）

**未触碰**：`backend/app/api/v1/analysis.py`、`backend/app/services/persistence.py`、
`backend/exp/`、`frontend/`、`docs/superpowers/plans/`。
`anchors.py` / `scoring.py` / `vocabulary.py` / `judge_gate` 一行未动。

---

### 自查

- **不变量成立**：纯计算路径命中集 ⊆ `effective_signals(req)`，
  由 `test_three_evidence_with_different_signals`、
  `test_hit_set_is_a_subset_after_text_fallback_removal`、
  `test_requirement_text_fallback_is_gone`、
  `test_capability_substring_does_not_create_a_hit` 四条钉住。
- **两条路径同一份信号全集**：纯计算路径与模型路径都调 `judging.effective_signals`。
- **两条路径同一个匹配函数**：都走 `vocabulary.signal_matches`。
  裸子串兜底已删，纯计算路径不再有第二个匹配器。
- **两条路径同一份匹配对象**：都走 `judging.evidence_haystack`（原文 + 动作 + 技术）。
  门槛判定 `judge_gate` 另有一份自己的 haystack —— 它不走命中信号数，
  没有可比性要求，**PRD 冻结，未动**。
- **公开签名未变**：`map_signals(reported, requirement_signals, haystack)
  -> Tuple[List[str], List[str]]` 与 `validate_citations(...)
  -> Tuple[List[AcceptedEvidence], List[Dict], List[Dict]]` 均未变，
  Task 6/7 的解包方式不受影响。
- **映射逻辑只有一份**：`_map_and_verify` 是唯一实现，`map_signals` 是薄包装，
  `validate_citations` 调详细版 —— 不会漂。
- **丢信号不丢证据、不丢推理**（Task 4 口径）—— 有专门用例钉住。
- **版本已 bump**：提示词正文改了，`JUDGING_PROMPT_VERSION` 同步到 `v3`。
- **提交纪律**：只 `git add` 本单四个文件（未用 `git add -A`）；
  `git diff --cached --name-only` 只有这四个；
  （第二轮是 **5 个文件** —— 多了两份报告的更正，用 `git add -f` 指定路径加的。）
  敏感文件扫描 `git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"` 无输出。
  另有会话同时在改 `docs/superpowers/plans/` 与 `frontend/`，**未暂存、未提交**。
- **未越界**：只改了修复单点名的四个文件；未改 `anchors.py` / `scoring.py` /
  `vocabulary.py` / `judge_gate`；未加计划外的抽象。

---

### 问题与顾虑

1. **本轮改了纯计算路径的既有行为（有意为之）。** 影响面见「影响有多大」一节
   （**第二轮已按实测重写**）：命中数只可能变少不会变多，方向是收紧；
   但**「唯一命中靠兜底」的要求会从「部分满足」掉到「简历未证明」**，
   门槛 `required_signals` 为空时 `gate_state` 由「通过」翻成「未提及」，
   靠兜底进候选集的证据会从检索轨迹里消失。
   上线前若要保守，可考虑先只上模型路径那一侧的修复。
2. **`_map_and_verify` 是新的内部函数** —— 计划里没有它。
   它是满足「公开两元组签名不许改」与「原因要可区分」两条约束的最小手段，
   映射逻辑仍只有一份。计划 Task 6 的 `validate_citations` 调用点不受影响。
3. **报告数字会漂**：本仓库另有会话在同时改动，全量条数每次都可能不同。
   本报告记的是实际输出（基线 417 / 第一轮修复后 438 / 第二轮修复后 **439**）。
4. **停机报告条件均未触发**：`test_match_by_capability_name` 删掉兜底后仍绿；
   本单开工时目标四个文件上**没有**别人未提交的改动（`git status` 干净）。
5. `map_signals` 的公开返回形状里 `lost` 仍只是「模型原话」列表，
   **原因只在 `validate_citations` 的 `dropped` 里可见**。
   若将来需要「谁丢了哪个词、为什么」出现在 `map_signals` 的返回值里，
   需要再动公开形状 —— 本单按约束没动。
