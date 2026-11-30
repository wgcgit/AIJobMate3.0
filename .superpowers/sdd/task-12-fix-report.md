# Task 12 修复轮报告 —— 3 Important + 4 Minor

> 派单：`.superpowers/sdd/task-12-fix-brief.md`
> 评审：`.superpowers/sdd/task-12-review-report.md`（Needs fixes：3 Important + 4 Minor）
> 被评审的实现：`668846e`
> 本轮改动：8 个文件（后端 3 个实现 + 3 个测试，前端 1 个组件 + 1 个测试）
> 基线快照：`D:/tmp/aijm11a/snap.json`（md5 `4e10235f83695f49d819da2ab6063893`，**全程未回写**）

---

## 0. 结论速览

| 编号 | 问题 | 状态 | 落在哪 |
|---|---|---|---|
| **I1** | 既是细项又是同义词的信号被数两次 | ✅ 修完 | `anchors.py::count_hit_signals` |
| **I2** | 「counts 全 false 却判满足」抛异常 | ✅ 修完 | `model_judging.py::check_verdict_consistency` |
| **I3** | 信号映射按位置取，不按身份取；「两条路径同口径」的宣称 | ✅ 修完（代码 + 措辞） | `model_judging.py::_candidates_of_group` / `anchors.py` 模块 docstring |
| **M1** | `rejected_count` 数字与措辞自相矛盾 | ✅ 修完 | `judging.py::_rejected_note` + `model_judging.py` 传参 |
| **M2** | `n <= 1` 把 0 项与 1 项混在一起 | ✅ 修完 | `anchors.py::apply_anchor_table` |
| **M3** | `hits_basis` 前端不渲染 | ✅ 修完 | `frontend/src/views/analysis/Report.vue` |
| **M4** | 门槛正向信号不算细项 ⇒ 门槛型要求几乎拿不到 2 分 | ⏸️ **按派单要求不改语义**，只给量级 + 三选一建议（见 §5） | 本报告 §5 |
| **§3.1** | 命中 0 项 → s=1（不是 s=2） | ✅ 落进代码 | `anchors.py::apply_anchor_table` |
| **§3.2** | 不自洽不抛 | ✅ 同 I2 | 同 I2 |

**全量测试**：后端 `596 passed`；前端 `43 passed`（6 个测试文件）。
**没解决/留到下一轮的**：见 §7（3 条，其中 1 条是 M4 的决定、2 条是对齐质量问题）。

---

## 1. 每处改动：改了什么 / 为什么 / 评审意见怎么落的

### 1.1 I1 —— 双重计数（`backend/app/services/anchors.py`）

**改了什么**

计数规则从

```
命中数 = |命中 ∩ 细项| + (1 if 命中 ∩ 身份写法 else 0)
```

改成

```
命中数 = |命中 ∩ 细项| + (1 if (命中 ∩ 身份写法) 且 命中集里没有「既是细项又是身份写法」的信号 else 0)
```

实现（`count_hit_signals`）：

```python
    aspects = set(groups.get("aspects") or [])
    identity = set(groups.get("identity") or [])
    hits = set(hit_signals)

    # 细项：各自算一项，同一个细项只算一次。
    n = len(hits & aspects)

    hit_identity = hits & identity
    hit_overlap = hits & aspects & identity
    if hit_identity and not hit_overlap:
        n += 1
    return n
```

**为什么这么改**

- 派单给的字面修法是「身份组 = (标签名 + 同义词) − 细项」。
  **照抄它并不能修好评审给的那个例子。** 原因在生产形状：
  tag 35「消息队列开发」的细项里有「消息队列」，同义词里也有「消息队列」；
  简历写「负责消息队列的搭建与运维」时，**词面同时命中了「消息队列」（细项）
  与「消息队列开发」（标签名，身份写法）**。
  把「消息队列」从身份组里扣掉之后，身份组仍剩下「消息队列开发」，
  而它命中了 ⇒ 仍然 +1 ⇒ 命中数仍是 2 ⇒ 仍判「满足/4」。
  这条路走不通，**必须按「同一个信号是不是同时占了两个位置」来判**。
- 所以落成两条**集合成员**判定（不是名字去重、不是长度去重）：
  1. 身份组先扣掉与细项重叠的部分（身份组 = 身份写法 − 细项）；
  2. **命中集里只要出现「既是细项又是身份写法」的信号，身份项就不给** ——
     那一份证据已经同时充当了细项与能力，再单独计一项能力就是数两遍。
- 顺带把「同一个细项被报两遍」也钉成 1 项（模型路径上模型可能把同一个细项报两次）。

**评审意见怎么落的**：评审的结论是「这 328 条每一条在命中那个重叠信号时都会把命中数从 1 虚高到 2」。
控制器已独立量出 328 / 1346，本轮**没有再翻词表重查**；修法按评审点名的
「按集合成员判、不许用名字/长度去重糊弄」落地。

**新增用例**：`backend/tests/test_anchors.py`

- `TestOverlapSignalIsCountedOnce`（4 条）：重叠信号单独命中 → 1 项；
  重叠信号 + 另一个身份写法 → 仍然 1 项；两个**不同**细项 → 仍是 2 项
  （**不许把口径修成「一律不给身份项」**）；同一个细项报两遍 → 1 项。
- `TestTag35Example`（2 条）：**评审给的例子原样跑生产路径** ——
  真 tag 35 条目 + `align_requirements` + `judge_requirement`，
  断言 `hit_signal_count == 1` 且 `state == "部分满足"`（不再是「满足/4」）。
- `TestVocabularyLevelOverlapNeverCrossesTheLine`（1 条）：**全量词表级**断言 ——
  离线解析 `backend/seed/seed_vocabulary.sql`（1346 条）与
  `backend/seed/seed_synonyms_v31.sql`（3566 条同义词），
  对**所有**「细项 ∩ 同义词 ≠ ∅」的条目逐个断言：命中那一个信号 ⇒
  命中数 < 2（**不许跨过「≥2 判满足」那条线**）。
  这条用例断言 `checked >= 300`，防止解析失败时静默通过。

### 1.2 I2 / §3.2 —— 不自洽不抛（`backend/app/services/model_judging.py`）

**改了什么**

`check_verdict_consistency` 的返回类型从 `None` 改成 `Optional[str]`：
不再抛 `ValueError`，而是**产出一条差异说明**（没有差异返回 `None`）：

```python
    if model.verdict != "满足":
        return None
    if not model.evidence:
        return None
    if any(item.counts for item in model.evidence):
        return None
    return (
        "模型判「满足」，但它自己给的证据 counts 全是 false —— "
        "一条都没算数，命中信号数为 0，按锚定表落档"
    )
```

`reconcile()` 多接一个 `discrepancy: str = ""` 参数：把它追加进 `note`，
并作为返回值里的额外键 `"discrepancy"` 交出去；
`judge_requirement_with_model` 把它写进 `search_trace["verdict_discrepancy"]`。

**为什么这么改**（评审给的两条理由，采纳）

1. 本模块**自己写下的约定**就是「分数不合理不抛，留到对账记差异」。
   对「部分满足却给 3 分」刻意不抛、对「counts 全 false 却判满足」却抛，
   是自相矛盾。
2. 抛异常把「模型的判断与锚定表不一致」变成了「模型调用失败」——
   PRD §失败处理里「模型判定失败」会触发降级标记与顶部告警。
   为了一个语义不一致惊动用户，代价太大；而且抛出去会把模型写的
   **推理、证据、理由一起丢掉**。

**状态怎么定**：按锚定表算 —— 命中 0 项 ⇒ **部分满足 / 1 分**（§3.1），
模型写的推理照样进报告（「模型推理：…」），对账里查得到那条差异。

**⚠️ 解析层的既有约定一个字没动**：`parse_judge_response` 的既有用例
（分数越界、状态与分数不匹配）仍建立在「不抛」上，本轮没碰。

**改动既有断言**（派单 §4 要求说明为什么）：`TestVerdictConsistencyIsChecked`
里原来有两条断言是 `pytest.raises(ValueError)`，本轮**必须改**——
因为派单 §3.2 明写「不自洽 → **不抛**」。改法不是放宽断言，
而是把断言方向整个翻过来（不抛 + 状态按锚定表 + 差异进 trace + 推理不丢），
并在类 docstring 里写明「⚠️ 原来这里是抛异常的」。
其余既有断言**一条没松**。

**新增用例**：`backend/tests/test_model_judging.py::TestVerdictConsistencyIsChecked`（重写，5 条）

1. `test_all_false_with_satisfied_is_not_blocked` —— 不抛异常，照常出结果。
2. `test_the_state_comes_from_the_anchor_table` —— 状态/分数按锚定表（部分满足/1）。
3. `test_the_discrepancy_is_kept_in_the_trace` —— `search_trace["verdict_discrepancy"]`
   里能查到这条差异（含 "counts" 字样）。
4. `test_the_model_reasoning_is_not_thrown_away` —— 模型的推理仍在报告里。
5. `test_check_function_is_public` —— 校验层还在，作用从「抛」改成「产出一条差异记录」。

### 1.3 I3 —— 映射按身份取，不按位置取（`backend/app/services/model_judging.py`）

**改了什么**

新增 `_candidates_of_group(reported_raw, normalized_reported, requirement_signals, groups)`：

- 先按**原始字符串**判组：命中集里有这个原样字符串且它在细项组 ⇒ 组 = 细项；
  在身份组 ⇒ 组 = 身份；
- 再按**归一化字符串**判组（大小写/空格归一后）；
- 两边都认不出 ⇒ 退回「全集」（组 = "all"），**不丢信号**。

`_exact_canonical` 与 `_map_and_verify` 的「相关匹配兜底」都改成**只在组内找**。
`map_signals` 的公开签名保持两个返回值的二元组不变，只加了第 4 个**可选**参数
`groups=None`（不传就是旧行为，老调用方不受影响）。
`validate_citations` 现在自己 `extract_counting_groups(requirement)` 并把分组传进去。

**为什么这么改**：原来「精确写法优先」取的是**全集顺序里第一个**逐字相同的信号 ——
顺序不该决定语义。模型报「redis」（同义词）时，映射结果应当落在**身份组**；
模型报「Redis」（细项）时，映射结果应当落在**细项组**。
这样「模型报一个身份写法」与「模型报一个细项」在计数时是同一套口径（I1 的另一面）。

**「两条路径同口径」这句话已经降级成实话**（`anchors.py` 模块 docstring）：

> ⚠️ **「同一份」说的是计数规则，不是命中集合。**
> 两条路径的**命中集合来源不同**：纯计算路径数的是匹配器找到的信号，
> 模型路径数的是模型报上来、并且在原文里验证通过的信号。
> 模型少报一项，那条就掉一档 —— 这是事实，不是口径漂移。
> 别再写成「两条路径同口径」：**口径只有一份，命中集合各有来源。**

**⚠️ 这条没有写进 PRD**（PRD 没承诺两条路径命中集合相同，本轮也不许改 PRD 原文）。

**新增用例**：`backend/tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup`（4 条）

1. `test_identity_spelling_maps_into_the_identity_group` —— 报「redis」→ 落在身份组。
2. `test_aspect_maps_into_the_aspect_group` —— 报「Redis」→ 落在细项组。
3. `test_a_legal_synonym_is_not_dropped` —— **合法同义词不许被误丢**（评审已验过方向对，用例钉住）。
4. `test_the_production_path_maps_by_group` —— 生产路径（`validate_citations`）也按组取。

### 1.4 M1 —— 数字与措辞不许自相矛盾（`backend/app/services/judging.py`）

**改了什么**：走派单给的 **(b) 方案**：数字仍按候选集总数算，
但**有被采纳的证据时不出现「都不足以证明」**。
`_rejected_note(rejected_count, accepted_count)` 现在有两支：

```python
    if accepted_count:
        return (
            f"检索范围内找到 {rejected_count + accepted_count} 条相关经历，"
            f"其中被采纳的 {accepted_count} 条未产生命中项，"
            f"其余 {rejected_count} 条不足以证明本条要求"
        )
    return f"检索范围内找到 {rejected_count} 条相关经历，但都不足以证明本条要求"
```

调用侧：`model_judging.py` 现在传
`rejected_count=max(len(candidates.all)-len(accepted),0)`、`accepted_count=len(accepted)`。
`compose_reason` 与 `build_missing` 都多接这两个参数。

**为什么选 (b) 而不是 (a)**：(a) 要改「找到 N 条」这个数字的**含义**（从候选集总数
变成被否数），读者会以为检索只找到被否的那些；(b) 数字仍是「检索范围内找到几条」，
只把后半句改准 —— 数字与措辞对得上，且**同一句仍然只有一份**
（`_rejected_note` 是共用的，抄两份就会漂）。

**新增用例**

- `backend/tests/test_model_judging.py::TestRejectedNoteMatchesTheNumbers`（2 条）：
  采纳 1 条 / 否 2 条 ⇒ 文案里**不出现**「都不足以证明」；
  全否 ⇒ 仍是原来那一句。
- `backend/tests/test_judging.py::TestZeroHitsButRetrievedEvidence`（+2 条）：
  `test_accepted_and_rejected_are_not_mixed_up`、`test_the_two_paths_still_share_one_sentence`。

### 1.5 M2 / §3.1 —— 0 项与 1 项分开（`backend/app/services/anchors.py`）

**改了什么**：`apply_anchor_table` 里 `n <= 1` 那一支拆开：

```python
        if facts.is_stale:
            score = 1
        elif n == 0:
            score = 1          # 命中 0 项 → s=1（§3.1）
        elif facts.any_3_to_5:
            score = 2
        elif facts.role == "旁观":
            score = 2 if recent_ok else 1
        elif n == 1:
            score = 2 if recent_ok else 1
        else:
            score = 1
```

**为什么**：12-A 之后会出现「命中 0 项」的新情形（候选集非空、模型一条都没采纳）。
旧代码把它和「命中 1 项」混在同一支，靠「没有时间信息就不按不近期扣分」那条兜底
**碰巧**给了 2 分 —— 那是碰巧，不是口径。0 项的语义是「证据存在但基本不构成
当前能力证明」，正是 s=1（贡献 0、计入 J 分母 ✓ 与全局约束 #8 一致）。

**新增用例**：`backend/tests/test_anchors.py::TestApplyAnchorTable`（+3 条）

- `test_s1_zero_hits` —— 命中 0 项 → （部分满足, 1）。
- `test_zero_and_one_hits_are_not_the_same_band` —— 0 项与 1 项**必须**分开。
- `test_zero_hits_is_never_satisfied` —— 0 项永远不是「满足」。

### 1.6 M3 —— `hits_basis` 前端渲染（`frontend/src/views/analysis/Report.vue`）

**改了什么**：在**已有的**判定理由区（`missing` 之后、降级标记之前）加了一行：

```html
          <p v-if="hitsBasisText(j)" class="judge-basis">
            命中口径：{{ hitsBasisText(j) }}
          </p>
```

配套 `hitsBasisText(j)` 助手**只读 `search_trace.hits_basis` 这一个键**。

**为什么只读一个键**：`search_trace` 里还有模型原文（`model_reasoning_raw`），
整个渲染出来等于把模型的自由文本搬进报告 —— 既越权（禁词守卫管不到它），
又破坏 §失败处理的降级语义。

**`judge_path` 为什么没有单独渲染**：`judge_path` 只有两个取值
（`model` / `pure_fallback`），而 `pure_fallback` **只在主判定失败时与
`fallback_error` 一起写入**（`analysis.py` 一次写入两个键），
所以「判定路径」这个信息**已经被既有的降级行覆盖**
（「模型判定失败，本条按规则匹配得出」）。单独再渲染一行 `judge_path`
只会重复同一件事。

**新增用例**：`frontend/tests/views/analysis/Report.spec.ts` → `describe('报告页命中口径')`（3 条）

1. `应把命中数是怎么来的说清楚` —— 渲染出「命中口径：…」。
2. 没有 trace 时不渲染这行。
3. `不许把整个 search_trace 渲染出来` —— 断言模型原文**不出现**在报告里。

---

## 2. 每条新用例「在缺陷还在的代码上」怎么红的

做法：先把实现改回缺陷状态（保留新用例），跑一遍全量，**把原始输出存盘**，
再把实现改回来。原始输出全文见
`D:/tmp/aijm11a/red_backend.txt`（21 failed / 249 passed）与
`D:/tmp/aijm11a/red_frontend.txt`（2 failed / 17 passed）。

后端原始输出（节选，逐字）：

```
.............FFFF.FFF.....FFF........................................... [ 26%]
........................................................................ [ 53%]
........................................FFFF..F....FFFF.F............... [ 80%]
.................................F....................                   [100%]
================================== FAILURES ===================================
_ TestOverlapSignalIsCountedOnce.test_the_overlapping_signal_alone_counts_one _

    def test_the_overlapping_signal_alone_counts_one(self):
        """只命中那个重叠信号 → 1 项，不是 2 项。"""
>       assert count_hit_signals(["消息队列"], self.GROUPS) == 1
E       AssertionError: assert 2 == 1
E        +  where 2 = count_hit_signals(['消息队列'], {'aspects': ['消息队列', '异步解耦', '削峰填谷', '消息可靠投递'], 'identity': ['消息队列开发', '消息队列']})

tests\test_anchors.py:256: AssertionError
```

```
_ TestTag35Example.test_the_state_is_partial_not_satisfied _

    def test_the_state_is_partial_not_satisfied(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = self._requirement()
        align_requirements([req], self._index())
        out = judge_requirement(req, [self._evidence()])
>       assert out.state == "部分满足"
E       AssertionError: assert '满足' == '部分满足'
E
E         - 部分满足
E         + 满足

tests\test_anchors.py:337: AssertionError
```

```
_ TestVocabularyLevelOverlapNeverCrossesTheLine.test_no_overlapping_entry_reaches_two_from_one_signal _

>               n = count_hit_signals([sig], groups)
>               assert n < 2, (tid, t["name"], sig, n)
E               AssertionError: (489, '特征工程', '特征构造', 2)
E               assert 2 < 2

tests\test_anchors.py:402: AssertionError
```

```
___________________ TestApplyAnchorTable.test_s1_zero_hits ____________________

>       assert apply_anchor_table(facts) == ("部分满足", 1)
E       AssertionError: assert ('部分满足', 2) == ('部分满足', 1)
E
E         At index 1 diff: 2 != 1
E         Use -v to get diff

tests\test_anchors.py:454: AssertionError
```

```
_ TestVerdictConsistencyIsChecked.test_all_false_with_satisfied_is_not_blocked _

>       out = self._run(dict(self.PAYLOAD))
tests\test_model_judging.py:2326:
...
app\services\model_judging.py:442: ValueError
E       ValueError: 模型给出的状态与它自己的证据矛盾：counts 全为 false 却判「满足」
```

（注意这一条红得**很干净**：抛异常点正是旧的 `check_verdict_consistency`，
说明新用例红在**正确的位置**，不是红在别处。）

```
_ TestMappingFollowsTheIdentityGroup.test_identity_spelling_maps_into_the_identity_group _

>       kept, dropped = map_signals(
            ["redis"], self.UNIVERSE, "使用 redis 做缓存", self.GROUPS)
E       TypeError: map_signals() takes 3 positional arguments but 4 were given

tests\test_model_judging.py:2500: TypeError
```

```
_ TestMappingFollowsTheIdentityGroup.test_the_production_path_maps_by_group _

>       assert accepted[0].hit_signals == ["redis"]
E       AssertionError: assert ['Redis'] == ['redis']
E
E         At index 0 diff: 'Redis' != 'redis'
```

```
_ TestRejectedNoteMatchesTheNumbers.test_one_accepted_two_rejected_does_not_say_all_are_insufficient _

>       assert "都不足以证明" not in out.reason
E       AssertionError: assert '都不足以证明' not in '模型推理：只有一条沾边...，但都不足以证明本条要求'
E
E         '都不足以证明' is contained here:
E           模型推理：只有一条沾边
E           检索范围内找到 3 条相关经历，但都不足以证明本条要求
```

```
_ TestAcceptedAndRejectedAreNotMixedUp（tests/test_judging.py）_

>       out = compose_reason("部分满足", 1, "", 0,
                             rejected_count=2, accepted_count=1)
E       TypeError: compose_reason() got an unexpected keyword argument 'accepted_count'

tests\test_judging.py:497: TypeError
```

后端汇总行（原始输出末尾）：

```
=========================== short test summary info ===========================
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_overlapping_signal_alone_counts_one
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_overlapping_signal_does_not_add_the_identity_item
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_two_real_fine_items_still_count_two
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_same_fine_item_reported_twice_counts_one
FAILED tests/test_anchors.py::TestTag35Example::test_the_resume_proves_one_fine_item
FAILED tests/test_anchors.py::TestTag35Example::test_the_state_is_partial_not_satisfied
FAILED tests/test_anchors.py::TestVocabularyLevelOverlapNeverCrossesTheLine::test_no_overlapping_entry_reaches_two_from_one_signal
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_s1_zero_hits - Asser...
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_zero_and_one_hits_are_not_the_same_band
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_zero_hits_is_never_satisfied
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_all_false_with_satisfied_is_not_blocked
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_state_comes_from_the_anchor_table
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_discrepancy_is_kept_in_the_trace
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_model_reasoning_is_not_thrown_away
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_check_function_is_public
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_identity_spelling_maps_into_the_identity_group
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_aspect_maps_into_the_aspect_group
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_a_legal_synonym_is_not_dropped
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_the_production_path_maps_by_group
FAILED tests/test_model_judging.py::TestRejectedNoteMatchesTheNumbers::test_one_accepted_two_rejected_does_not_say_all_are_insufficient
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_accepted_and_rejected_are_not_mixed_up
21 failed, 249 passed, 1 warning in 4.57s
```

前端原始输出（全文，`D:/tmp/aijm11a/red_frontend.txt`）：

```
 RUN  v4.1.12 D:/Software/ClaudeCodeProject/AIJobMate3.0/frontend

 ❯ tests/views/analysis/Report.spec.ts (19 tests | 2 failed) 307ms
     × 应把命中数是怎么来的说清楚 16ms
     × 不许把整个 search_trace 渲染出来 9ms

⎯⎯⎯⎯⎯⎯ Failed Tests 2 ⎯⎯⎯⎯⎯⎯

 FAIL  tests/views/analysis/Report.spec.ts > 报告页命中口径 > 应把命中数是怎么来的说清楚
AssertionError: expected '69.0 良好证据覆盖 86%...' to contain '命中口径：'

Expected: "命中口径："
Received: "69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0已满…"

 ❯ tests/views/analysis/Report.spec.ts:374:28
    374|     expect(wrapper.text()).toContain('命中口径：')
       |                            ^
    375|     expect(wrapper.text()).toContain('模型一条都没采纳')

 FAIL  tests/views/analysis/Report.spec.ts > 报告页命中口径 > 不许把整个 search_trace 渲染出来
AssertionError: expected '69.0 良好证据覆盖 86%...' to contain '模型采纳 1 条证据'

Expected: "模型采纳 1 条证据"
Received: "69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0已满足本科学历命中 1 项正向信号证据矩阵满足熟悉 Java 后端开发核心权重 30%4 分有明确证据支持未找到对应原文 有异议 亮点这几条是你简历里最有力的部分，改简历时别删。5 分熟悉 Java 后端开发「使用 Java 开发订单系统」取消提交"

 ❯ tests/views/analysis/Report.spec.ts:398:28
    398|     expect(wrapper.text()).toContain('模型采纳 1 条证据')
       |                             ^
    399|     expect(wrapper.text()).not.toContain('这段模型原文不许出现在报告里')

 Test Files  1 failed (1)
      Tests  2 failed | 17 passed (19)
```

**红得对不对的判据**：每条新用例都在**缺陷还在**的代码上红过，且红在**缺陷本身**
（不是红在别的）：I1 红在「2 == 1」（重复计数）、§3.1 红在「('部分满足', 2) == ('部分满足', 1)」
（0 项与 1 项没分开）、I2 红在 `model_judging.py:442` 的 `ValueError`（正是旧的抛异常点）、
I3 红在 `map_signals() takes 3 positional arguments` 与 `['Redis'] == ['redis']`（映射没按组）、
M1 红在文案里的「都不足以证明」、M3 红在报告里没有「命中口径：」。

---

## 3. 改既有断言的地方（派单 §4 要求说明）

只有一处，且是派单点名要求改的：

| 位置 | 原断言 | 现断言 | 为什么 |
|---|---|---|---|
| `backend/tests/test_model_judging.py::TestVerdictConsistencyIsChecked` | `pytest.raises(ValueError)`（2 处） | 不抛 + 状态按锚定表（部分满足/1）+ 差异进 trace + 推理不丢 + 校验层返回差异串 | 派单 §3.2 明写「不自洽 → **不抛**，按锚定表算 + 记对账差异」。**不是放宽断言**：断言从「抛异常」翻成「不抛且结果正确」，比原来更严。类 docstring 里已写明「⚠️ 原来这里是抛异常的」。 |

其余既有断言**一条没动、没松**（后端从 249+21=270 → 596 条里全是绿的）。

---

## 4. §5 实测数字

### 4.1 纯计算路径（零模型调用，确定性）

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --pure --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm11a/pure_t12fix.json
```

| 指标 | 修复前（`pure_t12.json`） | 修复后（`pure_t12fix.json`） |
|---|---|---|
| 分数 S | **57.871064467766125** | **57.871064467766125**（**没变**） |
| 覆盖度 C | 0.6400274160383824 | 0.6400274160383824（没变） |
| 档位 | 一般 | 一般（没变） |
| 模型调用 | 0 | 0 |
| 要求条数 / 要求集哈希 | 21 / `5f663a2d…19dbcce` | 21 / 同一哈希（同一份快照、同一份要求集） |

**⚠️ 诚实结论：纯计算路径的分数、覆盖度、档位、21 条逐条状态 —— 一个数字都没动。**

派单 §5 预期「纯计算路径的分数会再变（I1 去掉了虚高的命中 → 部分要求会从『满足』掉到『部分满足』）」。
**这个预期没有兑现。** 原因（可复现）：

- 评审/控制器量出的 328 条重叠条目是**全量词表**的量级；
- 本次快照的 21 条要求里，**没有一条的命中集里出现「既是细项又是身份写法」的信号**；
  21 条里 aspects∩identity ≠ ∅ 的只有个别几条，但它们的命中集也不落在交集上。
  （例：R11「熟悉 MySQL 性能优化」→ 细项组
  `['MySQL建表','索引优化','SQL编写','事务调优','执行计划分析']`、
  身份组 `['MySQL数据库开发','mysql','sql','mysql数据库']`，
  两组**交集为空** ⇒ 命中数新旧口径**都是 3**。）
- 所以 I1 在这份快照上是**沉默修复**（把一个「随时会踩」的缺陷修掉了，
  但这份快照没踩到），而不是「分数变了」。

逐条对照（21 条，状态/分数/命中数）：

| 要求 | 修复前 | 修复后 | 差异 |
|---|---|---|---|
| R01 | 满足/4（命中 2） | 满足/4（命中 2） | — |
| R02 | 部分满足/2（命中 1） | 部分满足/2（命中 1） | — |
| R03 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R04 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R05 | 满足/3（命中 2） | 满足/3（命中 2） | — |
| R06 | 满足/3（命中 2） | 满足/3（命中 2） | — |
| R07 | 满足/4（命中 2） | 满足/4（命中 2） | — |
| R08 | 部分满足/2（命中 1） | 部分满足/2（命中 1） | — |
| R09 | 部分满足/2（命中 1） | 部分满足/2（命中 1） | — |
| R10 | 满足/5（命中 3） | 满足/5（命中 3） | — |
| R11 | 满足/5（命中 3） | 满足/5（命中 3） | — |
| R12 | 满足/5（命中 2） | 满足/5（命中 2） | — |
| R13 | 满足/4（命中 3） | 满足/4（命中 3） | — |
| R14 | 满足/4（命中 3） | 满足/4（命中 3） | — |
| R15 | 部分满足/2（命中 1） | 部分满足/2（命中 1） | — |
| R16 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R17 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R18 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R19 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R20 | 简历未证明/None（0） | 简历未证明/None（0） | — |
| R21 | 简历未证明/None（0） | 简历未证明/None（0） | — |

### 4.2 模型路径（**跑了 1 次**，29 次模型调用，无配额报错）

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm11a/model_t12fix.json
```

| 指标 | 修复前（`model_t12.json`） | 修复后（`model_t12fix.json`） |
|---|---|---|
| 分数 S | 33.86699507389163 | **25.963803812379524** |
| 覆盖度 C | 0.6400274160383824 | 0.6400274160383824（没变） |
| 档位 | 一般 | 一般（没变） |
| 模型调用 | 29 | 29（`over_budget=False`、`refused=False`、无配额报错） |

**逐条差异（模型路径）**：

| 要求 | 修复前 | 修复后 | 差异归因 |
|---|---|---|---|
| R02 | 部分满足/2（命中 0） | **部分满足/1（命中 0）** | ✅ **确定性**：§3.1（命中 0 → s=1）。命中数新旧都是 0，分数从 2 掉到 1 |
| R09 | 部分满足/2（命中 1） | **部分满足/1（命中 0）** | 混合：§3.1 落在 1 分 ✔；命中数 1→0 是**模型这次没采纳任何证据**（旧跑采纳 E02，新跑 0 条采纳 / 1 条否决） |
| R11 | 满足/5（命中 3） | **部分满足/2（命中 1）** | **模型输出波动**（见下） |
| R06 | 部分满足/2（命中 0） | 部分满足/2（命中 1） | **模型输出波动**（旧跑 0 采纳 / 1 否；新跑采纳 E12，丢了信号「数据库」，理由「信号在全集里，但这条证据对不上」） |
| 其余 17 条 | — | — | 状态/分数全同 |

**R11 那一格必须说清楚（这是全篇最容易被人误读的一格）**：

- 两次运行**采纳的证据完全相同**（E05、E06、E11、E12）、**掉的信号都是 0 条**；
  但**模型自己给的结论不同**：旧跑模型说「满足/5 分」，新跑模型说「部分满足/4 分」。
- 纯计算路径对 R11 的命中数：**旧口径 3 / 新口径 3（两组交集为空 ⇒ 计数规则动不了它）**。
- 映射规则（I3）对 R11：细项组与身份组**交集为空**、两组的规范写法互不同名
  （`MySQL建表` vs `mysql`），旧代码「全集里第一个逐字相同」与新代码「组内第一个逐字相同」
  在 R11 的信号全集上**结果完全一致**。
- ⇒ 结论：**R11 的 3→1 来自模型这一轮报上来的 `hit_signals` 与上一轮不同**，
  **不是** I1/I3 引入的回归。同理 R06/R09 也是模型这轮的选择变了。
- 因此：**模型路径的总分差（-7.90）不能整段记到本次修复头上**。
  能确定归因给本次修复的只有 R02 那一格（-1 分，来自 §3.1）。
  这也是为什么 §4.1 的纯计算路径（确定性、零模型调用）那一列才是本轮的可信度量。

**（诚实说明）** 模型路径**只跑了 1 次**（派单规定最多一次），无法做多次采样来把
「模型波动」与「实现变化」彻底分开。上面 R11 的归因是**基于确定性分析的推断**
（计数规则与映射规则在该条上的输出已离线核对），不是又一次跑出来的结论。

---

## 5. M4 的三个回答

### 5.1 量级（只读量测，零模型调用）

快照里 **3 条门槛型要求**：R15、R16、R17。逐条看门槛正向信号在不在细项组里：

| 要求 | 门槛正向信号 | 门槛信号在细项组里？ | 命中信号 | 现口径命中数 | 若门槛正向信号单独计一项 |
|---|---|---|---|---|---|
| **R15** 具备三年以上互联网后端开发经验 | `3年以上互联网后端开发经验` | **否** | `['3年以上互联网后端开发经验', '后端']` | **1** → 部分满足/2 | **2** → 满足 |
| R16 本科及以上学历 | `本科及以上学历` | **是**（未挂靠标签时的兜底路径） | `[]` | 0 | 0 |
| R17 计算机相关专业背景 | `计算机相关专业教育背景` | 否 | `[]` | 0 | 0 |

**量级结论：21 条要求里 3 条是门槛型（14.3%），其中真正被 M4 卡住的只有 R15 一条
（21 条的 4.8%）。** R16 因为没挂靠到标准标签（兜底路径）其门槛信号本来就落在细项组里，
R17 简历里根本没有对应证据（命中 0，简历未证明）—— 两者都与 M4 无关。

**R15 的杠杆很大**：它是 `must` 级、权重 0.1。按聚合公式
`S = 100 × Σ_{i∈J} w_i·(s_i−1)/4 / Σ_{i∈J} w_i` 算：

- 现口径（R15 = 部分满足/2）：**S = 57.8711**
- 若门槛正向信号算一项 ⇒ R15 命中 2 ⇒ 满足（分数 3/4/5，取决于角色与量化）：
  - 满足/3 ⇒ S = **61.7771**（+3.91）
  - 满足/4 ⇒ S = **65.6832**（+7.81）
  - 满足/5 ⇒ S = **69.5893**（+11.72）
- 档位阈值 `{"优秀": 80, "良好": 60, "一般": 40}` ⇒ **只要 R15 变成「满足」，
  整份报告的档位就从「一般」翻到「良好」**。

⇒ **一条 must 级门槛要求就能决定整份报告的档位** —— 这就是 M4 的真实杠杆。

### 5.2 三个选项的建议：**选 (a) 维持现状**

**(a) 维持现状（门槛型要求一律偏严，靠门槛三态与措辞兜住）—— ✅ 建议采纳**

理由：

1. **不重复计分**。门槛的正向信号判的是「这条硬性条件成不成立」，
   PRD 为它单列了**门槛三态**（通过/不通过/未提及）；
   若再把它算成一项能力命中，同一件事被数两遍（一次门槛通过、一次能力命中）。
2. **收益小、杠杆大**。收益面是 1/21 条（4.8%），杠杆却是「一格档位」。
   为一条要求改计数规则，**风险远大于收益**。
3. **R15 只数到 1 项的根因不是计数规则，是对齐挂靠错了**。
   R15「具备三年以上互联网后端开发经验」被挂到了**软技能标签 235「跨团队协作沟通」**，
   细项组成了 `['后端','测试','高效协作','推动项目落地']` —— 挂错标签了。
   选 (c) 相当于拿门槛信号去给一个挂错的标签打补丁：**治症状不治根**。
   治根是修对齐（让「三年以上后端经验」挂到后端开发类标签），
   那是**对齐质量**问题，不在本轮修复范围内（记为遗留项，见 §7）。
4. **不与门槛三态打架**。现状下 R15 的门槛三态是「通过」，
   报告上「门槛全部通过」与「这条只有 2 分」并存，
   **这确实是个语义别扭**（见 5.3），但改 (c) 只会把别扭从「一条」变成「全部门槛型要求」。

**(b) 门槛型要求不参与证据命中的计数（另走一套）—— ❌ 不建议**

- 会让门槛要求在**能力维度**上直接消失：简历里明明写了三年经验，
  报告却显示「简历未证明」——与门槛三态「通过」**直接打架**，比现状更糟。
- 覆盖度也会跟着变（门槛项不进 J ⇒ 分母变、覆盖度变），牵动 PRD §聚合与护栏。

**(c) 门槛的正向信号单独计一项 —— ❌ 本轮不建议**

- 重复计分（同 (a) 的理由 1）；
- 一条规则改动就能把整份报告的档位从「一般」顶到「良好」，**杠杆与收益不成比例**；
- 真正的病根在对齐（R15 挂到了软技能标签），改了 (c) 只是掩盖。

**如果将来一定要动，正确的顺序是：先修对齐（R15 挂到后端开发类标签），
修完之后再看 R15 的命中数够不够 2 项；那时门槛信号仍不必计入 —— 那正是 (a)。**

### 5.3 不改的后果（派单点名要写清）

**现状**：R15「具备三年以上互联网后端开发经验」永远是「部分满足/2」，
用户会一直看到「3 年以上经验」被判成证据不足；
同时它的门槛三态是「通过」，报告上「门槛全通过」与「这条只有 2 分」并存 ——
**这个语义矛盾是真的存在的**，不粉饰。

**不改的代价**（量化）：R15 单条少 2~3 档 ⇒ 总分 **少 3.91 ~ 11.72 分**
（57.87 → 61.78~69.59），**档位停在「一般」而不是「良好」**。
换个角度说：**整份报告的档位被一条挂错标签的门槛要求压着。**

**但改的代价**：见 5.2 —— 重复计分 + 杠杆不成比例 + 治不了根。

**所以本轮的决定是「不改语义」，并把两件事分开记账**：
① M4 本身（计数口径）→ 维持现状，理由如上；
② R15 的**对齐挂靠错误**（门槛型要求挂到了软技能标签）→ **另立一条遗留项**，
   那才是真正该修的东西（本轮不碰，因为改对齐会动到 20/21 条的挂靠结果，
   属于另一轮的工作量，且需要重新做对齐质量的评测）。

---

## 6. 拟补的 PRD 措辞（**PRD 原文一个字没改**）

供控制器在最终审查时统一处理。§3.1 要补的是**两处一行**：

**（1）§三态判定的状态表**（在「部分满足」那一格里补一条判定条件）：

> 部分满足：命中 required_signals ≥1 条但 <2 条；**或命中 0 条但等价检索范围内存在候选证据
> （检索找到了经历，但一条都没算数）**。

**（2）§五档锚定表的 s=1 行**（现有措辞里「命中=0」已被混在别的条件里，补成独立一档）：

> | 1 | **命中=0（检索范围内存在候选证据，但一条都没算数）**；或命中=1 且无近期接触；
> 或全部证据来自 5 年前；或命中≥2 但无近期接触 |

**（3）§三态判定末段**（说明 0 项落在哪一档、算不算覆盖度）：

> 命中 0 条但检索范围内有候选证据 → 判「部分满足」，落 s=1：
> 贡献 0 分、计入已判定项集合 J 的分母（与「简历未证明」不同 ——
> 后者完全不进 J）。

**（4）可选**：§失败处理里若提到「模型判定失败」，建议补一句 ——
「模型输出与锚定表不一致（自相矛盾、分数越界等）**不算判定失败**，
按锚定表落档并记入对账差异」。（这是 I2 的口径，PRD 原文没写过。）

---

## 7. 没解决的 / 留到下一轮的（不粉饰）

1. **M4 未改语义**（按派单要求）—— 量级、三选项建议、后果都在 §5；
   决定是「维持现状 (a)」。
2. **R15 的对齐挂靠错误**：「具备三年以上互联网后端开发经验」挂到了软技能标签
   235「跨团队协作沟通」，细项组因此是 `['后端','测试','高效协作','推动项目落地']`。
   这是本轮 M4 现象的**根因**，但修它会动到对齐结果、需要重新评测对齐质量，
   本轮不做 —— **另立一轮**。
3. **模型路径的分数无法归因到「实现变化」**：模型路径只允许跑 1 次，
   R11/R09/R06 三格的差异经离线核对属**模型输出波动**
   （R11 的计数规则与映射规则在该条上新旧输出完全一致），但**没有多次采样来证实**。
   要把这件事坐实，需要在**同一份代码**上再跑若干次模型路径做离散度测量 ——
   超出本轮「最多跑一次」的配额限制。
4. **纯计算路径的分数没动**（§4.1）：I1 在这份快照上是沉默修复。
   要证明 I1 在**真实数据**上的收益，得换一个命中集里确实含「既是细项又是身份写法」
   信号的快照再量一次 —— 本轮没有这样的快照。
5. **词表级重叠的量级**（**归属与口径已按第二轮 §9.3 更正** ——
   原文把两个不同来源的数并排、都写成「控制器给的」，那是错的）：
   - **328 / 1346** —— **控制器独立复核**的数（只读 DB），
     口径 =「细项 ∩ (标签名 + 同义词) ≠ ∅」（**精确字符串**）；
   - **223 条** —— **上一轮评审**的数，口径**更窄**：
     「**全部** `required_signals` 都在身份组里」；
   - **286 条** —— **第二轮复审**新发现的数，口径 =
     「精确不重叠、但**归一化后**才重叠」；
   - 合计 **614 / 1346（45.6%）**。

   本轮（第一轮）**没有重新翻库统计**（控制器已明确不再重复查），
   全量词表级用例（`TestVocabularyLevelOverlapNeverCrossesTheLine`）
   断言的是**逐条「命中一次 < 2」这个性质**，不是那个统计口径。
6. **`judge_path` 没有单独渲染**（M3）：它的信息已被既有的降级行
   （`fallback_error`）覆盖，理由见 §1.6；没有另开区域。
7. **本轮没有触碰**：`parse_judge_response` 的解析层约定、
   聚合公式、覆盖度地板、档位阈值、PRD 原文。

---

## 8. 交付与提交

- 代码：`backend/app/services/{anchors,judging,model_judging}.py`、
  `frontend/src/views/analysis/Report.vue`
- 测试：`backend/tests/test_{anchors,judging,model_judging}.py`、
  `frontend/tests/views/analysis/Report.spec.ts`
- 全量：**后端 596 passed**（`.venv/Scripts/python.exe -m pytest -q`）、
  **前端 43 passed**（`npx vitest run`，6 个测试文件）
- 提交：只 `git add <具体路径>`；`.superpowers/sdd/task-12-fix-report.md`
  因 `.superpowers/sdd/.gitignore` 忽略 `*`，用 `git add -f`；
  提交前已跑 `git diff --cached --name-only` 与
  `git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"`（**无输出**）。
- 快照 `D:/tmp/aijm11a/snap.json` 全程 `--no-snapshot-write`，
  md5 收尾复核仍为 `4e10235f83695f49d819da2ab6063893`（**未回写**）。
- 临时脚本全在 `D:/tmp/aijm11a/`，**仓库里没有留任何临时文件**。

---

## 9. 第二轮修复（1 Important + 2 Minor）—— 2026-12-01

> 被审对象：`816aac9`（第一轮修复）+ `de417d3`（复审报告）
> 派单：`.superpowers/sdd/task-12-fix2-brief.md`
> （派单把这一节称作「§7」；**本报告的 §7 已被第一轮的「没解决的」占用** ——
> 为了不出现两个 §7，本节编号取 **§9**。）
> 全量：**后端 610 passed**（`pytest -q`）/ **前端 43 passed**（`npx vitest run`）

### 9.0 一句话

第一轮把「精确字面重叠」修掉了，但**判重叠用的是精确字符串，
而匹配层是归一化后比对的** —— 同一份证据同时命中 `Python`（细项）
与 `python`（同义词），两个不同字符串、归一化后同一个词，
被算成**两项独立命中**。
这轮把重叠判定改成**归一化感知**，并把「模型报了个认不出来的词」的兜底路径
改成**与顺序无关**。

### 9.1 I-A（Important）—— 重叠判定必须归一化感知

**位置**：`backend/app/services/anchors.py::count_hit_signals`

**根因**（两层等价关系不一致）：

| 层 | 比的是什么 |
|---|---|
| 匹配层（`vocabulary.signal_matches`） | `normalize_for_match` 之后的**归一化串** |
| 计数层（第一轮的 `count_hit_signals`） | **原字符串**（`hits & aspects & identity`） |

`Python` 与 `python` 在匹配层是**同一个词**，在计数层是**两个信号**。

**改法**（判据**只有一条**：归一化后相等）：

```python
    aspect_norm = {normalize_for_match(a) for a in aspects}
    identity_norm = {normalize_for_match(i) for i in identity}

    hit_aspect_norm = {nh for nh in (normalize_for_match(h) for h in hits)
                       if nh in aspect_norm}
    n = len(hit_aspect_norm)

    hit_identity_norm = {nh for nh in (normalize_for_match(h) for h in hits)
                         if nh in identity_norm}
    if hit_identity_norm and not (hit_aspect_norm & hit_identity_norm):
        n += 1
```

- 归一化**只用** `vocabulary.normalize_for_match` —— 与匹配层同一个函数，
  **没有另写一份**（同一件事只许一份实现，抄两份就会漂）。
- **没有改** `app/services/vocabulary.py`（只读）、`app/models/`、`scoring.py`、
  `judge_gate`、`alignment.py` 的对齐逻辑。
- 计数**仍然只有一份实现**（`count_hit_signals`），纯计算路径与模型路径都调它。

**⚠ 有意不采用的方案：子串判据。**
控制器已量过：按子串判会涉及 **756 条**，而且混着
「细项是身份写法的更具体版本」—— 例如 `mysql建表` ⊂ `mysql`：
**MySQL 建表是另一个更具体的能力**，
按子串抑制会把「简历写了 MySQL 建表 + 熟悉 MySQL」压成 1 项，
反而破坏身份加成本来的意思。
⇒ 判据只取「归一化后**相等**」，并用
`TestSubstringIsNotTheSameWord` 三条用例把这个决定**钉住**。

**生产路径实测**（真实词表、真实匹配器、`align_requirements` + `judge_requirement`）：

| 标签 | 证据 | 修复前 | 修复后 |
|---|---|---|---|
| [13] Python后端开发 | 负责 Python 的搭建与运维 | 命中 2 → **满足/4** | 命中 **1** → **部分满足/2** ✓ |
| [5] MyBatis持久层开发 | 使用 MyBatis 搭建持久层 | 命中 2 → **满足/4** | 命中 **1** → **部分满足/2** ✓ |
| [9] MongoDB开发 | 基于 MongoDB 存储用户数据 | 命中 2 → **满足/4** | 命中 **1** → **部分满足/2** ✓ |
| [13] Python后端开发 | 熟练使用 Python 开发高并发后端服务 | 命中 **3** → 满足/4 | 命中 **2** → 满足/4 |

**最后一行与派单的预期有出入，如实说明**：
派单写「[13] 那条应 1~2（部分满足）」。修好后是 **2**，
状态仍是「满足」—— 因为这份证据命中的是**两条不同的 `required_signals`**
（`Python` 与 `后端服务`），按 PRD §三态判定
「满足 = 命中 `required_signals` ≥ 2 条」就是「满足」。
**身份项被压掉的是那多出来的第 3 项**（`python` 与 `Python` 是同一个词），
这正是本次修复要修的东西。
若把「后端服务」也压掉，就得用子串/语义判据 —— 那是**有意不采用**的方案（见上）。
与派单预期一致的「部分满足/2」由**只含一个词的证据**
（「负责 Python 的搭建与运维」）那条给出 —— 它已在
`TestNormalizedOverlapInProductionPath::test_tag13_one_word_evidence_is_partial` 里钉住。

### 9.2 2.1（Minor）—— 兜底路径不许按位置取

**位置**：`backend/app/services/model_judging.py`
（`_map_and_verify` 的兜底分支 + `_exact_canonical` + 新增 `_pick_canonical`）

**问题**：模型报了一个**认不出来**的词（如报 "Java" 而全集里是 "Java开发"）时，
映射退回整份信号全集，**按全集顺序取第一个相关写法** ——
**信号列表的顺序决定语义**。复审实测：同一份模型输出，
信号全集正序 ⇒ 命中数 1；倒序 ⇒ 命中数 2（状态从「部分满足/2」翻成「满足/4」）。

**改法**（顺序无关 + 确定性）：

1. **兜底**：把**所有**「相关且原文命中」的候选收齐，
   再按 `_pick_canonical` 挑 —— 判据是
   ① 归一化后**长度差最小**（与模型原话最贴近）
   ② 并列按**归一化字符串字典序**
   ③ 再并列按**原字符串字典序**。
2. **组内精确匹配**（`_exact_canonical`）：从「取第一个逐字相同的」
   改成「按 `(归一化串, 原串)` 字典序取第一个」——
   否则没有分组时（老数据退回全集）倒序会让 `Redis` 与 `redis` 换位。

满足两条硬要求：① 同一个输入永远映射到同一个规范信号；
② 换乱信号列表顺序，结果不变。

**⚠ 没有把「认不出来」变成「直接丢弃」** —— 信号不丢，
「认不出来的词也落到一个规范写法上」由用例钉住。

### 9.3 三个数字的归属与口径（第一轮报告把两个数并列、都写成「控制器给的」—— 那是错的）

| 数 | 口径 | 归属 |
|---|---|---|
| 词表总数 **1346** | — | 控制器独立复核（只读 DB） |
| **328** | 「细项 ∩ (标签名 + 同义词) ≠ ∅」（**精确字符串**）的条目数 | **控制器**独立复核的数 |
| **223** | 「**全部** `required_signals` 都在身份组里」的条目数（**更窄**） | **上一轮评审**的数，**不是**控制器的 |
| **286** | 精确不重叠、但**归一化后**才重叠的条目数 | **第二轮复审**新发现的数 |
| **614 / 1346（45.6%）** | 328 + 286 | 合计（不是任何一个单独来源的口径） |

第一轮报告 §7 第 5 条那句已**就地更正**（见 §7 第 5 条现在的写法）。

**词表级事实**（本轮用仓库里的词表种子离线复核，与控制器给的一致）：

```
tags: 1346
exact overlap entries: 328
normalized overlap entries: 614
normalized-only: 286
aspects internal normalized dup entries: 0
```

（**细项组内部归一化重复 0 条** ⇒ 归一化计数不会误伤「两个不同的细项」。）

### 9.4 实测：纯计算路径（零模型调用，确定性）

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --pure --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --out D:/tmp/aijm11a/pure_t12fix2.json
```

| 指标 | 第一轮修复后 | 本轮修复后 |
|---|---|---|
| 分数 | 57.871064467766125 | **57.871064467766125**（逐位相同） |
| 覆盖度 | 0.6400274160383824 | **0.6400274160383824** |
| 档位 | 一般 | **一般** |
| 命中信号合计 | 26 | **25**（R14 少 1） |

**逐条状态对照表**：

| 要求 | 修复前（状态/分数/命中数） | 修复后（状态/分数/命中数） | 变化 |
|---|---|---|---|
| R01 | 满足 / 4 / 2 | 满足 / 4 / 2 | 无变化 |
| R02 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 无变化 |
| R03 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R04 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R05 | 满足 / 3 / 2 | 满足 / 3 / 2 | 无变化 |
| R06 | 满足 / 3 / 2 | 满足 / 3 / 2 | 无变化 |
| R07 | 满足 / 4 / 2 | 满足 / 4 / 2 | 无变化 |
| R08 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 无变化 |
| R09 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 无变化 |
| R10 | 满足 / 5 / 3 | 满足 / 5 / 3 | 无变化 |
| R11 | 满足 / 5 / 3 | 满足 / 5 / 3 | 无变化 |
| R12 | 满足 / 5 / 2 | 满足 / 5 / 2 | 无变化 |
| R13 | 满足 / 4 / 3 | 满足 / 4 / 3 | 无变化 |
| R14 | 满足 / 4 / 3 | 满足 / 4 / 2 | **命中数 3→2**（状态与分数不变） |
| R15 | 部分满足 / 2 / 1 | 部分满足 / 2 / 1 | 无变化 |
| R16 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R17 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R18 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R19 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R20 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |
| R21 | 简历未证明 / None / 0 | 简历未证明 / None / 0 | 无变化 |

**分数没动 ≠ 修复没生效** —— 这份快照**踩不到**哪几类（实测，不是推断）：

我把 `anchors.count_hit_signals` 包了一层探针跑完整条纯计算路径，
记录每一次调用的命中集与分组（共 **156 次**调用）：

| 类别 | 条目数 | 这份快照踩到几条 |
|---|---|---|
| 精确字面重叠（`hits ∩ aspects ∩ identity`） | 328 | **0 次** |
| 仅归一化后重叠 | 286 | **12 次调用，全部指向同一条要求 R14**（tag 41「分布式锁实现」的 `Redis` 细项 ↔ `redis` 同义词） |
| 归一化后**不同词**但互为子串（`mysql建表` ⊂ `mysql`） | — | **有意不压**（见 §9.1） |
| 模型路径的命中集（模型报上来的信号，不是匹配器找到的信号） | — | 纯计算路径的快照**不覆盖**（模型路径见 §9.5） |

12 次调用里有 **1 条要求**的状态变了（R14：命中 3 → 2），
状态与分数不变 ⇒ 分数、覆盖度、档位**一个数字都没动**。

### 9.5 模型路径（**跑了 1 次**，29 次模型调用，**无配额报错**）

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py \
  --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write --no-model-detail --out D:/tmp/aijm11a/model_t12fix2.json
```

| 指标 | 第一轮修复后 | 本轮修复后 |
|---|---|---|
| 分数 | 25.963803812379524 | **31.618119511672738** |
| 覆盖度 | 0.6400274160383824 | 0.6400274160383824 |
| 档位 | 一般 | 一般 |
| 调用次数 | 29 | 29（无配额报错） |

**这个差值不能归因到本次修复**：模型路径**只允许跑 1 次**，
逐条差异（R06 / R10 / R11 / R14 四格）里**模型输出波动是主因**
（例如 R10/R11 的模型推理原文与第一轮跑出来的不一样）。
**没有多次采样坐实** —— 与第一轮同一处境，如实记。
唯一与本次修复**方向一致**的一格是 R14：模型路径命中数 2 → 1。

### 9.6 每条新用例「在缺陷还在的代码上」怎么红的（原始输出）

四组变异，每组都是「改 → 跑 → **立刻恢复**」。

**（a）`count_hit_signals` 退回精确字符串口径**
（`n = len(hits & aspects)` + `hit_overlap = hits & aspects & identity`）：

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_anchors.py
...
E               AssertionError: (484, '深度学习算法', 'CNN', 'cnn', 2)
E               assert 2 < 2
tests\test_anchors.py:457: AssertionError
...
E       AssertionError: assert 2 == 1
E        +  where 2 = JudgementOutcome(req_code='R01', state='满足', score=4, ... 'counting_groups': {'aspects': ['MyBatis', '数据库ORM映射', 'SQL编写', '分页', '缓存配置'], 'identity': ['MyBatis持久层开发', 'mybatis', 'sql', 'mybatis持久层']}}, conflict=False).hit_signal_count
tests\test_anchors.py:529: AssertionError
...
=========================== short test summary info ===========================
FAILED tests/test_anchors.py::TestVocabularyLevelOverlapNeverCrossesTheLine::test_no_normalized_overlapping_entry_reaches_two_from_one_signal
FAILED tests/test_anchors.py::TestNormalizedOverlapInProductionPath::test_tag13_one_word_evidence_is_partial
FAILED tests/test_anchors.py::TestNormalizedOverlapInProductionPath::test_tag5_one_word_evidence_is_partial
FAILED tests/test_anchors.py::TestNormalizedOverlapInProductionPath::test_tag9_one_word_evidence_is_partial
FAILED tests/test_anchors.py::TestNormalizedOverlapInProductionPath::test_tag13_the_identity_item_is_no_longer_double_counted
5 failed, 42 passed, 1 warning in 2.95s
```

⇒ **红 ✓**（5 条：词表级那条 + 四条生产路径）。

**（b）兜底路径退回「按全集顺序取第一个相关写法」**：

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_model_judging.py
...
E       AssertionError: assert 1 == 2
E        +  where 1 = <function count_hit_signals ...>(['MySQL建表'], {'aspects': ['MySQL建表', '索引优化'], 'identity': ['MySQL数据库开发', 'mysql']})
E        +  and   2 = <function count_hit_signals ...>(['MySQL建表', 'mysql'], {...})
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_shuffling_the_universe_does_not_change_the_result
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_the_same_reported_word_always_maps_to_the_same_canonical
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_the_canonical_is_the_closest_spelling
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_a_shuffled_universe_keeps_the_same_hit_count
4 failed, 165 passed, 1 warning in 3.80s
```

⇒ **红 ✓**（4 条）。

**（c）`_exact_canonical` 退回「取第一个逐字相同的」**：

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_model_judging.py
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_without_groups_the_result_is_also_order_independent
1 failed, 169 passed, 1 warning in 3.89s
```

⇒ **红 ✓**（1 条）。

**（d）反向护栏：把「认不出来的词」直接丢弃**（证明那条用例有牙）：

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_model_judging.py
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestMapSignals::test_own_wording_maps_to_canonical
FAILED tests/test_model_judging.py::TestMapSignals::test_one_reported_signal_maps_to_one_canonical
FAILED tests/test_model_judging.py::TestKeptIsDeduplicated::test_two_words_mapping_to_one_canonical_signal
FAILED tests/test_model_judging.py::TestFallbackMappingIsOrderIndependent::test_the_unrecognised_word_is_not_dropped
4 failed, 165 passed, 1 warning in 3.82s
```

⇒ **红 ✓**（4 条，含本轮新加的那条反向护栏 + 三条既有用例）。

**收尾自证**：四组变异全部「改 → 跑 → 立刻恢复」，
两个文件收尾的 md5 与变异前逐一比对一致
（`anchors.py` `4023c5f63ab1a25b7bd2b3fcce137ea0`、
`model_judging.py` `3e7a1455e481f7b80feb653699145e99`）。

### 9.7 拟补的 PRD 措辞（**PRD 原文一个字没改**）

第一轮已拟三条（§6）。本轮补**一条**（§6 的 (1)(2)(3) 不变）：

**（5）§三态判定的「命中计数」那段**（现在 PRD 只写「命中 `required_signals` ≥ 2 条」，
没写「同一个能力的多种写法只算一项」—— 而它正是 **614/1346 条**条目受影响的依据）：

> **同一个能力的多种写法只算一项。** 信号全集里混着细项（`required_signals`）
> 与身份写法（标签名 + 同义词）；命中数按下面的口径数：
>
>     命中数 = |命中 ∩ 细项| + (1 if 命中身份写法 else 0)
>
> - **身份写法合成一项** —— 它们是同一个能力（等价检索路径），不是一个能力命中了几次；
> - 「既是细项又是身份写法」的信号命中时，**身份项不再另计** ——
>   同一份证据已经同时充当了细项与能力；
> - **「是不是同一个词」按归一化后相等判**（与信号匹配同一口径）：
>   `Python` 与 `python` 是同一个词，只算一项；
> - 身份写法命中时，**不按子串关系压制细项** ——
>   `MySQL建表` 是比 `MySQL` 更具体的一个能力，两者命中算两项。

### 9.8 没解决的 / 留到下一轮的（不粉饰）

1. **复审 I-B（措辞降级没清干净）**：`model_judging.py`、
   `judging.py`、`docs/V3.1-交付状态.md` 里仍有几处「两条路径同口径」的旧宣称。
   本轮**只**降级了 `docs/V3.1-测试用例.md` 的 **T12-C3** 一处
   （它就在本轮的更新范围内）；**代码注释里的两处没动** ——
   派单没要求，且属判定层措辞，**保守起见留给下一轮**
   （判据：本轮不碰判定层的无关措辞，避免把无关改动混进这个提交）。
2. **复审 I-E 的用例扩面**：本轮**新增**了一条词表级用例覆盖归一化口径
   （`test_no_normalized_overlapping_entry_reaches_two_from_one_signal`，
   断言 `checked >= 600`），**没有改**第一轮那条（它仍只覆盖精确重叠的 328 条）——
   两条并存，覆盖面分别是 328 与 614。
3. **纯计算路径的分数仍然没动**（§9.4）：这份快照踩不到 614 条里的 613 条。
   要证明收益，得换一个命中集里确实含归一化重叠信号的快照。
4. **模型路径的分数变化无法归因**（§9.5）：只跑 1 次，波动与修复混在一起。
5. **词表内容问题**（泛用词点亮多个细项、`covered_ratio` 方向反了、
   R15 挂靠到软技能标签）—— 词表/检索那一波，本轮没碰。
6. **`223` 这个数本轮没重算** —— 它是上一轮评审的窄口径，
   本轮按「上一轮评审的数」原样引用并注明归属。

### 9.9 交付与提交

- 代码：`backend/app/services/anchors.py`（`count_hit_signals` + 文档字符串）、
  `backend/app/services/model_judging.py`（`_map_and_verify` 兜底 +
  `_exact_canonical` + 新增 `_pick_canonical`）
- 测试：`backend/tests/test_anchors.py`（+8）、`backend/tests/test_model_judging.py`（+6）
- 文档：`docs/V3.1-交付状态.md`、`docs/V3.1-测试用例.md`（§九）、
  `.superpowers/sdd/task-12-fix-report.md`（本节）、`.superpowers/sdd/progress.md`
- 全量：**后端 610 passed**（`pytest -q`）/ **前端 43 passed**（`npx vitest run`）
- **没有动**：`app/models/`、`app/services/vocabulary.py`（只读
  `normalize_for_match`）、`app/services/scoring.py`、`judge_gate`、
  `alignment.py` 的对齐逻辑、PRD 原文、`exp/`
- **没有新增模型调用**、**没有合并逐项判定调用**；
  模型路径只跑了 1 次（29 次调用，无配额报错，未重试）
- 快照 `D:/tmp/aijm11a/snap.json` 全程 `--no-snapshot-write`，
  md5 收尾复核仍为 `4e10235f83695f49d819da2ab6063893`（**未回写**）
- 临时脚本全在 `D:/tmp/aijm11a/`，**仓库里没有留任何临时文件**
