# Task 4 报告：模型层的数据结构、提示词与解析

## 实现了什么

按 brief 逐字实现，新增两个文件（未触碰任何既有文件）：

### `backend/app/services/model_judging.py`（新建）

- `JUDGING_PROMPT_VERSION = "v2"` —— 提示词版本号，改提示词要 bump
- `VALID_VERDICTS: Tuple[str, ...] = ("满足", "部分满足", "简历未证明")`
- `ModelEvidence` / `ModelJudgement` 两个 dataclass（`ev_code` / `counts` / `hit_signals` / `why`；`evidence` / `reasoning` / `verdict` / `score`）
- `build_judge_prompt(requirement, candidates) -> str` —— 拼单条要求的判定提示词
- `JUDGE_SCHEMA_HINT` —— 输出 JSON 形状提示
- `JUDGING_SYSTEM` —— 系统提示词（写死职责边界：只判一条、不算分数、只能在候选集里挑、`hit_signals` 不得编造）
- `parse_judge_response(raw) -> ModelJudgement` —— 解析 + 结构校验

两个关键设计点（均按 brief 原样落地，未自行改动）：

1. **信号全集用 `effective_signals(requirement)`**，不是 `requirement.signals`。
   控制器在 brief 里的修正已生效：门槛要求多出 `gate_rule.required_signals`，
   普通要求多出 `capability`。校验那一步（Task 5）映射回的是同一个全集，
   两边命中数才对得上 —— 否则「模型判的」和「降级判的」就是两套口径。
2. **抛异常的边界**：`不是对象 / 没有 evidence 数组 / 状态非法 / 分数不是整数` → 抛，
   由调用方兜底成纯计算。**分数超出 1–5、状态与分数不匹配 → 不抛**，
   留给对账那一步记差异，由锚定表裁决。

一处极小的偏离（已在提交里）：brief 的代码把 `Tuple` 导入了却没用；
我把它写成 `VALID_VERDICTS: Tuple[str, ...] = (...)`，
既用上了导入，又与 brief 的接口声明 `VALID_VERDICTS: Tuple[str, ...]` 对齐。
提示词、schema hint、system prompt、解析逻辑均逐字未动。

### `backend/tests/test_model_judging.py`（新建）

brief 给出的 12 条用例逐字落地：
`TestParseJudgeResponse` 10 条（合法输出 / 非对象 / 缺 evidence 数组 / 非法状态 /
非整数分数 / 越界分数不抛 / 状态分数不匹配不抛 / 无 ev_code 的条目跳过 /
缺 hit_signals 变空列表 / 未证明允许 null 分数），
`TestBuildJudgePrompt` 2 条（信号全集齐全 / 候选集即全部范围）。

## 测试与结果

### TDD 证据 — RED

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```

实现前：

```
ImportError while importing test module 'D:\...\backend\tests\test_model_judging.py'.
tests\test_model_judging.py:18: in <module>
    from app.services.model_judging import (  # noqa: E402
E   ModuleNotFoundError: No module named 'app.services.model_judging'
=========================== short test summary info ===========================
ERROR tests/test_model_judging.py
1 error in 0.50s
```

失败原因符合预期：模块尚不存在。

### TDD 证据 — GREEN

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```

```
............                                                             [100%]
12 passed, 1 warning in 2.56s
```

那 1 条 warning 是 pytest-asyncio 的 `asyncio_default_fixture_loop_scope` 弃用提示，
全仓库既有，与本次改动无关。

### 全量测试

```
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```

```
=========================== short test summary info ===========================
FAILED tests/test_analysis_id_space.py::TestSubmittedIdIsTheReportId::test_returned_id_is_not_a_job_id
1 failed, 358 passed, 6 warnings in 10.19s
```

**这一条失败与本任务无关。** `tests/test_analysis_id_space.py` 是未跟踪文件，
属于同仓库另一个会话在做的事（`app/api/v1/analysis.py`、`app/services/persistence.py`
也是对方未提交的改动）。失败内容是提交分析接口返回的 `job_id` 落进了
`jobs` 表的 id 空间（`assert as_job is None or as_snap is not None`），
与 `model_judging` 没有任何引用关系。我的模块在失败的那个用例里根本没被 import。

我的两个文件定向跑是 12/12 全绿；除这一条外，仓库其余 358 条全绿。

## 文件

- 新建：`backend/app/services/model_judging.py`
- 新建：`backend/tests/test_model_judging.py`
- 未修改任何既有文件（`git status` 里其余条目均为另一会话的在制品）

## `verdict` 标记检查（Task 9 依赖）

用脚本从 `app/services/structuring.py` 与 `app/services/evidence.py` 的源码里
把两处 `schema_hint` 三引号字面量抽出来实测：

```
structuring verdict in hint: False | evidence in hint: False
evidence   verdict in hint: False | evidence in hint: True
```

结论：**结构化与证据抽取两个 schema hint 都不含 `"verdict"`。**

因此 Task 9 可以安全地用 `"verdict" in schema_hint` 识别判定阶段 ——
三段互不冲突：

| 阶段 | 特征 |
|---|---|
| 结构化 | 无 `"verdict"`、无 `"evidence"` |
| 证据抽取 | 含 `"evidence"`、无 `"verdict"` |
| 逐项判定（本任务） | 含 `"verdict"`（也含 `"evidence"`） |

注意判定阶段同时含 `"evidence"`，所以**不能用** `"evidence" in schema_hint`
来识别抽取阶段 —— 判据必须落在 `"verdict"` 上。
本任务未修改那两个 hint（属于别的模块与别的任务）。

## 自查发现

逐条对着「先写证据、再写推理、最后落结论」的要求重读了提示词：

- **顺序写死了。** 用户提示词结尾的【要求】段：「先写证据，再写推理，最后落结论。
  reasoning 里先说『哪条证据说明了什么』，再说『所以这条要求满足到什么程度』。」
  `JUDGE_SCHEMA_HINT` 的 `reasoning` 字段值也写着「先证据，再推理，最后结论」。
  先落结论再找证据会让模型为了自圆其说而挑证据，这个顺序是功能性的，不是修辞。
- **禁止越界。** system prompt 第 3 条（候选集是等价检索划定的范围，
  范围之外的经历你没有看到，也不要去找）+ 用户提示词候选段那句
  「范围之外的经历你没有看到，也不要去找」。
- **禁止编造信号。** system prompt 第 4 条：`hit_signals` 只能填给定信号列表里的词，
  且必须是该证据原文里真的出现过的词，填了也会被丢掉。
- **判据严格性。** `counts` 的 true 条件写清了「实际做过」而非「知道/接触过/列在技能栏」，
  且要求「经历的动作与要求对得上」，并给了「宁可少认，不可乱认」的取舍方向。
- **分工写进提示词。** 第 2 条明说模型不计算分数、锚定表说了算，
  模型给的分只作对照 —— 避免模型把「给分」当任务。
- **未过度构建。** 没有额外加校验函数、基类、注册表；本任务只有 brief 要求的那些导出。
- **类型标注齐全**，模块 docstring 用中文讲「为什么」，与仓库既有风格一致。

## 问题与顾虑

1. **全量套件有 1 条红**（上文已说明，属另一会话在制品）。若在对方收工前复核，
   可能会看到它在移动。我没有碰它，也不该碰。
2. **`parse_judge_response` 里两处宽松的 `bool()` / `int()` 转换**（brief 原样）：
   - `bool(item.get("counts"))`：若模型把 counts 写成字符串 `"false"`，
     Python 里非空字符串为真，会得到 `True`。
   - `int(raw_score)`：`"5"`、`5.7`、`True` 都会被转成整数。
   这属于「模型输出形状不严格」的边角。按 brief 的分工，
   Task 5 的校验那一步正是负责把模型报来的东西映射回规范，
   若要收紧语义（例如 `counts` 必须是真布尔），建议在 Task 5 统一处理，
   本任务按 brief 原样保留，未擅自加严。
3. **测试文件里 `ModelEvidence` / `ModelJudgement` 两个导入未被使用**（brief 原样）。
   仓库没有配置 flake8/ruff，所以不会报错；保留是为后续任务复用这两个类型。

## 提交

```
fb1deaa feat(判定): 模型层的数据结构、提示词与解析
```

---

## 修复轮（评审 1 Important + 1 Important + 7 Minor）

评审抓到的 9 条全部改完，只动了两个文件：
`backend/app/services/model_judging.py` 与 `backend/tests/test_model_judging.py`。

### Important 1 — 守卫测试真的守住了

**问题**：原 `test_prompt_lists_the_whole_signal_universe` 断言 `signal in prompt`，
搜的是**整个**提示词。夹具的 `text`（含「本科及以上」「Java」）、
`capability`（渲染成「能力名：后端开发」）、
`gate_rule`（原来直接吐 dict repr，里面就有「本科及以上」）
三处都恰好含那些词 —— 把 `effective_signals` 换回 `requirement.signals`，
测试照样绿。守卫是空的。

**改法**（两处都做）：

1. **只解析「需要被证明的信号」那一段，并比集合。**
   新增 `TestBuildJudgePrompt._signal_section(prompt)` 静态方法：
   按 `【需要被证明的信号】` 切开，取后面第一行非空内容；
   断言 `listed == set(effective_signals(req))`。
   （不是 splitlines()[1] —— 那个下标依赖信号段前面恰好有个空行，
   太脆。改成「第一行非空」以后，加减提示词行数都不会误伤。）

2. **换夹具。** `text` 改成「熟悉分布式系统的一致性设计」，
   既不含门槛信号「本科及以上」，也不含能力名「高并发架构」，
   而且与能力名不是同一件事。`capability` 改成「高并发架构」
   （原文里是「一致性设计」，两件事）。
   断言里额外钉了一句 `expected == {"Java", "本科及以上", "高并发架构"}`，
   防止有人改了夹具还让断言跟着一起松。

另外补了一条 `test_naive_whole_prompt_search_would_have_been_a_false_pass`，
用**故意**让原文含「Java」、门槛规则含「本科及以上」的夹具，
先断言 `in prompt` 会命中（证明整段搜词是无效守卫），
再断言信号段比集合仍然成立 —— 把「为什么必须限定在信号段」写成测试。

### Important 2 — `counts` 按模型本意解析

**问题**：`counts=bool(item.get("counts"))` 把 JSON 字符串 `"false"` 读成 `True` ——
模型明说这条证据不算，系统却算成算数，与提示词自己的「宁可少认，不可乱认」相反。

**改法**：新增 `_parse_counts(raw)`，显式映射，映射表写进 docstring：

| 模型给的 | 读成 |
|---|---|
| `true` / `false`（JSON 布尔） | 本身 |
| `"true"` / `"1"` / `"yes"` / `"是"`（去空白、忽略大小写） | `True` |
| 其它任何字符串（含 `"false"`、`"0"`、`""`、`"no"`、`"否"`） | `False` |
| `1` / `0`（数字；其它数字一律 `False`） | `True` / `False` |
| `null` / 缺字段 | `False` |

**不抛异常**（控制器决定：映射 faithfully，不 raise）——
抛了就等于整条判定退回纯计算，模型写的那段推理（要给用户看的）白费了。
**只有明确说「是」的才算真**，其余一律按「不算」处理。

新增 `TestParseCounts` 共 14 条，逐行覆盖映射表的每一行，
外加一条 `test_never_a_non_bool_becomes_true_unless_it_says_true` 兜底。

### Minor 3 — 分数统一按数字处理

**问题**：`int(raw_score)` 把 `5.7` 静默截断成 5，字符串 `"5.5"` 却抛 ——
同一个 5.5 换个 JSON 类型就一个能读一个不能读，说不通。

**改法**：新增 `_parse_score(raw)`：
`int` 原样；`float` / 带小数的数字字符串 → 截断成 `int`；
`bool` → 抛（`True` 当 1 分没意义；注意 bool 是 int 的子类，必须显式挡）；
其它 → 抛（读不出来就是读不出来）。
抛的是「读不出来」，不是「分数不合理」—— 超出 1–5 的分数仍旧留着对账。

测试：`5.7` → 5、`"5.5"` → 5、`True` → 抛、`"很高"` → 抛。

### Minor 4 — 顺序规则进 `JUDGING_SYSTEM`

`llm.py:384-387` 把 system + schema_hint + user 拼成**一条** user 消息，
没有真正的 system role —— `JUDGING_SYSTEM` 只是前缀。
所以顺序规则不能只挂在 user 提示词的尾巴上。
在 `JUDGING_SYSTEM` 里加了一条：

> **输出顺序：先写证据（evidence），再写推理（reasoning），最后落结论（verdict/score）。**
> （`llm.py` 把 system 与 user 拼成一条消息，所以这条顺序不能只写在提示词尾巴上。）

`build_judge_prompt` 尾巴那条原文保留（brief 说不要删）。
`JUDGE_SCHEMA_HINT` 的 JSON 键顺序与字段名一字未动（后续任务按
`"verdict" in schema_hint` 分派），另加一条测试钉住键序。

### Minor 5 — 信号规则对齐 `signal_matches`

**问题**：`JUDGING_SYSTEM` 说 `hit_signals` 必须是原文里「真的出现过」的词，
比校验器 `vocabulary.signal_matches`（`vocabulary.py:213-231`）更严 ——
后者有词项级路径：证据的词项可以**落在**信号里面。
提示词若更严，模型就少报，两条路径命中数不同，「换了一套口径」。

**改法**（先按 `vocabulary.py:213-231` 核对过，再用
`signal_matches("Java后端开发", "Java")` 与
`signal_matches("Java后端开发", "Java语言")` 实跑确认两条都为 True）：

> `hit_signals` 只能填**给定信号列表**里的词，而且必须**这条证据原文能对上**——
> 按组成词对就行，不必逐字出现：原文写「Java后端开发」，
> 可以命中信号「Java」，也可以命中「Java语言」（`java` 这个词项落在信号里）。
> 原文里对不上的词不要填 —— 填了也会被丢掉。

测试 `test_signal_rule_matches_signal_matches_semantics` 同时钉住
提示词措辞与校验器契约（跑一次真的 `signal_matches`）。

### Minor 6 — `rubric` / `gate_rule` 不再吐 Python repr

新增 `_render_mapping` / `_render_value`：渲染成「标签：值；标签：值」，
列表用「、」连接，布尔读成「是/否」，空值读成「（无）」。
已知键名有中文标签表（`required_signals` → 必需信号、
`min_years` → 最少年限 等），未知键名保留原键。
信息一点没丢，只换了渲染。

### Minor 7 — 候选渲染路径补测

新增 `test_prompt_renders_candidates`：造一条 `MatchedEvidence`
（`EvidenceBlock` 带 `ev_code="E07"`、`raw_quote`、`role="主导"`、
`time_range`、`result_quant`），断言 `E07`、原文、角色、年份、
「有量化成果」都进了提示词。
`MatchedEvidence.evidence` 或 `EvidenceBlock.raw_quote` 改名字就会红。
另加 `test_prompt_pins_the_evidence_first_order` 钉住「先写证据」。

### Minor 8 — 未使用的 import

`ModelEvidence` / `ModelJudgement` 现在被用上了：
`test_valid_response` 里加了 `isinstance(m, ModelJudgement)` 与
`isinstance(m.evidence[0], ModelEvidence)` —— 比删 import 更有用。

### Minor 9 — 模块 docstring 改成实情

原来写「每一道校验都要能单独触发」，读起来像本层要把信号映射、
原文回查、对账都做了 —— 那是 Task 5 的活。
改成明说：**本层只做结构校验**（是不是 JSON 对象、evidence 是不是数组、
状态是不是三态之一、分数能不能读成整数、`counts` 是什么）；
**本层不做**：信号映射、原文对上、对账 ——
交给下一层用 `vocabulary.signal_matches` 判，并说明这是分层不是漏掉。
测试文件的 docstring 同步改。

### 守卫测试的变异验证

**变异改动**（`backend/app/services/model_judging.py`，`build_judge_prompt` 内）：

```python
-    signals = effective_signals(requirement)
+    signals = list(requirement.signals or [])  # MUTATION-PROBE: TEMPORARY
```

**命令**：

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```

**结果（变异后）**：

```
FAILED tests/test_model_judging.py::TestBuildJudgePrompt::test_prompt_lists_the_whole_signal_universe
FAILED tests/test_model_judging.py::TestBuildJudgePrompt::test_naive_whole_prompt_search_would_have_been_a_false_pass
2 failed, 35 passed, 1 warning in 3.12s
```

失败断言行（`tests/test_model_judging.py:320`）：

```
E       AssertionError: 信号段只列了 {'Java'}，应为 {'高并发架构', '本科及以上', 'Java'} —— 提示词与纯计算路径不是同一份信号了
E       assert {'Java'} == {'Java', '本科及以上', '高并发架构'}
```

**恢复后**：

```
37 passed, 1 warning in 1.99s
```

守卫确实咬住了。

### 覆盖与测试结果

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
→ 37 passed

cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
→ 384 passed, 6 warnings
```

**关于「已知的他会话失败」**：
`tests/test_analysis_id_space.py::test_returned_id_is_not_a_job_id`
在本次跑的时候已经**绿**（4 passed）—— 那条红是他会话的在制品，
他那边收工后已经不红了。我没碰 `analysis.py` / `persistence.py`，
也没 stash 任何东西。全量套件 384 条全绿，无任何 foreign failure。

### 没能做的

无。9 条评审意见全部落实，两条 Important 都做了变异验证。

---

## 复审后的小修（4 条 Minor）

任务已 Approved，实现与两条 Important 都已落地并验证。
这一节记的是评审留下的 4 条 Minor —— 前两条与本任务已经犯过两次的
「给开发者看的话混进模型上下文」「断言空跑」是同一类，所以趁热修掉。

### 1. `JUDGING_SYSTEM` 里混进了给开发者看的括号注释

原句（每次请求都发给模型）：

```
**输出顺序：先写证据（evidence），再写推理（reasoning），最后落结论（verdict/score）。**
（`llm.py` 把 system 与 user 拼成一条消息，所以这条顺序不能只写在提示词尾巴上。）
```

**改法**：删掉括号句，理由挪到常量上方的 Python 注释里：

```python
# 顺序规则写在 system 里，不只写在提示词尾巴上 ——
# `llm.py` 把 system 与 user 拼成**一条** user 消息，
# 没有真正的 system role：尾巴被删或组装方式一变，顺序就没人管了。
# （这条理由是给开发者看的，不进提示词。）
JUDGING_SYSTEM = """...
```

提示词里「输出顺序」那句本身一字未动 —— 只搬走了实现说明。

**顺带扫了提示词其余部分**，另有两处开发者口吻：

| 原文 | 改成 | 为什么 |
|---|---|---|
| 「分数由**下游的确定性锚定表**算出 …… 以**锚定表**为准」 | 「最终分数由**系统按一张固定的评分表**确定 …… 以**系统的评分**为准」 | 「下游」「锚定表」是本项目的内部叫法，模型不知道那是什么，等于在说给它听的行话。 |
| 「判错了**下游**还有兜底」 | 「判错了**系统**还有兜底」 | 同上，「下游」对模型没有指向。 |

其余部分复核后保留：`hit_signals` / `counts` / `verdict` / `score`
那些是给模型看的字段名与取值约定；「候选集是等价检索划定的范围」
说的是模型眼前的事实，不是实现细节，保留。

`build_judge_prompt` 的提示词正文也扫过：候选证据那一段的
「（由等价检索得到，逐字摘自简历。范围之外的经历你没有看到，也不要去找）」
是对模型讲的事实，保留。模块 docstring 里的「本层」「下一层」是
Python 侧的说明，不进提示词，保留。

### 2. `_render_mapping` 静默丢掉非字典的值

`structuring.py:323` 写的是 `rubric=item.get("rubric") or {}` ——
`or {}` 只挡住 `None` 与空串，**挡不住字符串**：
结构化模型返回 `rubric="有三年以上 Java 商业系统开发经验"` 时，
那是个 truthy 的字符串，会原样传进 `_render_mapping`。
旧写法 `if not isinstance(mapping, dict) or not mapping: return "（无）"`
把它渲染成「（无）」—— 判据就这么没了，提示词上写着「判据：（无）」，
模型看不到任何内容，也没收到任何报错。

**改法**：

```python
if mapping is None:
    return "（无）"
if not isinstance(mapping, dict):
    text = str(mapping).strip()
    return text if text else "（无）"
if not mapping:
    return "（无）"
```

只有真正空/None 才是「（无）」；非字典渲染它自己。
docstring 里补了这条契约与它的来源（`structuring.py:323`）。

**新测试** `test_string_rubric_is_not_silently_dropped`：
字符串 rubric 的内容必须在提示词里，且不得出现「判据：（无）」。
另有 `test_empty_rubric_line_is_omitted` 守住另一头 ——
空 dict 是 falsy，`build_judge_prompt` 整行都不出「判据」。

### 3. 角色断言空跑

`test_prompt_renders_candidates` 原来断言 `"主导" in prompt`，
而夹具的 `raw_quote` 是「主导过基于 Java 的交易系统重构」—— 原文里
本来就有「主导」二字。这条断言不守角色的渲染：
把 `EvidenceBlock.role` 改个名、或者干脆不渲染，测试照样绿。

**改法**：断言渲染出来的形式 —— 「角色 主导」。

另加两条把角色整个守住：

- `test_role_is_rendered_as_a_field`：用原文里没有的角色词「负责人」，
  断言「角色 负责人」在提示词里；原文不含「负责人」，
  所以这条不依赖原文（另附一条 `assert "负责人" not in ev.raw_quote` 自证）。
- `test_missing_role_falls_back_to_a_default`：role 缺失时渲染成「角色 参与」，
  模型不能看到空的角色栏。

#### 变异验证 —— 角色断言确实咬得住

**改动**（`model_judging.py`，`build_judge_prompt` 的候选头行）：

```diff
-        head = f"- {ev.ev_code}｜角色 {ev.role or '参与'}"
+        head = f"- {ev.ev_code}"
```

**命令**：

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```

**结果**：`3 failed, 39 passed`

失败的三条与断言行：

```
FAILED tests/test_model_judging.py::TestBuildJudgePrompt::test_prompt_renders_candidates
FAILED tests/test_model_judging.py::TestBuildJudgePrompt::test_role_is_rendered_as_a_field
FAILED tests/test_model_judging.py::TestBuildJudgePrompt::test_missing_role_falls_back_to_a_default
```

失败点分别是：

```
>       assert "角色 主导" in prompt
E       AssertionError: assert '角色 主导' in '…- E07｜2021–C2023｜有量化成果\n  原文：主导过基于 Java 的交易系统重构\n…'
>       assert "角色 负责人" in prompt
E       AssertionError: assert '角色 负责人' in '…- E08\n  原文：重构过基于 Java 的交易系统重构…'
>       assert "角色 参与" in prompt
E       AssertionError: assert '角色 参与' in '…- E09\n  原文：做过 Java 相关开发…'
```

**恢复**：

```diff
+        head = f"- {ev.ev_code}｜角色 {ev.role or '参与'}"
```

恢复后 `42 passed`。

顺带说明：旧写法若改成 `assert "主导" in prompt`，
上面这个变异**不会**让它变红 —— 这正是它空跑的原因。

### 4. 信号规则比校验器宽（ASCII 词边界）

旧句「按**组成词对**就行，不必逐字出现」邀请一种读法：
「SpringBoot」里有「Spring」。但校验器
`vocabulary.contains_signal` 对纯 ASCII 的信号要求词边界
（`(?<![a-z0-9])spring(?![a-z0-9])`），所以
`signal_matches("SpringBoot", "Spring")` 是 **False**。

多报无害（下游会丢掉对不上的信号，两条路径的命中数仍一致），
但提示词不该邀请一种校验器直接拒绝的读法。

**改法**（两句，保留原有「Java后端开发」例子）：

```
   按词项对就行，不必逐字出现：原文写「Java后端开发」，
   可以命中信号「Java」，也可以命中「Java语言」（`java` 这个词项落在信号里）。
   英文词项要看**词边界**：紧挨着别的字母不算同一个词，
   所以「SpringBoot」里并不包含独立的「Spring」。
```

**新测试** `test_signal_rule_states_the_ascii_word_boundary`：
先断契约本身（`signal_matches("SpringBoot", "Spring") is False`），
再断提示词里出现了「词边界」与「SpringBoot」。

### 覆盖与测试结果

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
→ 42 passed（修改前 37 passed，净增 5 条新测试）

cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
→ 389 passed, 6 warnings（修改前 384 passed）
```

全量套件无红，无 foreign failure。

### 未动的

- `JUDGE_SCHEMA_HINT` 的 JSON 键名与键序 —— 后面的任务按
  `"verdict" in schema_hint` 分派，一个字没改。
- `counts` 映射表与分数解析 —— 已复核通过，没碰。
- 信号映射、逐字核验、对账 —— 那是 Task 5 的活。
- 除 `model_judging.py` 与 `test_model_judging.py` 外，没有动任何文件。
