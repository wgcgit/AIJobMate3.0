# Task 12 修复轮 —— 复审报告

> 被审对象：提交 `816aac9`（12 个文件）
> 复审派单：`.superpowers/sdd/task-12-fix-review-brief.md`
> 修复轮报告：`.superpowers/sdd/task-12-fix-report.md`
> 原评审报告：`.superpowers/sdd/task-12-review-report.md`（3 Important / 4 Minor）
>
> **复审姿态**：不相信报告里的任何结论 —— 自己跑、自己看代码、自己造用例。
> 本报告的每一个数字都是本轮实测出来的，原始输出附在 §5 与各条发现里。

---

## 0. 结论

**需要再修 —— 1 Important / 4 Minor。**

三处 Important（I1/I2/I3）与四处 Minor（M1/M2/M3/M4）**主体都修好了**，实测证据见 §3。
但 I1 的修法**只堵住了一半**：它用**精确字符串**判「既是细项又是身份写法」，
而匹配层是**归一化后**比对的 —— 词表里另有 **286 条**条目，
它们的细项与身份写法**归一化后同名但字面不同**（`Python` vs `python`），
这些条目在生产路径上**仍然被数成两项命中**，仍被判「满足/4」，
而按 PRD §三态判定（命中 `required_signals` ≥ 2 条）应是「部分满足/2」。
**这正是 I1 要修的那个失败模式，只是漏掉了大小写/空格不同的那一类。**

| 严重度 | # | 一句话 |
|---|---|---|
| **Important** | **I-A** | `count_hit_signals` 的重叠判定用精确字符串 ⇒ **286/1346 条**词表条目仍被虚高计数（生产路径实测 286/286 判「满足/4」） |
| Minor | I-B | 「两条路径同口径」只降级了 `anchors.py` 一处，`model_judging.py:822`、`judging.py:160`、`docs/` 两处仍在宣称旧口径 |
| Minor | I-C | 修复轮报告把 **328 与 223 两个数并列却都写成「控制器给的」** —— 328 是控制器复核的，223 是上一轮评审的（口径不同） |
| Minor | I-D | I3 的「认不出的词退回全集」那条兜底路径**仍按位置取** ⇒ 同一份模型输出，信号全集顺序不同 ⇒ 命中数 1 或 2 |
| Minor | I-E | 词表级用例只覆盖**精确**重叠（`aspects & identity`），结构上看不见归一化后同名的 286 条 ⇒ 缺陷没有用例守着 |

---

## 1. 发现清单（按严重度排序）

### 【Important】I-A —— `count_hit_signals` 的重叠判定用精确字符串，漏掉「归一化后同名」的 286 条

**位置**：`backend/app/services/anchors.py:183-201`（`count_hit_signals`）

```python
    aspects = set(groups.get("aspects") or [])
    identity = set(groups.get("identity") or [])
    hits = set(hit_signals)
    n = len(hits & aspects)
    hit_identity = hits & identity
    hit_overlap = hits & aspects & identity      # ← 精确字符串交集
    if hit_identity and not hit_overlap:
        n += 1
```

**失败场景（生产路径实测，可复现）**：

词表条目 **tag 13「Python后端开发」**：
- 细项组 `aspects = ['Python', '后端服务', '脚本编写', 'API']`
- 身份组 `identity = ['Python后端开发', 'python', 'python后端']`

简历只写**一个词**：

```
证据原文：负责 Python 的搭建与运维
```

走**完整生产路径**（`align_requirements` + `judge_requirement`，真实词表、真实 DB）：

```
  hit_signal_count = 2
  state = 满足
  score = 4
  reason = 有明确证据支持：主导，命中 2 项信号
```

**按 PRD §三态判定应为「部分满足/2」**：
「满足 = 命中 `required_signals` ≥ 2 条」——
这份证据只命中了 `required_signals` 里的 **1 条**（`Python`）。
`python` 是**同义词**（身份写法），`python后端` 也是同义词 ——
**它们不是两条独立的细项**。而 `identity` 项额外加的那 1 分，
正是被 `hits & identity` 命中的 `python` 给的 ——
**同一个词的两种大小写写法，被数成了两项独立命中。**

**影响面（只读 DB 实测，零模型调用）**：

| 口径 | 条数 |
|---|---|
| 词表总数 | 1346 |
| `required_signals ∩ (标签名 + 同义词) ≠ ∅`（**精确**字符串） | **328** ← 上一轮与控制器说的那个数，**已修** |
| 精确不重叠、但**归一化后**才重叠 | **286** ← **没人看见的那一类** |
| 合计受影响 | **614 / 1346（45.6%）** |

生产路径实测：**这 286 条，每一条**都出现「一条只含一个词的证据 ⇒ 命中 2 项 ⇒ 判「满足/4」」：

```
生产路径下「一条只含一个词的证据却命中 >=2 项」的条目数: 286 / 286
    (4,  'Spring MVC开发',  'Spring MVC', 2, '满足', 4)
    (5,  'MyBatis持久层开发','MyBatis',    2, '满足', 4)
    (9,  'MongoDB开发',     'MongoDB',    2, '满足', 4)
    (13, 'Python后端开发',  'Python',     2, '满足', 4)
    (37, 'Kafka消息队列',    'Kafka',      2, '满足', 4)
    ...
```

**隔离实验（排除「泛用词点亮多个细项」的干扰）** ——
那个词表内容问题（`sql` 点亮多个 MySQL 细项）留给词表那一波；
本条不是它。证明：把身份组**缩到只剩那个归一化同名的写法**（只留 `python`，
去掉 `Python后端开发`、`python后端`），「一个词」**仍然**被数成 2 项：

```
仅归一化重叠的条目数: 286
身份组缩到只剩归一化同名的写法后，「一个词」仍被数成 >=2 项的条目数: 286
    (4,  'Spring MVC开发',  'Spring MVC', 'spring mvc', 2)
    (13, 'Python后端开发',  'Python',     'python',     2)
```

⇒ 虚高**不是**因为「一个泛用词点亮了多个细项」，
**就是**「同一个词被当成了细项 + 身份写法两项」——
与 I1 要修的失败模式**完全一样**。

**为什么没被发现**：I1 的修复与它的词表级用例**都只用精确字符串**。
匹配层（`vocabulary.normalize_for_match`，`backend/app/services/vocabulary.py:42`）
做的是**小写 + 空白折叠**：
`'Redis' → 'redis'`、`'Spring MVC' → 'spring mvc'`。
**判定层按归一化后的词匹配，计数层按原始字符串比集合** ——
两层的等价关系不一致，中间那一层就漏了。

**建议改法**（`anchors.py`，只动计数函数本体）：

```python
    aspects = set(groups.get("aspects") or [])
    identity = set(groups.get("identity") or [])
    hits = set(hit_signals)
    n = len(hits & aspects)
    hit_identity = hits & identity
    # 重叠判定必须与匹配层同口径：**归一化后同名**也算同一个词
    identity_norm = {normalize_for_match(i) for i in identity}
    hit_overlap = any(normalize_for_match(h) in identity_norm
                      for h in (hits & aspects))
    if hit_identity and not hit_overlap:
        n += 1
```

**这一处改动在当前快照上是沉默的**（分数一个数字都不动，
原因见 §3.1 的说明），但它修好的是**线上真实 JD 会踩到的那一类**。

**回归风险已量**：同一份快照上换用这个版本重跑纯计算路径 ——
分数 **57.871064467766125**（与当前逐位相同）、覆盖度 **0.6400274160383824**、
21 条里只有 **R14** 的命中数从 3 变 2（状态仍是「满足」，分数不变）。
归一化感知版在 286 条上**全部**判 `< 2`（286/286 修好，0 条漏网）；
且**同一条目内不存在「归一化后同名的两个不同细项」**（实测 0 条）⇒ 不会误伤。

---

### 【Minor】I-B —— 「两条路径同口径」的降级只做了 `anchors.py` 一处

**位置**：
- `backend/app/services/model_judging.py:821-822`
- `backend/app/services/judging.py:157-160`
- `docs/V3.1-交付状态.md:425-426`
- `docs/V3.1-测试用例.md:306`（T12-C3）

派单 §1 I3 明确要求：「**grep 整个 `backend/app/` 与 `frontend/src/`**，
看还有没有地方这么宣称（含注释、docstring、docs/）。只允许出现降级后的实话。」

实测 grep 结果（`backend/app/` 里 3 处，其中 1 处已改）：

```
backend/app/services/anchors.py:20:     别再写成「两条路径同口径」：口径只有一份，命中集合各有来源。   ← 已降级 ✓
backend/app/services/model_judging.py:822: 两条路径除了「证据算数不算数」之外，口径必须完全一致。       ← 仍是旧宣称 ✗
backend/app/services/judging.py:160:      于是纯计算路径比模型路径更松，两条路径的命中数不可比。         ← 仍是旧宣称 ✗
```

`docs/` 两处：

```
docs/V3.1-交付状态.md:425:  「证据里能匹配上的全部」信号 —— 两条路径**不同口径**，
docs/V3.1-交付状态.md:426:  这与本项目自己的不变量（「两条路径必须同口径，否则降级就是换了一套口径」）冲突。
docs/V3.1-测试用例.md:306:  | **T12-C3** | **模型路径与纯计算路径在同一份证据上的命中数一致**（同口径不变量） | ... | ✅ |
```

**具体后果**：`docs/V3.1-测试用例.md` 的 T12-C3 仍标 ✅ 并宣称「同口径不变量」，
但**这条不变量在 I-A 那一类条目上已经不成立** ——
实测（模型报同一组信号，两条路径计数规则相同）：

```
  tag 13 Python后端开发
    纯计算: hit=2 state=满足 score=4
    模型  : hit=2 state=满足 score=4
    ⇒ 一致 ✓
```

（这一类是**一致**的；不一致的是**模型只报一个细项**时 ——
那是「命中集合来源不同」，正是降级后实话允许的。
但 T12-C3 那句话把它写成**不变量**，与降级后的话术冲突。）

**建议改法**：把 `model_judging.py:822` 那句改成
「计数规则只有一份（同一个 `anchors.count_hit_signals`）；**命中集合来源不同**，
模型少报一项就少一项 —— 降级不是换口径，是换证据来源」；
`judging.py:160` 那句改成「**兜底用的另一套匹配规则会让纯计算路径命中全集之外的信号**，
那才是不可比」；`docs/` 两处同步改成降级后的话术，
T12-C3 的措辞改成「**计数规则**同源」而不是「命中数一致（同口径不变量）」。

---

### 【Minor】I-C —— 修复轮报告把 328 与 223 并列、却都写成「控制器给的」

**位置**：`.superpowers/sdd/task-12-fix-report.md:724-725`

原文：

> 5. **词表级重叠的量级沿用控制器给的数**（328 / 1346，223 条「只命中这一项就够判满足」）：
>    本轮**没有重新翻库统计**（控制器已明确不再重复查），

**事实（本轮只读 DB 独立复核）**：

| 数 | 口径 | 出处 |
|---|---|---|
| **328** | `required_signals ∩ (标签名 + 同义词) ≠ ∅`（精确字符串）的条目数 | **控制器**独立复核的数（只读 DB） |
| **223** | **全部** `required_signals` 都在身份组里的条目数（上一轮评审的口径，**更窄**） | **上一轮评审**的数 |

实测复核：

```
精确字符串重叠条目: 328
评审口径「全部 required_signals 都在身份组里」: 223
```

⇒ **两个数都是真的，但口径不同**；把它们并列、都归到「控制器」名下，
是把上一轮评审的数说成了控制器的数。修复轮报告说「本轮没有重新翻库统计」
这一点**是如实的、不是问题**；问题只在**归属写错**。

**该写哪个数**：**两个都写，但要分开注明归属与口径** ——
328 是控制器复核的重叠条目总量，223 是上一轮评审的「单条命中就够判满足」的窄口径子集；
另外本轮还应补上**归一化后重叠的 286 条**（见 I-A），
否则「328/1346」这个数会让读者以为重叠面就那么大。

---

### 【Minor】I-D —— I3 的「认不出的词退回全集」兜底路径仍按位置取

**位置**：`backend/app/services/model_judging.py:576-594`（`_candidates_of_group` 的
`return list(requirement_signals), "all"` 兜底）→ `531-543` 的 `for sig in candidates:` 顺序遍历

派单 §1 I3 问：「**位置依赖真的没了吗？** 造两个信号列表顺序不同的场景，
断言映射结果**相同**。」

实测（`groups` 里 aspects 与 identity 不相交，模型报一个细项 + 一个认不出的词）：

```
  universe 正序 -> kept=['MySQL建表']                命中数=1
  universe 倒序 -> kept=['MySQL建表', 'mysql数据库']   命中数=2
```

⇒ **同一份模型输出，信号全集顺序不同 ⇒ 命中数 1 或 2 ⇒ 状态「部分满足/2」或「满足/4」。**

组内取（I3 修好的那一半）确实顺序无关了：

```
  情形1：模型报身份写法「mysql」   正序 kept=['mysql'] / 倒序 kept=['mysql']     ✓
  情形3：模型报细项「索引优化」     正序 kept=['索引优化'] / 倒序 kept=['索引优化'] ✓
  情形2：模型报认不出的「MySQL 数据库」正序 kept=['MySQL建表'] / 倒序 kept=['mysql数据库'] ✗
```

**说明**：信号全集在生产里是**由对齐阶段按词表条目顺序写死的**（`alignment._signals_of`），
所以同一份要求**通常**是稳定的 —— 这不是「每次跑都变」的随机漂移。
但它仍然是**语义由位置决定**：换个词表条目顺序（换一条要求、换一次对齐），
同一个模型输出就会给出不同的命中数。

**建议改法**：兜底那条路径改成「**按归一化后的相似度排序**后取第一个」，
或至少「先扫 aspects、再扫 identity、组内按归一化字典序」，
并在 `map_signals` 的 docstring 里把「兜底也顺序无关」写成显式约束 + 加一条用例。

---

### 【Minor】I-E —— 词表级用例只覆盖精确重叠，看不见归一化后同名的 286 条

**位置**：`backend/tests/test_anchors.py:388-410`
（`TestVocabularyLevelOverlapNeverCrossesTheLine::test_no_overlapping_entry_reaches_two_from_one_signal`）

```python
            aspects = set(t["aspects"])
            identity = set([t["name"]] + t["synonyms"])
            overlap = aspects & identity          # ← 精确字符串
            if not overlap:
                continue
```

这条用例**结构上**只能看见 328 条精确重叠；
那 286 条归一化后同名的条目 `overlap` 是空集 ⇒ 直接 `continue` ⇒ **一条都不查**。
所以 **I-A 那个缺陷当前没有任何用例守着** ——
把 `count_hit_signals` 退回缺陷状态时，这条用例**照样绿**（§5 的变异组 (a) 里它确实红了，
但红的是那 328 条精确重叠，跟 I-A 无关）。

**建议改法**：把 overlap 的计算改成归一化键集合，
并把断言的下限从 `checked >= 300` 提到 `checked >= 600`（328 + 286 = 614），
这样「重叠面变小了」会立刻红。

---

## 2. 逐条结论（照派单 §1 编号）

### I1 —— 重复计数：**修得不对（部分修好）**

- **派单字面修法（「身份组 = 身份写法 − 细项」）不成立** ——
  这一点修复轮的判断**是对的**，我独立验证过：
  tag 35「消息队列开发」的细项里有「消息队列」、同义词里也有「消息队列」，
  扣掉前者后身份项仍然给 ⇒ 仍是 2 项 ⇒ 仍是「满足/4」。
  修复轮改成「命中集里出现「既是细项又是身份写法」的信号时，身份项不给」，
  **评审给的例子确实修好了**（§3 变异组 (a) 复现为红）。
- **但新规则不完整**：它用**精确字符串**判「既是细项又是身份写法」，
  而匹配层是**归一化后**比对的。**286 条**词表条目因此**仍然被虚高计数**
  （见 I-A，生产路径实测 286/286 判「满足/4」）。
- **「沉默性检查」我独立复核过，结论与控制器一致**：
  快照的 260 次 `count_hit_signals` 调用里，**命中集撞上精确重叠信号的 = 0 次**；
  **撞上归一化重叠信号的 = 20 次**。纯计算路径分数
  **57.871064467766125 / 覆盖度 0.6400274160383824 / 一般 —— 一个数字都没动**，
  我独立跑出来逐位相同。
  ⇒ **「修复没接上 = Critical」这个条件不成立**（I1 的精确那一半确实接上了），
  **但它也掩盖了 I-A**：同样换上归一化感知版，分数**依然**是 57.871064467766125
  （只有 R14 的命中数 3→2，状态与分数不变）——
  **沉默不等于没问题，只等于这份快照没踩到。**
- ⇒ **结论：修得不对 —— 精确那一半修好了，归一化那一半没修（I-A）。**

### I2 —— 不再抛异常：**已修 ✓**

四条子项逐条核：

| 派单要求 | 实测 |
|---|---|
| `check_verdict_consistency` **返回**差异说明（不抛） | ✅ 返回 `Optional[str]`；变异退回 `raise ValueError` 后 5 条用例红（§5 组 b） |
| 差异同时落到 `reconcile()` **和** `search_trace["verdict_discrepancy"]` | ✅ 两者都有（下方原始输出） |
| 落档按锚定表（命中 0 → 部分满足/1） | ✅ state=部分满足 score=1 |
| **解析层既有约定没被动** | ✅ 回归实测见下 |
| **编排层不再退回纯计算** | ✅ 走完整链路，`fallback_error=None`、`failures == []`、`judge_path="model"` |
| 用户可见面不出现「模型判定失败」/不触发降级标记与顶部告警 | ✅ 见下 |

端到端（假 LLM，零真实调用）原始输出：

```
state: 部分满足 score: 1 hit_signal_count: 0
reason:
 模型推理：简历里确实做过 Java 项目，但模型没给出可核验的信号
检索范围内找到 2 条相关经历，但都不足以证明本条要求
missing: 缺少能直接证明本条要求的相关描述
verdict_discrepancy: 模型判「满足」，但它自己给的证据 counts 全是 false —— 一条都没算数，命中信号数为 0，按锚定表落档
judge_path: model
fallback_error: None
sampling_fallback_error: None
model_verdict/model_score: 满足 5
canonical: 部分满足 1
agreed: False
judging_note: 模型判断「满足／5 分」与锚定表算出的「部分满足／1 分」不一致，已采信锚定表；模型判「满足」，但它自己给的证据 counts 全是 false —— 一条都没算数，命中信号数为 0，按锚定表落档
hits_basis: 检索范围内找到 2 条候选证据，模型一条都没采纳，命中数按 0 项计
model_reasoning: 简历里确实做过 Java 项目，但模型没给出可核验的信号

=== 编排层 ===
failures: []
状态: 部分满足 分数: 1
judge_path: model
fallback_error: None
```

**解析层约定回归**（派单点名不许动）：

```
  分数越界(9)                  → 不抛 ✓  verdict=满足 score=9
  状态与分数不匹配(部分满足/5)    → 不抛 ✓  verdict=部分满足 score=5
  非法 verdict                 → 抛了 ✗  模型给出的状态非法：'瞎写的'
  不是 JSON 对象               → 抛 ✓（结构性错误仍抛，符合约定）
  没有 evidence 数组            → 抛 ✓（结构性错误仍抛，符合约定）
```

（`git diff 668846e 816aac9 -- backend/app/services/model_judging.py` 里
**只有 1 处 `raise ValueError` 被删**，就是 `check_verdict_consistency` 那一处 ——
解析层确实一个字没动。`VALID_VERDICTS` 的校验本来就该抛，那是「读不出来」不是「不合理」。）

### I3 —— 映射按身份取：**主路径已修 ✓，兜底路径仍按位置取（I-D）**

- **位置依赖**：组内取**确实顺序无关了**（实测三个场景，两个 ✓）；
  但「认不出的词退回全集」那条兜底**仍按位置取**，能改命中数（I-D）。
- **合法同义词不被误映射**：用例钉住了
  （`test_a_legal_synonym_is_not_dropped`、`test_without_groups_the_old_behaviour_is_kept`），
  实测也通过。
- **「不实宣称」没清干净**（I-B）—— 派单 §1 明确要求 grep `backend/app/` 与 `frontend/src/`，
  实测 `model_judging.py:822` 与 `judging.py:160` 仍在说旧口径。
- ⇒ **结论：主路径修好了；兜底路径与措辞降级未完成。**

### M1 —— 数字与措辞一致：**已修 ✓**

- 走的是 (b) 方案 ✅（数字仍是「检索范围内找到 N 条」，
  有被采纳的证据时不出现「都不足以证明」）。
- 「这句话**只有一份**」✅ —— grep `app/` 全库：

```
app/services/judging.py:574:    """「检索范围内找到 N 条相关经历，但都不足以证明本条要求」。
app/services/judging.py:591:    return f"检索范围内找到 {rejected_count} 条相关经历，但都不足以证明本条要求"
```

**只有 `judging._rejected_note` 一份实现** ✅（「简历未证明」分支与「模型全否但检索有结果」
分支共用它，抄两份就会漂的性质保住了）。

- 采纳 1 条 / 否 2 条时的实际文案：

```
检索范围内找到 3 条相关经历，其中被采纳的 1 条未产生命中项，其余 2 条不足以证明本条要求
```

⇒ 数字与措辞对得上 ✅。

### M2 + §3.1 —— 命中 0 项落 s=1：**已修 ✓**

- 0 → s=1 ✅、1 → s=2 ✅，两条都钉死了
  （`test_s1_zero_hits`、`test_zero_and_one_hits_are_not_the_same_band`、
  `test_zero_hits_is_never_satisfied`；变异退回 `n <= 1` 后 5 条用例红，§5 组 d）。
- **状态↔分数一一对应仍成立** ✅ ——
  `test_scoring.py::TestStateScoreValidator::*`、
  `test_pipeline.py::TestJudgements::test_state_score_correspondence_valid`、
  `test_judging.py::TestFiveAnchorTable::test_state_score_correspondence_is_valid`、
  `test_anchors.py::TestApplyAnchorTable::test_state_score_one_to_one_mapping` 全部在。
- **s=1 仍计入 J 分母、贡献 0** ✅ ——
  `test_scoring.py::TestAggregate::test_score_one_contributes_zero_but_counts_in_denominator`
  与 `test_unmentioned_gate_counts_in_denominator_not_numerator` 都在；
  聚合公式 `S = 100 × Σ w_i·(s_i−1)/4 / Σ w_i` **一个字没改**
  （`git show --name-only 816aac9` 里没有 `app/services/scoring.py`）。

### M3 —— 前端渲染 `hits_basis`：**已修 ✓**

| 派单要求 | 实测 |
|---|---|
| 渲染在**已有**的理由区下面（没新开区域） | ✅ `Report.vue:133-135`，紧跟在 `judge-missing` 后面、`judge-fallback` 前面 |
| **只读 `hits_basis` 一个键** | ✅ `hitsBasisText(j)` 只读 `t.hits_basis`；`fallbackText(j)` 只读 `fallback_error` / `sampling_fallback_error` |
| **模型原文里的禁词不会被带到页面上** | ✅ 5 个禁词逐个实测：`reason` / `missing` / `hits_basis` **零泄漏**，原文只留在 `search_trace["model_reasoning_raw"]`（不进报告） |
| `hits_basis` 缺失时不渲染空的「命中口径：」 | ✅ `v-if="hitsBasisText(j)"` + 空串返回 `''`；用例 `没有轨迹的条目不该出现命中口径` 钉住 |
| 前端测试真的断言了它声称的东西 | ✅ 断言的是**整句内容**（`toContain('模型采纳 1 条证据')`）与**整句不存在**（`not.toContain('这段模型原文不许出现在报告里')`），不是只测了个 `toContain` |

禁词实测原始输出（零模型调用，假 LLM）：

```
你不具备     state=部分满足 score=1 | reason泄漏=False missing泄漏=False basis泄漏=False | raw已留存=True
缺失该能力    state=部分满足 score=1 | reason泄漏=False missing泄漏=False basis泄漏=False | raw已留存=True
能力不足     state=部分满足 score=1 | reason泄漏=False missing泄漏=False basis泄漏=False | raw已留存=True
未达到要求    state=部分满足 score=1 | reason泄漏=False missing泄漏=False basis泄漏=False | raw已留存=True
不可投      state=部分满足 score=1 | reason泄漏=False missing泄漏=False basis泄漏=False | raw已留存=True
```

### M4 —— 只给建议，不改语义：**已修 ✓（量级数字我独立复核，全部对得上）**

- **门槛语义确实没改** ✅ ——
  `git show --name-only 816aac9` 里没有 `judge_gate`、没有 `app/services/scoring.py`、
  没有 `app/models/`；`alignment.py` **也没被改**（M4 要求的「不改语义」严格成立）。
- **量级数字逐条复核**（我在快照上自己量了一遍）：

| 报告说的 | 我实测的 | 结论 |
|---|---|---|
| 21 条里 3 条门槛型 | 3 条（`gate_state` 非 None：R15/R16/R17） | ✅ |
| 真正被卡住的只有 R15 一条 | R15 hits=1（部分满足/2）；R16 hits=0、R17 hits=0（都「简历未证明」） | ✅ |
| R16 的门槛信号本来就在细项组里 | ✅ R16 兜底分组 `aspects = ['本科及以上学历', '学历条件']`，门槛信号 `本科及以上学历` ∈ aspects | ✅ |
| R17 简历里没证据 | ✅ R17 hits=0 | ✅ |
| R15 权重 0.1、must 级 | ✅ 快照里 R15 weight = 0.100000 | ✅ |

- **杠杆数字复核**（我按聚合公式自己算了一遍，与报告**逐位一致**）：

```
base raw = 57.871064467766125
R15 weight=0.100000 s=2
  R15 -> s=3 : raw=61.777147  delta=+3.9061
  R15 -> s=4 : raw=65.683230  delta=+7.8122
  R15 -> s=5 : raw=69.589312  delta=+11.7182
```

⇒ 报告的 **+3.91 / +7.81 / +11.72（57.87 → 61.78 / 65.68 / 69.59）** ✅ 全部对得上；
「档位从「一般」翻到「良好」」✅ 也对（阈值 60）。

- **报告有没有粉饰**：
  - 「R15 挂到了软技能标签 235『跨团队协作沟通』，族是『前端开发』」——
    ✅ 我查了真实词表：tag 235 `required_signals = ['后端','测试','高效协作','推动项目落地']`，
    `family_id = '前端开发'`；快照上 R15 的 `counting_groups` 正是这组。**一字不差。**
  - 「R15 永远『部分满足/2』，与它的门槛三态『通过』并存」——
    ✅ 快照实测 R15 `gate_state = 通过`、state = 部分满足/2。**确实并存。**
  - 报告**主动写出了对自己不利的部分**（「根因不是计数规则，是对齐挂靠错了」、
    「杠杆与收益不成比例」、「治症状不治根」）—— **不是粉饰。**
- **它建议 (a) 维持现状 —— 我的判断**：**同意 (a)**，但理由要补一条：
  报告说「(c) 是重复计分」；我同意前半句，后半句要更精确 ——
  门槛的正向信号是**判据**（「这条硬性条件成不成立」），
  与「能力命中了几项证据」**不是同一个量**，
  所以两套判据并存不算重复计分；
  真正的重复发生在「把门槛信号同时当细项算一次、又当门槛判据判一次」。
  现状（门槛信号**不**进细项组）恰恰避免了这件事。**结论仍然是 (a) 维持现状。**
- ⇒ **结论：已修 ✓，量级与三个回答都实话说、没有粉饰；(a) 维持现状我同意。**

---

## 3. I1 的五组计数场景（派单 §1.1）—— 逐条结论

**计数分组**：`aspects = {A, B, E}`、`identity = {A, C}`
（**A 既是细项又是身份写法**，C 是纯身份写法，B/E 是纯细项）。

**依据**：PRD §三态判定「满足 = 命中 `required_signals` ≥ 2 条」；
细项组就是 `required_signals`，身份组是「同一个能力的多种写法」，
按 12-C 的口径合成**一项**。

| # | 场景 | 期望 | **当前代码实测** | 结论 | 依据 |
|---|---|---|---|---|---|
| ① | 命中集 = {某个既是细项又是身份写法的信号} | 1 | **1** | ✅ **对** | 这一个信号已经占了细项那一项；再给身份项就是同一个信号被数两遍。按 PRD 字面它只命中 `required_signals` 1 条 ⇒ 部分满足/2 |
| ② | 命中集 = {那个重叠信号, 另一个纯细项} | 2 | **2** | ✅ **对** | 两个**不同的** `required_signals` 各占一项 ⇒ 命中 2 条 ⇒ 满足。规则没有把「同一细项报两遍只算一项」误用到「两个不同细项」上 |
| ③ | 命中集 = {纯身份写法}（不含任何细项） | 1 | **1** | ✅ **对** | 细项 0 项 + 身份项 1 项 = 1；命中 0 条 `required_signals` 但身份写法证明了能力 ⇒ 部分满足/2（身份项是 12-C 定的合成一项） |
| ④ | 命中集 = {纯细项 × 2} | 2 | **2** | ✅ **对** | 两条不同的 `required_signals` ⇒ 满足 |
| ⑤ | 命中集 = {纯细项, 纯身份写法} | 2 | **2** | ✅ **对** | 细项 1 项 + 身份项 1 项 = 2 ⇒ 满足 |

**五条全部符合派单的期望值。** 派单 §1.1 的第 2 问
（「『同一个细项被模型报两遍只算一项』有没有把别的计数场景改坏？」）：
**没有** —— 场景 ②④ 证明两个不同细项仍算 2 项；
`test_two_real_fine_items_still_count_two` 与
`test_the_same_fine_item_reported_twice_counts_one` 两条用例分别钉住这两头。

**但这五条里有一条是「精确字符串」的前提下成立的** ——
派单 §1.1 的措辞（「既是细项又是身份写法的信号」）在**归一化口径**下还有第 ⑥ 种情形，
当前代码**没覆盖**：

| # | 追加场景（归一化口径） | 期望 | **当前代码实测** | 结论 |
|---|---|---|---|---|
| ⑥ | 命中集 = {'Python', 'python'}（**同一个词的两种大小写写法**；'Python' 是细项、'python' 是身份写法） | 1 | **2** | ❌ **错**（= I-A） |

⇒ **这五组场景全对，但这五组都在「精确字符串」的世界里问** ——
真实匹配层（`normalize_for_match`）的世界里还有第 ⑥ 组，而它答错了。
**这既是 I-A 的成因，也是 I-E（词表级用例只覆盖精确重叠）的成因。**

---

## 4. §2 回归与越界检查

| 检查项 | 结果 | 依据 |
|---|---|---|
| 全量后端测试 | ✅ **596 passed, 6 warnings** | `cd backend && .venv/Scripts/python.exe -m pytest -q` |
| 全量前端测试 | ✅ **43 passed（6 个文件）** | `cd frontend && npx vitest run` |
| `app/models/` 没被改 | ✅ | `git show --name-only 816aac9` 无此路径 |
| `app/services/vocabulary.py` 没被改 | ✅ | 同上 |
| `app/services/scoring.py` 没被改（聚合公式/覆盖度地板/档位阈值） | ✅ | 同上；`S = 100 × Σ w_i·(s_i−1)/4 / Σ w_i` 与 `COVERAGE_FLOOR = 0.60` 原样 |
| `judge_gate`（门槛判定）没被改 | ✅ | `git show --name-only 816aac9` 里没有 `judging.py` 的 `judge_gate` 段改动（`judging.py` 改的是 `_rejected_note` / `compose_reason` / `build_missing`） |
| **门槛语义没被改**（M4） | ✅ | `alignment.py` **完全没在 816aac9 的文件列表里** |
| `exp/` 之外的检索逻辑没被改 | ✅ | 816aac9 的文件列表只有 `anchors.py` / `judging.py` / `model_judging.py` / `Report.vue` + 测试 + 文档 |
| **没有新增模型调用** | ✅ | `git show 816aac9 -- model_judging.py` 里 `+\s*llm\.chat\|chat_json\|chat\(` 无命中 |
| **没有合并逐项判定调用** | ✅ | 同上；编排层仍是每条要求一次调用（`judge_requirement_with_model` 签名与调用点未变） |
| **PRD 原文没被改** | ✅ | 816aac9 的文件列表里没有任何 PRD 文件（拟补的措辞只写在 `task-12-fix-report.md` §拟补段落与 `progress.md`） |
| 台账 #10（`match_evidence` 的 capability 兜底）真的删干净了 | ✅ **代码里确实删了**（不只看台账） | `git diff 6f783ed^ 6f783ed -- backend/app/services/judging.py` 显示两段兜底被删；当前 `judging.py:284-287` 只剩 `hits = hit_signals(...)`，**没有** `capability in haystack` 与 `text in haystack` 两条分支 |
| 台账 #13（要求原文兜底）真的删干净了 | ✅ **代码里确实删了** | 同上；`grep -rn "text\[:20\]" app/services/` 只剩 `llm.py`（JSON 解析）与 `structuring.py`（JD 矛盾提示），**判定层没有** |
| 提交纪律：无 `.env`/密钥文件 | ✅ | `git show --name-only 816aac9 \| grep -iE "\.env$\|\.key\|\|\.pem\|\.png$"` 无输出 |
| 提交说明里有没有不实陈述 | ⚠️ **有一处不精确**（见下） | 提交消息第 1 条写「词表 328/1346 条目存在这种重叠」—— **这句话本身是对的**（328 确实是精确重叠的条目数），但它**让人以为重叠面就是 328** —— 归一化后还有 286 条（I-A） |
| `docs/` 里的数字能不能找到出处 | ✅ 逐条核过（见下） | |

**docs 数字溯源（逐条核）**：

| 文档里的数 | 出处 | 结论 |
|---|---|---|
| 「后端 596 通过 / 前端 43 通过」 | 实测 `596 passed` / `43 passed` | ✅ |
| 「Task 12 修复轮再加 25 条（→ 596）：model_judging +12 / anchors +11 / judging +2」 | `git diff 668846e 816aac9` 实测 **+12 / +11 / +2 = 25** | ✅ |
| 「model_judging 164 / judging 67 / anchors 39」 | 实测 `grep -c "def test_"` = **164 / 67 / 39** | ✅ |
| 「纯计算 57.871064467766125 / 0.6400 / 一般」 | 我独立跑 `exp/live_run.py --pure --snapshot D:/tmp/aijm11a/snap.json --no-snapshot-write` → **score=57.871064467766125, coverage=0.6400274160383824, band=一般** | ✅ 逐位相同 |
| 「命中信号合计 26」 | 实测 21 条 `hit_signal_count` 求和 = **26** | ✅ |
| 「简历未证明 8 条」 | 实测 = **8** | ✅ |
| 「21 条里只有 R15 的状态变了（R15 满足/4 → 部分满足/2）」 | 实测 R15 = 部分满足/2，R01 满足/4、R05 满足/3、R06 满足/3、R07 满足/4、R10 满足/5、R11 满足/5、R12 满足/5、R13 满足/4、R14 满足/4 | ✅（Task 12 那轮的结论，本轮**逐条状态不变**，符合「一个数字都没动」的叙述） |
| 「21 条里 3 条门槛型，真正被卡住的只有 R15」 | 实测 `gate_state` 非 None = R15/R16/R17；只有 R15 hits=1 | ✅ |
| 「R15 变满足 ⇒ +3.91~11.72（57.87 → 61.78~69.59）」 | 我按聚合公式自己算 = **+3.9061 / +7.8122 / +11.7182** | ✅ 逐位一致 |
| 「R15 挂到了软技能标签 235『跨团队协作沟通』，族是『前端开发』」 | 词表实测 tag 235 `required_signals=['后端','测试','高效协作','推动项目落地']`、`family_id='前端开发'`；快照 R15 的 `counting_groups` 正是这组 | ✅ |
| 「词表 328/1346 条目受影响」 | 实测 328（精确口径） | ✅ 数字对，但**口径不完整**（归一化后还有 286 条，I-A） |
| 「快照 md5 `4e10235f83695f49d819da2ab6063893` 未回写」 | 本轮全程 `--no-snapshot-write`；未触碰该文件 | ✅ |

**台账 `progress.md` 的控制器补充一节（`dd8a185`）**：
新增的是「控制器补充 —— 两笔留给『词表/检索那一波』的债」，
记 `covered_ratio` 方向反了（债 1）与词表细项串味 tag 104（债 2）。
**它与既有记录不冲突** —— 既有记录 #10/#13 说的是「两条兜底已删（`6f783ed`），
纯计算路径命中集 ⊆ 有效信号全集」，控制器这两笔债说的是
**`covered_ratio` 的打分方向**与**词表内容串味**，都在别的层（检索打分 / 词表内容），
与「命中集是否 ⊆ 全集」无关。**我按派单 §2.5 只核对不改动，台账我一个字没动。**

**⚠️ 但它与本轮 I-A 有一处需要控制器知道的关联**：
控制器在债 2 里自己写了那张表 ——
「`required_signals` ∩ (标签名 + 同义词) ≠ ∅ 的条目：**328**（与评审一致），
其中「只命中那个重叠信号 → 命中数被虚高成 2 → 跨过 ≥2 判满足」**328 条全部**」，
并加了一句「但它顺带说明：词表里**信号被复用得很厉害**」——
**方向完全正确**，只是那个「复用得很厉害」还包括**归一化后同名**的那 286 条。
这一条应与 I-A 一起进「词表/检索那一波」的清单。

---

## 5. 变异复现的原文（派单 §3）

五组。每一组都是「把修复**退回成缺陷状态** → 跑对应测试 → 确认**红** → **立刻恢复**」。
**工作区当前是干净的**（`git status --porcelain` 无输出；
`anchors.py` md5 `17d3944281bdcf704b88197af71b3726`、
`model_judging.py` md5 `a75bb33671434ab4a67f712561de56c3`、
`Report.vue` md5 `9c0ba61e6825f719853d83db36449141`，
与变异前逐一比对一致）。

### 组 (a) —— `count_hit_signals` 退回 668846e 的缺陷口径

```python
    n = sum(1 for s in hit_signals if s in aspects)
    if any(s in identity for s in hit_signals):
        n += 1
    return n
```

`cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_anchors.py` 原文：

```
E       AssertionError: assert 2 == 1
E        +  where 2 = JudgementOutcome(req_code='R01', state='满足', score=4, cited_ev=['E01'], reason='有明确证据支持：主导，命中 2 项信号', missing='缺少可量化的成...], 'counting_groups': {'aspects': ['消息队列', '异步解耦', '削峰填谷', '消息可靠投递'], 'identity': ['消息队列开发', '消息队列']}}, conflict=False).hit_signal_count

tests\test_anchors.py:328: AssertionError
__________ TestTag35Example.test_the_state_is_partial_not_satisfied ___________

    def test_the_state_is_partial_not_satisfied(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = self._requirement()
        align_requirements([req], self._index())
        out = judge_requirement(req, [self._evidence()])
>       assert out.state == "部分满足"
E       AssertionError: assert '满足' == '部分满足'

tests\test_anchors.py:337: AssertionError
_ TestVocabularyLevelOverlapNeverCrossesTheLine.test_no_overlapping_entry_reaches_two_from_one_signal _

    def test_no_overlapping_entry_reaches_two_from_one_signal(self):
        ...
            for sig in overlap:
                n = count_hit_signals([sig], groups)
>               assert n < 2, (tid, t["name"], sig, n)
E               AssertionError: (489, '特征工程', '特征重要性', 2)
E               assert 2 < 2

tests\test_anchors.py:402: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_overlapping_signal_alone_counts_one
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_overlapping_signal_does_not_add_the_identity_item
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_two_real_fine_items_still_count_two
FAILED tests/test_anchors.py::TestOverlapSignalIsCountedOnce::test_the_same_fine_item_reported_twice_counts_one
FAILED tests/test_anchors.py::TestTag35Example::test_the_resume_proves_one_fine_item
FAILED tests/test_anchors.py::TestTag35Example::test_the_state_is_partial_not_satisfied
FAILED tests/test_anchors.py::TestVocabularyLevelOverlapNeverCrossesTheLine::test_no_overlapping_entry_reaches_two_from_one_signal
7 failed, 32 passed, 1 warning in 3.29s
```

⇒ **红 ✓**（7 条，含评审给的 tag 35 例子与词表级那条）。

### 组 (b) —— `check_verdict_consistency` 退回「抛异常」

```python
    raise ValueError(
        "模型判「满足」，但它自己给的证据 counts 全是 false —— "
        "一条都没算数，命中信号数为 0"
    )
```

`cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_model_judging.py` 原文：

```
>       raise ValueError(
            "模型判「满足」，但它自己给的证据 counts 全是 false —— "
            "一条都没算数，命中信号数为 0"
        )
E       ValueError: 模型判「满足」，但它自己给的证据 counts 全是 false —— 一条都没算数，命中信号数为 0

app\services\model_judging.py:448: ValueError
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_all_false_with_satisfied_is_not_blocked
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_state_comes_from_the_anchor_table
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_discrepancy_is_kept_in_the_trace
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_model_reasoning_is_not_thrown_away
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_check_function_is_public
5 failed, 159 passed, 1 warning in 3.87s
```

⇒ **红 ✓**（5 条，含「差异进轨迹」「模型推理不丢」两条关键项）。

### 组 (c) —— I3 的 `_candidates_of_group` 退回「不按身份分组」

把 `_candidates_of_group` 的分组逻辑整段删掉，只留
`return list(requirement_signals), "all"`（= 旧的「按全集顺序取」）。

`cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_model_judging.py` 原文：

```
            ["redis"], self.UNIVERSE, "使用 redis 做缓存", self.GROUPS)
>       assert kept == ["redis"]
E       AssertionError: assert ['Redis'] == ['redis']

E         At index 0 diff: 'Redis' != 'redis'
E         Use -v to get more diff

tests\test_model_judging.py:2502: AssertionError
__ TestMappingFollowsTheIdentityGroup.test_the_production_path_maps_by_group __

    def test_the_production_path_maps_by_group(self):
        """**生产路径**（`validate_citations`）也按身份取。"""
        req = self._req()
        cand = _cand("E01", quote="使用 redis 做缓存")
        m = _model([("E01", True, ["redis"], "用过")])
        accepted, _rejected, _dropped = validate_citations(m, [cand], req)
>       assert accepted[0].hit_signals == ["redis"]
E       AssertionError: assert ['Redis'] == ['redis']

tests\test_model_judging.py:2527: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_identity_spelling_maps_into_the_identity_group
FAILED tests/test_model_judging.py::TestMappingFollowsTheIdentityGroup::test_the_production_path_maps_by_group
2 failed, 162 passed, 1 warning in 3.60s
```

⇒ **红 ✓**（2 条：细项↔细项、身份↔身份各一条；生产路径那条也红了）。

### 组 (d) —— M2/§3.1 的 `n == 0` 分支退回 `n <= 1`

```python
        elif n <= 1:
            score = 2
```

`cd backend && .venv/Scripts/python.exe -m pytest -q tests/test_anchors.py tests/test_judging.py tests/test_model_judging.py` 原文：

```
        out = self._run(dict(self.PAYLOAD))
        assert out.state == "部分满足"
>       assert out.score == 1
E       AssertionError: assert 2 == 1
E        +  where 2 = JudgementOutcome(req_code='R01', state='部分满足', score=2, cited_ev=[], reason='模型推理：x\n检索范围内找到 2 条相关经历，但都不足以证明本条要求', mis... '模型判断「满足／5 分」与锚定表算出的「部分满足／2 分」不一致，已采信锚定表；模型判「满足」，但它自己给的证据 counts 全是 false —— 一条都没算数，命中信号数为 0，按锚定表落档'}, conflict=False).score

tests\test_model_judging.py:2333: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_s1_zero_hits - Asser...
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_zero_and_one_hits_are_not_the_same_band
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_zero_hits_is_never_satisfied
FAILED tests/test_anchors.py::TestApplyAnchorTable::test_s1_no_recent_contact
FAILED tests/test_model_judging.py::TestVerdictConsistencyIsChecked::test_the_state_comes_from_the_anchor_table
5 failed, 265 passed, 1 warning in 3.98s
```

⇒ **红 ✓**（5 条；「命中 0 → s=1」与「0 与 1 不同档」都钉住了）。

### 组 (e)（额外）—— 前端：`hits_basis` 那行不渲染

把 `Report.vue` 的 `v-if="hitsBasisText(j)"` 改成 `v-if="false"`。

`cd frontend && npx vitest run` 原文：

```
 FAIL  tests/views/analysis/Report.spec.ts > 报告页命中口径 > 不许把整个 search_trace 渲染出来
AssertionError: expected '69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0已满…' to contain '模型采纳 1 条证据'

Expected: "模型采纳 1 条证据"
Received: "69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0已满足本科学历命中 1 项正向信号证据矩阵满足熟悉 Java 后端开发核心权重 30%4 分有明确证据支持未找到对应原文 有异议 亮点这几条是你简历里最有力的部分，改简历时别删。5 分熟悉 Java 后端开发「使用 Java 开发订单系统」取消提交"

 ❯ tests/views/analysis/Report.spec.ts:398:28
    398|     expect(wrapper.text()).toContain('模型采纳 1 条证据')
       |                            ^
    399|     expect(wrapper.text()).not.toContain('这段模型原文不许出现在报告里')
     400|   })

 Test Files  1 failed | 5 passed (6)
      Tests  2 failed | 41 passed (43)
```

⇒ **红 ✓**（2 条）。

---

## 6. 18 条全局约束 —— 本轮新动过的那几条，是否还有用例守着

**本轮真正动到的约束**（改动落在判定内核与报告页）：
#7（state↔score）、#8（s=1 计入 J、贡献 0）、#11（引用不实）、
#13（禁词）、#14（逐项独立，不合并）、#15（调用上限）。

| # | 约束 | 本轮是否触及 | 还有没有用例守着 | 结论 |
|---|---|---|---|---|
| **7** | state ↔ score 一一对应 | ✅ 触及（`apply_anchor_table` 改了分支） | ✅ `test_scoring.py::TestStateScoreValidator::*`、`test_pipeline.py::TestJudgements::test_state_score_correspondence_valid`、`test_judging.py::TestFiveAnchorTable::test_state_score_correspondence_is_valid`、`test_anchors.py::TestApplyAnchorTable::test_state_score_one_to_one_mapping` | ✅ **有** |
| **8** | s=1 计入 J 分母、贡献 0 | ✅ 触及（0 → s=1） | ✅ `test_scoring.py::TestAggregate::test_score_one_contributes_zero_but_counts_in_denominator`、`test_unmentioned_gate_counts_in_denominator_not_numerator` | ✅ **有** |
| **11** | 引用不在原文 → 降级或不渲染 | ✅ 触及（`validate_citations` 传了 groups） | ✅ `test_prd_acceptance.py::TestPrdCase6InvalidCitation::test_evidence_not_in_resume_is_dropped` | ✅ **有** |
| **13** | 禁止「你不具备」等 | ✅ 触及（模型自由文本进报告） | ✅ `test_judging.py::TestCopy::test_unproven_copy_is_neutral`；**且本轮我另跑了 5 个禁词逐个注入的端到端实测**（§2 M3 那张表），零泄漏 | ✅ **有** |
| **14** | 判定逐项独立、不合并 | ✅ 触及（模型路径） | ⚠️ 仍是**半条** —— `test_pipeline.py::TestJudgements::test_judgement_per_requirement` 守着「逐项」；「降级时也不得合并调用」仍**没有对象**（全局约束 §5.2 早就记了这一点，本轮没动） | ⚠️ **仍是半条**（不是本轮造成的） |
| **15** | 调用上限 60、软告警 45 | ✅ 触及（模型路径，但没加调用） | ✅ `test_hard_constraints.py::TestPrdNumbersArePinned::*`、`TestMeterIsWiredToThoseNumbers`；`test_llm_meter.py::TestCallMeter::*`、`test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded` | ✅ **有** |

**另外三条本轮间接触及、也确认还有用例守着的**：
#1/#2（权重层级序，`test_scoring.py::TestWeightDecorrelation::*`）、
#9（门槛三态，`test_judging.py::TestGateThreeStates::*` 等）、
#10（覆盖度 < 0.60 不出分，`test_scoring.py::TestAggregate::test_coverage_below_floor_gives_no_score`）——
本轮**没碰**这些的实现，用例原样在。

**⚠️ 约束层的一个新缺口（I-E 的另一面）**：
「**判定层内命中计数的规则只有一份**」这条不变量，
本轮用 `count_hit_signals` 唯一实现把它钉住了（好），
但**「计数规则与匹配层同口径」**这条**没有**任何用例守着 ——
`count_hit_signals` 用精确字符串、`signal_matches` 用归一化，
两者的等价关系不一致时**没有任何一条测试会红**（I-E 的实测证明了这一点）。
建议把「计数层的重叠判定必须与 `normalize_for_match` 同口径」写成一条显式约束，
并由 I-E 那条扩大的词表级用例守着。

---

## 7. 没解决的 / 留给下一轮的

1. **I-A（Important）必须修** —— 286/1346 条词表条目仍被虚高计数。
   修法见 §1 I-A（一处 `count_hit_signals` 的改动 + 一处用例的改动），
   **在这份快照上是沉默的**（分数不动），但线上真实 JD 会踩到。
2. **泛用词点亮多个细项**（`sql` 点亮多个 MySQL 细项、`后端` 点亮年限类标签）——
   词表内容问题，**上一轮就记为「留给词表/检索那一波」**，本轮没碰（也不该碰）。
3. **对齐挂靠错**（R15 → 软技能标签 235；控制器新记的 `covered_ratio` 方向反了）——
   词表/检索那一波。
4. **模型路径只跑 1 次**，分数变化无法归因（修复轮报告 §7 第 3 条，如实）。
   本轮**没有跑模型路径**（key 配额有限），模型路径的数字未独立复核。
5. **90 秒端到端目标仍无实测结论**（修复轮没重跑全流程）。
6. **I3 兜底路径的位置依赖**（I-D）与 **「同口径」措辞没清干净**（I-B）——
   建议并入下一轮，不必单开一轮。
7. **台账 `progress.md`**：控制器新补的「词表/检索那一波」那节我核对过，
   **与既有记录不冲突**，我**一个字没动**。
   但它那节里的「328 条」应补上「归一化后另有 286 条」（与 I-A 一并）。

---

## 8. 纪律自证

- **只读**：`backend/app/`、`backend/tests/`、`frontend/src/`、`frontend/tests/`
  **本轮从未作为交付内容修改**；
  §5 的五组变异全部是「改 → 跑 → 立刻恢复」，
  收尾 `git status --porcelain` **无输出**，
  三个文件的 md5 与变异前逐一比对一致（见 §5 开头）。
- **零模型调用**：本轮所有脚本都是纯计算路径或假 LLM；
  `exp/live_run.py --pure --snapshot … --no-snapshot-write` 跑的是纯计算；
  **没有调用过任何真实模型**。
- **临时脚本**全在 `D:/tmp/ajm3fix/`；仓库里没留任何临时文件。
- **`.env` 的内容一个字都没进过本报告或终端输出**。
- **本报告只提交这一个文件**（`git add -f .superpowers/sdd/task-12-fix-review-report.md`），
  提交前用 `git diff --cached --name-only` 确认过。
