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

- **口径唯一**：全仓只有 `evidence_haystack` 一处拼串；
  `hit_signals`（纯计算）与 `map_signals`（模型）用的是同一个
  `signal_matches(nq, ns, terms)`，且 `nq` 都来自同一份拼串。
- **命中数不会被虚高**：一个模型信号只映射一个规范信号，`kept` 去重。
- **信号丢了证据不丢**：第 2 关只丢信号。
- **提示词与验证对象对齐**：模型能看到的动作与技术，与验证时用的拼串一致。
- **未越界**：只改了计划允许的四个文件；未改 `anchors.py` / `scoring.py` /
  `vocabulary.py`；未加计划外的抽象。

### 仍存的口径差异（已知，未修，属计划外）

1. `judging.match_evidence` 有两个兜底分支：能力名整串命中、
   要求原文整串命中（`hits = [requirement.text[:20]]`）。
   能力名本身在 `effective_signals` 里，模型路径能映射到；
   但**要求原文兜底产生的那一条不是规范信号**，模型路径无法产生。
   它只在「一个信号都没命中」时触发，是纯计算路径的保守兜底，
   不属于「匹配对象不同」，brief 也未要求统一 —— 故未动。
2. `judging.judge_gate` 自建 haystack（`raw_quote + " " + action + " " + tech`，
   不过滤空、不做归一）。门槛是**通过/不通过/未提及**这条独立轴，
   不参与「命中信号数→分数」，与模型路径无可比性要求，未动。

## 问题与顾虑

无阻塞问题。仅提示：`map_signals` 的「一个模型信号只对应一个规范信号」
在实现上体现为：候选规范信号按 `requirement_signals` 的顺序逐个试，
第一个**既映射得上又验证通过**的胜出（brief 原样）。
若首个候选映射得上但验证不通过，会继续试下一个 —— 最终仍只映射一个。
