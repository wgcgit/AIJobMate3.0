# Task 2 报告：候选集 —— 严格命中 ∪ 词面相似 Top-K；信号全集统一

提交：`d2f7632` feat(判定): 候选集加相似召回，信号全集统一成一份

## 实现内容

### 1. `effective_signals(requirement) -> List[str]`（`backend/app/services/judging.py`）

信号全集只有一份：词表回填的 `signals` + 门槛的 `required_signals` + 能力名 `capability`，去重保序。

`match_evidence` 改为调用它，不再自己拼信号列表 —— 纯计算路径与后续的模型路径共用同一份口径。

### 2. 候选集

- `SIMILAR_RECALL_K = 5`
- `@dataclass CandidateSet`：`strict` / `similar` 两个列表 + `all` 属性 + `codes()`
- `build_candidates(requirement, evidences, similar_k=SIMILAR_RECALL_K) -> CandidateSet`
  - strict = `match_evidence` 的结果
  - similar = 严格命中之外的证据，按 `covered_ratio(query, hay, terms)` 覆盖率排序取 Top-K，
    同分按 `ev_code` 排（可复现）；覆盖率 ≤ 0 的不召回
  - 相似召回的 `MatchedEvidence` 一律 `hit_signals=[]` / `signal_count=0` ——
    命中哪几个信号由模型判，字符串匹配器说了不算
  - `query = normalize_for_match(requirement.capability or requirement.text)`

### 3. `covered_ratio` 加入 vocabulary 导入

`from app.services.vocabulary import (contains_signal, covered_ratio, normalize_for_match, normalize_text, query_terms, signal_matches)`

## 测试

`backend/tests/test_judging.py` 新增两个类：

- `TestCandidateSet`（6 条）：严格命中归位 / 严格落空时相似召回 / 严格命中不重复召回 /
  召回条数封顶 / 毫不相干不召回 / `all` 严格在前
- `TestEffectiveSignals`（3 条）：含词表信号 / 含门槛正向信号 / 无重复

### TDD Evidence

**RED**（先写测试，后实现；实现用 `git stash push` 临时撤掉 `judging.py`）：

```
$ git stash push backend/app/services/judging.py
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py::TestCandidateSet tests/test_judging.py::TestEffectiveSignals -q
tests\test_judging.py:15: in <module>
    from app.services.judging import (  # noqa: E402
E   ImportError: cannot import name 'SIMILAR_RECALL_K' from 'app.services.judging'
1 warning, 1 error in 7.56s
```

**GREEN**（实现后）：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py -q
49 passed, 1 warning in 6.99s

$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
309 passed, 1 warning in 22.49s
```

（300 → 309，与预期一致。唯一的 warning 是 pydantic V2 的 `class Config` 弃用告警，
全量套件原本就有，与本次改动无关。）

### 变异验证（确认测试真的在测东西）

把 `scored[:similar_k]` 去掉封顶后：

```
FAILED tests/test_judging.py::TestCandidateSet::test_similar_recall_is_capped
1 failed, 5 passed
```

恢复后全绿。

## 文件改动

- `backend/app/services/judging.py`（+110 / -7）
- `backend/tests/test_judging.py`（+97）

## 需要说明的偏差：两条测试的夹具改了

**根因：Task 1 已经落地，本 brief 的示例场景不再成立。**

brief 里 `test_similar_recall_when_strict_misses` 用的是
`signals=["Java开发"]` + 证据「使用 Java 与 Spring Boot 搭建下单链路」，
断言 `cands.strict == []`。

但 Task 1 把判定层的信号匹配改成了**词项级**（`hit_signals` → `signal_matches`），
词表信号 `Java开发` 里的词项 `java` 落在证据里 → **严格命中**。
实测（改动前的 Task 1 代码）：

```
matched: [('E01', ['Java开发'])]
```

也就是说 brief 描述的「严格一个都命中不了」这个缺口，**Task 1 已经堵上了**。
brief 自己也标注了「描述的是 Task 1 之前的文件」。

所以这两条测试我保留了**断言原样**，只换了夹具，让场景落在
「信号词项与证据毫无重叠、但要求原文与证据有覆盖」这个
相似召回真正要救的缺口上：

| 测试 | brief 夹具 | 现在的夹具 |
|---|---|---|
| `test_similar_recall_when_strict_misses` | `signals=["Java开发"]` + 「使用 Java 与 Spring Boot…」 | `signals=["Docker"]` + 要求原文「熟悉 Kubernetes 集群运维」+ 证据「搭建了 Kubernetes 集群」 |
| `test_similar_recall_is_capped` | `signals=["Java开发"]` + 8 条「使用 Java 搭服务 N」 | `signals=["Docker"]` + 要求原文「熟悉 Java 后端开发」+ 8 条「使用 Java 搭服务 N」 |

brief 原夹具下，`test_similar_recall_is_capped` 虽然能过，但是**空过的**
（8 条全部严格命中 → `similar` 为空 → `len(similar) <= 5` 恒真），
并没有真正测到封顶。换成新夹具后 8 条都只能靠相似召回进来，断言 `== SIMILAR_RECALL_K` 才真的在测封顶。

另外 `test_similar_recall_does_not_duplicate_strict` 我也加厚了：
brief 的夹具里相似召回集恒为空，断言同样空过。现在让两种来源同时存在 ——
E01 命中信号「Docker」走严格，E02 只命中要求原文里的「Java」只能走相似召回，
断言两者归属正确。

`TestEffectiveSignals` 三条与 `TestCandidateSet` 其余三条**逐字照 brief 实现**。

## 自查发现

- `effective_signals` 把能力名也纳入信号 —— 查过对齐流程
  （`backend/app/services/alignment.py`）：`_signals_of()` 取的信号里已经包含
  `entry.name`，而 `capability = best.tag_name` 就是同一个字符串，
  所以对齐成功的要求不会因为这条新增而多算一项命中信号；
  对齐失败（兜底）时 `capability` 为 `None`，也不受影响。**无命中数虚高风险。**
- `build_candidates` 的相似召回用 `requirement.capability or requirement.text` 当查询串，
  而严格命中用的是 `signals`。所以「能力名」一旦非空，
  能力名相关的证据几乎必然严格命中 —— 相似召回的用武之地主要在
  「要求原文与证据有重叠、但词表信号对不上」的要求上。这与 brief 一致，未改。
- 排序用 `(-ratio, ev_code)`，同分按证据编号 —— 同样输入必得同样候选集，可复现。
- `CandidateSet.all` 是 property，返回新列表（`strict + similar`），不暴露内部列表。

## 遗留关切

1. 本任务的 `build_candidates` / `CandidateSet` 目前**还没有调用方** ——
   纯计算路径 `judge_requirement` 仍走 `match_evidence`，没走候选集。
   按 brief 这是预期的（模型路径是后续任务），但意味着这套代码目前是「备好但没接上」。
2. 相似召回的相似度用 `covered_ratio`（字符位置覆盖率）。
   它是**词面**度量，不理解同义 —— 「Redis缓存」与「redis缓存」能覆盖，
   「Kubernetes」与「K8s」不能。真正的同义召回要靠词表的 `synonyms`
   （`alignment._signals_of` 已把同义词写进 `signals`，会走严格命中）。
   也就是说同义能力走严格、不走相似 —— 这与「相似召回只是补充」的设计是一致的，
   但如果后续任务期望模型能看到同义证据，需要确认信号里已带同义词。

## 修复轮（评审 Important + 2 Minor）

评审对 Task 2 的实现给了通过，但指出一个 Important + 两个 Minor 的用例缺陷。
本轮只改这三处，不动其它任何东西。

### 改了什么

**1（Important）`test_similar_recall_does_not_duplicate_strict` 的夹具是空过的**

原夹具 `req = _req(signals=["Docker"], text="熟悉 Java 开发")` + E01「使用 Docker 部署服务」：
查询串「熟悉 java 开发」的词项在 E01 的 haystack「使用docker部署服务」里一个都没有，
`covered_ratio` 恒为 0.0 —— `build_candidates` 在 `ratio <= 0` 那一关就把 E01 跳过了，
`strict_codes` 排除压根没被执行到。把排除删掉，这用例照样绿。

新夹具让两条证据都严格命中且词项重叠：

```python
req = _req(signals=["Docker", "Java"])
a = _ev(code="E01", quote="使用 Docker 与 Java 部署服务")
b = _ev(code="E02", quote="使用 Java 开发订单系统")
cands = build_candidates(req, [a, b])
assert {m.evidence.ev_code for m in cands.strict} == {"E01", "E02"}
assert cands.similar == []
```

排除还在 → 相似召回一条都不收；排除没了 → 两条都会因词项重叠被召回，立刻红。

**2（Minor）`test_all_keeps_strict_before_similar` 没测排序**

原夹具两条都严格命中，`similar` 恒为空，`codes()[0] == "E01"` 只证明
`match_evidence` 保留了证据顺序。把 `CandidateSet.all` 改成只返回 `self.strict`，测试照样绿。

新夹具改成一条严格 + 一条仅召回：

```python
req = _req(signals=["Docker"])
a = _ev(code="E01", quote="使用 Docker 与 Java 部署服务")   # 严格命中（Docker）
b = _ev(code="E02", quote="使用 Java 开发订单系统")          # 信号对不上，靠原文词项召回
cands = build_candidates(req, [a, b])
assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
assert [m.evidence.ev_code for m in cands.similar] == ["E02"]
assert cands.codes() == ["E01", "E02"]
```

**3（Minor）`build_candidates` 的 docstring 还带着已被证伪的前提**

原文说信号是复合短语（「Java开发」）所以严格匹配一个都命中不了 ——
这是假的（`signal_matches` 第三条路径是词项级的，词项 `java` 落在信号 `java开发` 里，
严格匹配**能**捞到）。测试文件的类 docstring 早已改过说法，生产代码这边没跟上，
两处打架。已按评审给定的文字替换「**为什么要有相似召回**」那段，
「候选集不是放宽标准」那部分原样保留。

### Mutation check 证据

**变异 1 —— 移除 `strict_codes` 排除**

编辑（`backend/app/services/judging.py`，`build_candidates` 内）：

```python
        # MUTATION-CHECK: strict_codes 排除被临时移除
        # if ev.ev_code in strict_codes:
        #     continue
```

命令：

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py::TestCandidateSet -q
```

结果 —— 目标用例红了：

```
>       assert cands.similar == []
E       AssertionError: assert [MatchedEvide..._stale=False)] == []
tests\test_judging.py:473: AssertionError
FAILED tests/test_judging.py::TestCandidateSet::test_similar_recall_does_not_duplicate_strict
3 failed, 3 passed
```

（另外两条 —— `test_strict_hit_goes_to_strict`、`test_all_keeps_strict_before_similar` ——
也因为移除排除而红，属预期。）

**变异 2 —— `CandidateSet.all` 只返回 strict**

编辑：

```python
    @property
    def all(self) -> List[MatchedEvidence]:
        # MUTATION-CHECK: all 被临时改为只返回 strict
        return self.strict
        # return self.strict + self.similar
```

命令同上。结果 —— 目标用例红了：

```
>       assert cands.codes() == ["E01", "E02"]
E       AssertionError: assert ['E01'] == ['E01', 'E02']
tests\test_judging.py:498: AssertionError
FAILED tests/test_judging.py::TestCandidateSet::test_all_keeps_strict_before_similar
1 failed, 5 passed
```

两次变异都在恢复后复跑全绿（见下）。

### 覆盖测试与全量

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py -q
49 passed, 1 warning in 1.96s

$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
309 passed, 1 warning in 5.44s
```

（309 与修复前同数 —— 本轮只改夹具与 docstring，无行为变化。
唯一的 warning 是 pydantic V2 的 `class Config` 弃用告警，全量套件原本就有。）
