# 终审修复波 —— 收尾前复审报告

> 派单：`.superpowers/sdd/final-fix-review-brief.md`
> 被审对象：commit `7721541`（30 个文件）；复审时 HEAD 已是 `517873b`（只加了一份词表普查文档，树上干净）
> 终审报告：`.superpowers/sdd/final-review-report.md`（7 Important + 12 Minor）
> 修复波报告：`.superpowers/sdd/final-fix-report.md`（**结论一律不采信，逐条自己跑**）
> PRD：`V3.1 PRD：JD 与简历匹配度评分.md`
> 日期：2026-12-01
> **后端 649 通过 / 前端 54 通过（我自己跑的，不是引用报告）。**

---

## 0. 一句话

**7 条 Important 里 5 条修对了，2 条只修对了一半**（I-1 的两问）；
**我另外找出 4 个新问题**（1 Important + 3 Minor），
其中**新发现的那条 Important 是：降级之后 `reason` / `missing` 还在说「有明确证据支持」** ——
降级留了痕，但**留的痕只有一半，用户看到的还是自相矛盾的文案**。
**这一枝现在不能签收**，但离签收只差三处小改动（见 §6）。

---

## 1. 结论

### 1.1 能不能收尾

**还要再修。3 Important、7 Minor。**

- **3 Important**：
  - **N-1（新）**：I-4 的降级只改 `state` / `score`，**不改 `reason` / `missing`** ——
    降级后落库那一行是「简历未证明」配「有明确证据支持：主导，命中 2 项信号」。
  - **I-1(a) 半修**：旧口径**不再静默**（轨迹里有 `counting_basis`），但
    **「同一份简历，词表有没有 seed，分数不一样」这个症状本身没修**，
    而且 `counting_basis` 在空词表分支读作 `vocab_groups` —— **分辨不出「按真词表细项数」与「按派生细项数」**。
  - **I-1(b) 半修**：计数**规则**同构了（同构这点修对了），但**细项批次不是同一批**，
    「口径只有一份」这句话只对「规则」成立、对「数什么」不成立。
- **7 Minor**：见 §2.2、§2.3。其中一条是**修复波自己的提交说明里的不实陈述**（台账 #3 的判定），
  一条是 `judging.py:15` 的 docstring 与 PRD 新行不一致，
  一条是「简历未证明」的 8 条**没留 `counting_basis`**。

### 1.2 严重度分布

| 严重度 | 条数 | 说明 |
|---|---|---|
| **Important** | 3 | N-1（降级后文案不自洽）、I-1(a) 半修、I-1(b) 半修 |
| **Minor** | 7 | M-A～M-F + M-F'（见 §2.2、§2.3） |

### 1.3 交付文档数字

**全部逐条溯源通过**（§5）。三句必须出现的话**都在**（§5.3）。
但**交付文档漏了一件它自己承认的事**：修复波 §7.4 承认「未对齐分支的命中集合仍比对齐分支松」，
`docs/V3.1-交付状态.md:589` 确实记了 —— 这条**记到了**。
**真正漏记的是 I-1(a) 的另一半**：文档说「轨迹里有 `counting_basis`」，
但**没说 `counting_basis` 在空词表分支读作 `vocab_groups`**（与真词表分支**同值**），
读者会以为看到 `vocab_groups` 就等于「按词表数过」。

---

## 2. 逐条结论

### 2.1 7 条 Important

| # | 终审点的问题 | 修复波的结论 | **我的判定** |
|---|---|---|---|
| I-1(a) | 空词表分支静默退回旧口径 | 「不再静默」 | **半修**（Important） |
| I-1(b) | 两条对齐分支口径不一致 | 「同构了，只是命中来源不同」 | **半修**（Important） |
| I-2 | 门槛「未提及」进了 S 的分子 | 「修好了」 | **已修** ✅（本数据上无效力，见下） |
| I-3 | 采样中位数只换分数 | 「整套替换」 | **已修** ✅ |
| I-4 | `validate_state_score` 没接线 | 「聚合前 + 落库时都接了」 | **已修但留了半截**（新 Important N-1） |
| I-5 | 纯计算路径「命中 0 项」文案写反 | 「改了」 | **已修** ✅ |
| I-6 | 没有「可展开查看检索范围」 | 「补了折叠面板 + 白名单」 | **已修** ✅ |
| I-7 | 146.5 s vs 90 s | 「采样并行化，47.0 → 31.8 s」 | **实现已修** ✅ / **归因不可证**（Minor M-C） |

---

#### I-1(a) —— 半修。**「不再静默」成立，「分数不一样」没修**

**终审要求**：旧口径兜底「不许再静默」，要**构造用例证明痕迹找得到**，并说清痕迹落在哪。

**我自己跑的结果**（`D:/tmp/fr2/probe_i1_end_to_end.py`，零模型调用）：

```
A. 空词表分支：轨迹一路跟到判定结果
  判定结果的 search_trace keys = ['candidates', 'counting_basis', 'counting_groups',
                                   'fallback_used', 'family_filter', 'notes', 'query',
                                   'total_in_family', 'total_in_table']
  counting_basis = vocab_groups
  fallback_used  = True
  notes          = ['词表未加载（索引为空），本次未执行等价检索 —— 计数分组按派生信号兜底生成']
  → 面板能不能看出「这是词表没加载的兜底」？ True

B. 有词表（挂靠成功）时，同一个键长什么样
  fallback_used = False
  notes         = []
  counting_basis= vocab_groups
  → 空词表与有词表的 counting_basis 一样吗？ True
```

**结论一（成立的部分）**：痕迹**找得到**，落点有三层 ——
① 判定结果的 `search_trace`；② 落库 `Judgement.search_trace` JSON 列；
③ 前端折叠面板（`fallback_used` + `notes` **都在白名单里**，页面上看得见「词表未加载（索引为空）」）。
**「静默」这个词可以划掉。**

**结论二（不成立的部分）**：终审点名的**症状**是
「**同一份简历，词表有没有 seed，分数不一样**」，**这个症状没修**。
我拿同一份快照跑了两遍（`D:/tmp/fr2/probe_seed_vs_empty.py`，纯计算路径，零模型调用）：

```
--- seeded ---
  分数 = 57.871064467766125  覆盖度 = 0.6400274160383824  档位 = 一般
   R05 满足     s=3 n=2 basis=vocab_groups
   R15 部分满足   s=2 n=1 basis=vocab_groups
--- empty ---
  分数 = 65.6832298136646  覆盖度 = 0.6400274160383824  档位 = 良好
   R05 部分满足   s=2 n=1 basis=vocab_groups
   R08 满足     s=4 n=3 basis=vocab_groups
   R15 满足     s=4 n=2 basis=vocab_groups
```

**分数 57.87（一般）→ 65.68（良好）** —— 档位都跨了。
覆盖度一样（0.6400274160383824），**整个差都在分子上**：
R05 满足/3→部分满足/2、R06 满足/3→部分满足/2、R08 部分满足/2→满足/4、
R10 n3→2、R11 n3→2、R13 n3→2、R15 部分满足/2→满足/4。

**（一个必须说清的巧合）**：65.68 这个数**有两个来源**。
我另外把「有词表 + 旧计数口径」（`count_hit_signals(hits, None)`）跑了一遍 ——
**也是 65.6832298136646**，命中信号合计 40（与 Task 12 报告的「修复前 40」一致）。
手工核了加权贡献：**R05/R06 各降一档（−0.0111 各）、R08 升一档（+0.0222）**，
三者权重相同（0.04441398217957505）⇒ **Δ = 0.0，精确抵消**。
⇒ **「有词表但用旧口径」与「没词表用派生细项」在总分上撞成了同一个数**，
但**逐条状态完全不同**。**这个巧合会让排障的人更容易误判**，也是下面 M-D 必须修的理由之一。

**关键**：两次的 `counting_basis` **都是 `vocab_groups`** ——
**空词表分支明明用的是「要求原文派生短语」，轨迹却标成「按词表分组数」**。
`anchors.py:207` 的 `mark_counting_basis` 只看「有没有分组」，
**不看分组是从词表来的还是从要求原文来的**。
→ 排障的人看到 `vocab_groups` 会以为「按词表数过」，其实没有。

**建议改法**（三处，半天）：
1. `anchors.py` 新增第三个口径值 `COUNTING_BASIS_DERIVED = "derived_groups"`，
   `mark_counting_basis` 按 `groups` 的来源打标（词表细项 vs 派生细项），
   或在 `counting_groups` 里加一个 `"source": "vocab" | "derived"` 键；
2. 空词表分支写 `counting_basis=derived_groups`（或 source=derived），
   **让 `counting_basis` 真的能分辨两种来源**；
3. 交付文档补一句「seed 与不 seed 的分数本来就不一样（当前 57.87 vs 65.68），
   这不是 bug，是「细项从哪来」不同；**57.87 是有词表时的数**」。

> 顺带：**旧口径兜底本身仍然存在**（`anchors.py:216` 的 `count_hit_signals(hits, None)`）。
> 老数据 / 从没对齐过的要求仍走它。痕迹**在库里查得到**（`search_trace.counting_basis`），
> 但**页面上看不到**（`search_trace` 只有 `counting_basis` 一个键，
> 前端白名单里一个字段都不匹配 → **面板整个不出现**）。
> 探针（`D:/tmp/fr2/probe_legacy_trace_findable.py`）：
> ```
>   search_trace = {'counting_basis': 'legacy_flat_count'}
>   → 页面白名单里能看到的字段： （一个都没有 —— 面板直接不出现）
>   → 页面上能不能看出「这条是按旧口径数的」？ **不能**
> ```
> 终审建议的是「改成**显式告警**」；落成了轨迹键。这在**排障**意义上够，
> 在**用户**意义上不够 —— 但 PRD 没要求用户看见它，**记为 Minor（M-B）**，不算 Important。

---

#### I-1(b) —— 半修。**规则同构做到了，「细项批次不是同一批」没做到**

**终审的原话**：修完之后「两条分支的计数规则才真的只剩『命中集合来源不同』这一个差别」。
**派单要我判**：*同一组要求的细项在两条分支上是不是同一批？如果不是，「口径只有一份」的说法是不是又打了折扣？*

**我构造了同一条要求 + 同一段证据，让它分别走两条分支**（`D:/tmp/fr2/probe_i1_end_to_end.py`）：

```
C. I-1(b)：同一条要求 + 同一段证据，两条分支的「细项批次」是不是同一批
  挂靠成功 aspects = ['接口开发', '服务端实现', '性能优化']
  挂靠不上 aspects = ['具备三年以上互联网后端开发经验']
  集合相同？ False
  identity 挂靠成功 = ['后端开发', 'backend']  挂靠不上 = ['后端开发']
  → 判定结果：
     挂靠成功 n=1 state=部分满足 score=2
     挂靠不上 n=2 state=满足 score=4
```

**答案：不是同一批。**

- **规则层面**：同构**做到了**。两条分支现在都：
  - 门槛信号不算细项（`alignment.py:212`）；
  - 能力名归身份不归细项（`alignment.py:216`）。
  **这一条修对了，突变测试证明它有牙齿**（§4.5）。
- **批次层面**：**没做到**。挂靠成功时细项是**词表条目的 `required_signals`**，
  挂靠不上时细项是**要求原文切出来的短语**。
  同一段证据在两条分支下命中的是**不同的东西**，n 分别是 1 和 2，
  **档位直接差一档（部分满足/2 → 满足/4）**。

**判定**：修复波 §5.2 **自己承认了这件事**（「两条分支的 n 仍不同（1 vs 2）」），
理由是「命中集合来源不同，这是设计，不是口径分裂」。
**这个理由在「设计」这一层成立，但它不能给「口径只有一份」这句话免罪** ——
因为**用户看到的结果（分数、档位）确实依赖这条要求走了哪条分支**，
而**哪条分支取决于词表内容**（§2.8 已量过 6/21 条挂靠会变）。
词表一改 → 哪些要求走哪条分支变 → **分数跟着变**。

**⇒ 「口径只有一份」这句话打了折扣，且折扣不止一分**：
- 「**计数规则**只有一份」✅ 成立；
- 「**数的东西**只有一批」❌ **不成立**；
- 「**同一份简历 + 同一段证据 → 同一个档位**」❌ **不成立**。

**建议改法**（**这条是口径决策，不能在收尾前自己拍**）：
1. 在**代码注释与提交说明**里把「口径只有一份」改成
   「**计数规则只有一份；命中的细项批次各有来源，同一条要求走不同分支会差一档**」——
   现在 `alignment.py:191` 的注释写的是「两条分支的差别**只应该有**『命中集合从哪来』这一个」，
   **「只应该有」是祈使句，不是事实陈述**，读者会当成已经做到了；
2. **交付文档**补一节「未对齐分支偏松」，把 57.87 vs 65.68 的实测差写进去；
3. **下一轮的口径决策**（要不要让未对齐分支也用词表细项，
   或者干脆让未对齐要求**不参与打分**只进矩阵）—— **这一条必须由控制器拍**。

---

#### I-2 —— 已修 ✅（但在这份数据上**无效力**，修复波的 §4.1 解释错了）

**终审点的问题**：门槛「未提及」的项进了 S 的分子，直接违反 PRD §聚合与护栏第 1 条。

**修复**：`scoring.py:304-307` 的 `judged_idx` 加了 `not _is_unmentioned_gate(r)`。
`_is_unmentioned_gate` 的判据（`scoring.py:255-267`）与门槛统计那边一致
（`gate_state` 缺省当「未提及」），**判据统一了，没有两处打架**。

**突变测试证明它有牙齿**（§4.2）：把 `judged_idx` 退回只看 `state` → 立刻红。

**但修复波 §4.1 的「为什么没变」那段解释是错的**：
它说「这份快照 21 条里只有 R16 一条未对齐，而它是『简历未证明』→ 命中数为 0 → 计数口径对它没有影响」——
**这段讲的是 I-1(b)，不是 I-2**。

**我自己跑了 I-2 在这份数据上的真实效果**（`D:/tmp/fr2/probe_i2_effect.py`，
把快照的 21 条判定喂给「修复前」与「修复后」两套聚合口径）：

```
修复后 coverage = 0.6400274160383824  score = 57.871064467766125
修复前 coverage = 0.6400274160383824  score = 57.871064467766125
逐位相同？ True

门槛项清单：
  R15 state=部分满足 score=2 gate_state=通过 → 不进J？ False
  R16 state=简历未证明 score=None gate_state=未提及 → 不进J？ True
  R17 state=简历未证明 score=None gate_state=未提及 → 不进J？ True

→ I-2 在这份数据上是否触发： False
```

**I-2 在这份数据上根本不会触发** ——
R16/R17 既是「未提及」又是「简历未证明」，而「未证明」本来就靠 `state != "简历未证明"` 被排掉了；
唯一有状态又未提及的组合在这份快照里**不存在**。

**⇒ 修复波 §4.1 的「纯计算路径逐位相同」这个结论本身是对的，
但它给出的理由（关于 R16 未对齐）答非所问** ——
真正的原因是**这份数据上没有一条能触发 I-2 的组合**。
结论对、理由错。**这条不影响代码正确性**（突变测试证明逻辑对），
但**它让人误以为「I-2 对分数没有影响」是普遍成立的**——
换个数据集（有「满足/4 但门槛未提及」的项）就会**直接改分数**。

**建议改法**：把 `docs/V3.1-交付状态.md` 与修复波 §4.1 里那句
「为什么没变：R16 是唯一未对齐的一条」改成
「**为什么没变：这份快照里没有任何一条是『有状态 + 门槛未提及』的组合，
I-2 在这份数据上不触发**（触发条件见 `scoring.py:255`）」。

---

#### I-3 —— 已修 ✅

**终审点的问题**：采样落中位数时**只换分数**，`reason` / `missing` / 命中口径留在基线轮
→ 报告里「部分满足 1 分」配满足档的文案，三处自相矛盾。

**修复**：`analysis.py:129-152` 的 `_adopt_sampled_outcome` **整套替换**：
`state` / `score` / `reason` / `missing` / `hit_signal_count` / `cited_ev` /
`gate_state` / `gate_reason` / `search_trace` 全换。
`analysis.py:112-126` 的 `_merge_search_trace` 额外保住
`judge_path` / `fallback_error` / `sampling_fallback_error` 三个降级标记
（**采样轮的轨迹里没有这三个键，不保住就丢**）—— 这一步想得很细。

**突变测试证明它有牙齿**（§4.4）：退回「只换分数与状态」→ `test_pipeline.py` 立刻红。

**一个我要确认的细节**：`analysis.py:542` 的条件是 `if m is None or m == j.score: continue` ——
**中位数等于基线分时不替换**。这是对的（换了也没变化），
但要注意 `chosen` 是在 `m != j.score` 时才去找的 ——
**`stability.py:410-424` 的 `outcome_sink` 选的是「合并顺序里第一个分数等于中位数的轮」**，
**合并顺序固定按 seed**（`stability.py:348-357`），**并行不改变合并顺序** → 选择是确定的 ✅。

---

#### I-4 —— 已修，但**只修了一半**（新发现 Important N-1）

**终审点的问题**：`validate_state_score` 生产路径一次都没调，代码注释还引用了它。

**修复（对的部分）**：
- `analysis.py:561` 聚合**之前**调 `_enforce_state_score`（`analysis.py:85-109`）——
  **对**：聚合用的就是这些 state/score，不先修好，分数与档位是按一份自相矛盾的数据算出来的；
- `persistence.py:291-301` 落库时再校验一次，**最后一道防线**；
- 两处都**降级不抛异常**（抛异常会让整份报告消失），
  降级方向保守（丢掉这一条的分数，从 J 里出去 → 总分只降不升）；
- 降级**留痕**：`persistence.py:295-301` 写 `search_trace.state_score_degraded`，
  `analysis.py:104-107` 追加一条 note。

**突变测试证明它有牙齿**（§4.3）：把落库校验器整个摘掉 → 2 条用例红。

**新发现（N-1，Important）：降级之后 `reason` / `missing` 还在说「有明确证据支持」**

`_enforce_state_score`（`analysis.py:99-109`）只改两行：

```python
            j.state = "简历未证明"
            j.score = None
```

**`j.reason` / `j.missing` 一个字都没改。**
`persistence.py:307-308` 落库时写的是 `reason=j.reason, missing=j.missing` ——
**写的还是降级前那套文案**。

**我构造了一条真的矛盾判定，走完整条链路**（`D:/tmp/fr2/probe_i4_trace.py`，
把 R05 改成「满足/1」，跑 `run_analysis` → `persist_analysis` → 查库）：

```
=== 聚合前 _enforce_state_score 的效果 ===
  R05 → state=简历未证明 score=1
  R05 reason  = 有明确证据支持：主导，命中 2 项信号
  R05 missing = 缺少可量化的成果或达标的规模证明

=== 落库那一行 ===
  state = 简历未证明  score = None
  reason  = 有明确证据支持：主导，命中 2 项信号
  missing = 缺少可量化的成果或达标的规模证明
  search_trace keys = [... 'state_score_degraded' ...]
  state_score_degraded 在轨迹里？ True
```

**用户看到的报告行是**：
> **简历未证明** —— 「有明确证据支持：主导，命中 2 项信号」 / 缺失：「缺少可量化的成果或达标的规模证明」

**这正是 I-3 修掉的那一类自相矛盾**（状态与文案打架），
**只不过这次不是采样落中位数造成的，是 I-4 的降级造成的**。
**I-3 花了力气把「整套替换」做对，同一个文件里的 I-4 降级却漏了同一件事。**

**更要命的是：降级的痕迹用户看不见。**
- `analysis.py:104` 的 note 进了 `result.notes`，
  而 **`result.notes` 既不落库（`ReportSnapshot` 没有 notes 列）也不进 API 响应**
  （`app/models/analysis.py` 的 `ReportSnapshot` 列 = `['id','user_id','job_snapshot_id',
  'resume_snapshot_id','jd_hash','resume_hash','weight_profile','config_version',
  'requirement_set_hash','score','coverage','band','stability','high_cost','degraded',
  'version','llm_calls','created_at']`，`app/api/v1/analysis.py` 与
  `app/schemas/analysis.py` 里 grep `notes` **零命中**）；
- 唯一落库的痕迹 `state_score_degraded` 在 `search_trace` 里，
  **而前端白名单 `TRACE_SCALAR_FIELDS` 里没有它**（`frontend/src/components/searchTrace.ts:22-30`）。

**⇒ 一次降级在用户页面上是彻底的静默**：状态说「简历未证明」，
文案说「有明确证据支持」，**没有任何地方说「这一条被改过」**。

**建议改法**（三处，半天）：
1. `analysis.py:_enforce_state_score` 降级时**同时改文案**：
   `j.reason = UNPROVEN_REASON`（`judging.py:495` 的常量）、
   `j.missing = UNPROVEN_MISSING`（`judging.py:496`）；
   —— 文案常量已经有了，直接用，**不新造第二份**；
2. `persistence.py:291-301` 降级时**同样改 `reason` / `missing`**
   （现在只改了 `state` / `score`）；
3. `frontend/src/components/searchTrace.ts` 的 `TRACE_SCALAR_FIELDS` 加
   `'state_score_degraded'`（或在 `Report.vue` 的 `fallbackText` 里读它），
   让「这条被降级过」在页面上看得见。

---

#### I-5 —— 已修 ✅

**终审点的问题**：纯计算路径「命中 0 项」的文案方向写反了 ——
理由写「只命中 0 项信号，证据不足」（读着像「系统什么都没找到」），
缺失点写「缺少第二个证据信号」（在说有第一个、缺第二个）。

**修复**：
- `judging.py:521-531`：`hit_count == 0` 单独一支，返回 **`_rejected_note(...)`**
  （「检索范围内找到 N 条相关经历，但都不足以证明本条要求」）——
  **与模型路径共用同一份文案**（`_rejected_note` 在 `judging.py:619`），
  **没有抄第二份**（M-9 的收法一致）；
- `judging.py:673-676`：缺失点走常量 `MISSING_ZERO_HITS`（`judging.py:503`），
  也是**一份**；
- `judging.py:181`（`n_candidates = len(matched)`）把候选数传下去 ——
  **这是关键**：纯计算路径此前不传这个数 → `compose_reason` 的 n==0 分支进不去 → 落回旧文案。
- `judging.py:640-651` 的 `_rejected_note` 还补了一条：
  `if not rejected_count: return "有相关经历，但都不足以证明本条要求"` ——
  **不编一个「找到 0 条」出来**（那句话读着像系统坏了）。这个补丁很细。

**突变测试证明它有牙齿**（§4.4）：把 `hit_count == 0` 那一支并回 `hit_count <= 1` → 5 条用例红。

**我 grep 过全仓**：`MISSING_ZERO_HITS` **只有一处定义、一处使用**；
「检索范围内找到 … 条相关经历，但都不足以证明本条要求」这个句式
**只有 `_rejected_note` 一处**。**没有第二份拷贝** ✅

---

#### I-6 —— 已修 ✅（白名单是真守住了）

**终审点的问题**：PRD 在四处承诺「可展开查看检索范围」，报告页一处都没有。

**修复**：
- 新增 `frontend/src/components/searchTrace.ts`（白名单 + `buildTraceView` + `hasTraceContent`）；
- 新增 `frontend/src/components/SearchTracePanel.vue`（`n-collapse` 折叠面板）；
- `Report.vue:90`（门槛清单）与 `Report.vue:152`（证据矩阵）各挂一个面板 ——
  **没有新开页面、新开区域**，符合终审 §八.6 的建议；
- `Report.vue:390-399` 的 `hitsBasisText` / `fallbackText`
  **只读 `hits_basis` / `fallback_error` + `sampling_fallback_error` 三个键**。

**白名单是不是真的守住了？我构造了含禁词的模型原文，跑前端测试**（§4.6）：
把 `model_reasoning_raw` 加进 `TRACE_SCALAR_FIELDS` → **页面直接红了**，
红字里能看到模型原文被渲染出来。**⇒ 守卫有牙齿，不是摆设。**

**`accepted_detail[].why` 呢？** —— 它是 `search_trace` 里的一个**数组键**，
`buildTraceView` 只遍历 `TRACE_SCALAR_FIELDS`（顶层）与
`TRACE_CANDIDATE_FIELDS`（`candidates` 数组的每一项），
**`accepted_detail` 两个键都不在白名单里 → 整个键不渲染** ✅

**一个我要记一笔的事实**：`model_reasoning_raw` **只在有禁词被拦时才写**
（`model_judging.py:1016-1019`：`if blocked_terms: trace["model_reasoning_raw"] = model.reasoning`），
但 **`accepted_detail[].why` 永远带模型散文**（`model_judging.py:969-979`）——
所以「模型原文」在轨迹里**一直都在**，只是白名单挡住了。**结论不变：没漏。**

---

#### I-7 —— 实现已修 ✅ / **时间差的归因不可证**（Minor M-C）

**终审点的问题**：146.5 秒 vs PRD 的 90 秒，且没有端到端超时。

**修复（对的部分）**：
- `stability.py:348-357`：扰动轮（seed 1001..n）用 `ThreadPoolExecutor` 并发，
  **并发度封顶 `SAMPLING_PARALLEL_WORKERS = 2`**；
- **基线轮（seed 1000）走串行**（`stability.py:341`，在 pool 之外）；
- **边界加采轮（seed n..extended）走串行**（`stability.py:388-390`，在 pool 之外）——
  这一步**很对**：加采轮要不要加**取决于中位数**，是串行依赖；
- **合并顺序固定按 seed**（`stability.py:356-357`：`for sample in rounds: merge(sample)`，
  `rounds` 按 futures 提交顺序取回）→ **中位数逐位相同**；
- 有守卫测试：`backend/tests/test_stability.py::TestParallelSampling` 四条
  （中位数串并行相同、两轮真的并发（`threading.Barrier(2)`）、在飞峰值 == 2、基线轮串行）。

**我自己用零模型调用的桩函数量了并行化本身能省多少**
（`D:/tmp/fr2/probe_parallel_benefit.py`，每次判定 `sleep(0.30)`）：

```
采样范围 = ['R07', 'R15', 'R16', 'R17']
  串行 workers=1: 墙钟 3.61s
  并行 workers=2: 墙钟 2.41s
中位数逐位相同？ True
节省 1.20s（33%）
```

**并行化在机制上确实生效，中位数确实逐位相同。** ✅

**但「47.0 → 31.8 秒」这个数不能归因给并行化**：

两次实跑的产物（`D:/tmp/aijm14/model_serial.json` 与 `model_parallel.json`）我逐字段对过：

| 指标 | 串行 | 并行 |
|---|---|---|
| 分数 | 22.494110087813237 | 33.09595202398801 |
| 覆盖度 | 0.6400274160383824 | 0.6400274160383824 |
| 调用数 | 29 | 29 |
| elapsed_seconds | 47.05 | 31.8 |
| prompt_tokens | 33217 | **34382** |
| completion_tokens | 10068 | **12281** |
| requirement_set_hash | 5f663a2d… | 5f663a2d…（**相同**） |

**21 条里 8 条不同**（不是修复波说的 3 条）：R01、R05、R06、R07、R08、R09、R10、R11、R12、R13、R14 中有差异，
其中**用户可见字段（state/score/hit_signal_count）不同的恰好是 R05 / R10 / R11 三条** ✅
（这三条不在采样范围内，修复波这句**是对的**）。
**但 21 条里没有任何一条是「两次逐位相同」的** ——
修复波 §4.2 那句「**采样范围内的 4 条两次逐位相同**」是**错的**。

我逐条比了采样范围内的 4 条：

```
  R07:  [('sampling_fallback_error', '采样轮有结论退回规则匹配', None)]
  R15:  逐位相同
  R16:  逐位相同
  R17:  逐位相同
```

**R07 的 `sampling_fallback_error` 两次不同** ——
串行那次有一次采样轮退回规则匹配，并行那次没有。
**这不是「逐位相同」**。
**更关键的是：R07 的 `sampling_fallback_error` 不同，说明两次跑的采样轮行为不同** ——
**那 15.2 秒里有多少是并行化省的、多少是模型输出波动带来的，混在一起，分不开**。

**旁证（两条都指向同一个方向）**：
- 并行那次**多用了 2213 个 completion token**（12281 vs 10068），
  **干得更多反而更快** —— 这**支持**并行化有效；
- 但两次的**模型输出本身不同**（21 条里 8 条有差异），
  **模型每次输出长度不一样 → 单次调用耗时不一样 → 总耗时本来就会波动**。

**⇒ 判定**：
- **实现已修** ✅（并发正确、合并顺序确定、中位数逐位相同、有守卫测试、并发度封顶 2）；
- **「47.0 → 31.8 = 并行化省出来的」这个归因不可证** ——
  两次非受控实跑，模型输出不同、token 数不同、连采样轮的行为都不同。
  **建议改法**：交付文档与修复波 §4.2 改成
  「**采样轮并行化已实现（并发度 2），桩模型下并行化本身省 33%；
  实测两次 47.0 / 31.8 秒，但两次模型输出不同（21 条里 8 条有差异），
  **时间差不能全部归因于并行化**」。**这是 Minor**（文档表述问题，不是代码问题）。

**端到端 90 秒目标与超时重试**：修复波 §7.1/§7.2 **如实记了没做**，
交付文档 `:500-504` 与 `:568-577` 也记了 ✅ **这符合「没做的要如实记」的要求。**

---

### 2.2 12 条 Minor 的分诊复核

| # | 终审点的 Minor | 修复波处置 | **我的复核** |
|---|---|---|---|
| M-1 | `model_judging.py:865` 「两条路径口径必须完全一致」是旧宣称 | 改成「口径只有一份；命中集合各有来源」 | **已改，但改得不够** —— 见 I-1(b)：批次不同 → **降级成「计数规则只有一份；细项批次各有来源」** |
| M-2 | 交付文档把门槛项的分母口径写反 | 已改 | **已改 ✅**（`docs/V3.1-交付状态.md:199` 现在写「未提及的门槛项计入全量分母，但不进入分子」） |
| M-3 | 交付文档把 57.87 当基线陈述 | 已标「不是基线」 | **已改 ✅**（`:271`「57.87 系错挂未修时的数，不是基线」）—— **但要加一句：57.87 是「有词表时」的数**（见 I-1(a)） |
| M-4 | 计划文档与生产代码不同步 | 标「非规范、不要照抄」 | **已改 ✅**（`docs/superpowers/plans/2026-11-30-per-item-model-judging.md:3-5`） |
| M-5 | `build_candidates` docstring 与实际查询串不符 | 已改 | **已改 ✅**（`judging.py:229-236` 现在写「相似召回用的查询串是 `requirement.capability or requirement.text`」） |
| M-6 | `test_judging.py` 写着一句已被证伪的说法 | 已改 | **已改 ✅** |
| M-7 | `test_anchors.py` 未使用的 `import pytest` | 已删 | **已删 ✅**（现在 import 块里没有 pytest） |
| M-8 | `judge_gate` 自拼 haystack、正负向两套规则 | 留给 V3.2 + 记进文档 | **已记进文档 ✅**（`docs/V3.1-交付状态.md:601` 台账 #14 行） |
| M-9 | 未证明文案硬编码 5 处 | 收成两个常量 | **已收 ✅**（`judging.py:495-496` 的 `UNPROVEN_REASON` / `UNPROVEN_MISSING`，全仓 grep 只有这一处定义） |
| M-10 | 端到端超时/重试没服务端实现 | 留给下一轮 | **如实记了 ✅**（交付文档 `:504`、`:574-577`） |
| M-11 | `apply_anchor_table` 三处覆盖缺口 | 补了 4 条断言 | **已补 ✅**（`test_anchors.py` 新增 4 个 `test_`：`test_unaligned_requirement_has_aspects_and_the_capability_as_identity`、`test_non_default_required_signals_hit_is_honoured`、`test_bystander_without_recent_contact_is_exactly_one`、`test_scale_meets_compares_numbers_not_only_substrings`） |
| M-12 | 未证明路径也设 `conflict` | 记进文档 | **已记 ✅**（交付文档台账 #5 行） |

**12 条 Minor 里 11 条已按要求处理完，1 条（M-1）改得不彻底**（并入 I-1(b) 一起算）。

---

### 2.3 我新发现的（7 条：1 Important + 6 Minor）

| # | 严重度 | 位置 | 一句话 |
|---|---|---|---|
| **N-1** | **Important** | `backend/app/services/analysis.py:99-109`、`backend/app/services/persistence.py:291-308` | **I-4 的降级只改 `state`/`score`，不改 `reason`/`missing`** → 落库行是「简历未证明」配「有明确证据支持：主导，命中 2 项信号」；且降级痕迹**既不落库也不进 API**，页面上完全静默 |
| **M-A** | Minor | `backend/app/services/judging.py:15` | docstring 的 s=1 行仍写「命中信号 ≤1 且无近期接触证据」，**PRD 新行已改成「命中信号 = 0（检索范围内有候选证据，但一条都没算数）；或命中信号=1 且无近期接触证据；…」** —— 代码注释与 PRD 不一致 |
| **M-B** | Minor | `backend/app/services/anchors.py:216` + `frontend/src/components/searchTrace.ts:22-30` | 旧口径兜底（`count_hit_signals(hits, None)`）仍在；痕迹只在 `search_trace.counting_basis` 里，**前端白名单一个字段都不匹配 → 面板整个不出现 → 页面上完全看不出这条是按旧口径数的** |
| **M-C** | Minor | `backend/app/services/stability.py:348-357`、`.superpowers/sdd/final-fix-report.md` §4.2 | 「47.0 → 31.8 秒归因于并行化」**不可证**（两次模型输出不同、token 数不同、R07 的 `sampling_fallback_error` 都不同）；且「采样范围内的 4 条两次逐位相同」**这句是错的**（R07 不同） |
| **M-D** | Minor | `backend/app/services/anchors.py:207` | `counting_basis` 只有 `vocab_groups` / `legacy_flat_count` 两值，**空词表分支（派生细项）与真词表分支读作同一个值** → 轨迹分辨不出「按词表数过」与「按要求原文派生短语数过」（这是 I-1(a) 半修的技术根因） |
| **M-F** | Minor | `backend/app/services/anchors.py:208`（`mark_counting_basis`）、`backend/app/services/judging.py`（未证明分支） | **「简历未证明」的项 `counting_basis` 是 `None`** —— 我实测 21 条里 **R03/R04/R16–R21 共 8 条**（正好是全部未证明项）的轨迹**有 `counting_groups` 但没有 `counting_basis`**。因为 `mark_counting_basis` 只在 `compute_anchors` 里调，未证明路径**不走 `compute_anchors`** ⇒ 这 8 条**没有留痕**。它们 n=0 不影响分数，但**「这条为什么一个计数口径都没有」查不到** |
| **M-E** | Minor | `backend/app/services/judging.py:289`（纯计算路径）vs `backend/app/services/model_judging.py:909`（模型路径） | **PRD 澄清 ②（「简历未证明」= 检索范围内**没有任何候选证据**）在纯计算路径没实现**：纯计算路径用 `match_evidence`（**只有严格命中**），模型路径用 `build_candidates`（**严格 ∪ 相似召回**）。构造用例见 §3.2 —— 同一个要求同一段证据，纯计算落「简历未证明/None」，模型路径按 PRD 落「部分满足/s=1」 |

**M-E 的具体失败场景**（`D:/tmp/fr2/probe_scope_diff.py`，零模型调用）：

```
cap=None text='熟悉 Kubernetes 容器编排与集群运维'
   strict=[] similar=['E01']
   纯计算路径 → 简历未证明/None (hit=0)
   ★★ 候选集非空(strict 空) → 模型路径按 PRD 应落 部分满足/1；纯计算路径落 简历未证明/None
cap=None text='熟悉 AIOps 智能运维体系'
   strict=[] similar=['E01']
   纯计算路径 → 简历未证明/None (hit=0)
   ★★ 同上
cap=None text='掌握 Service Mesh 服务网格治理'
   strict=[] similar=['E01']
   纯计算路径 → 简历未证明/None (hit=0)
   ★★ 同上
```

**注意**：这三条都要求 `capability=None`。生产里 `capability` 由结构化模型给出，
**大部分情况非 None** → `strict` 能抓到证据 → 不显形。
**但 `capability=None` 在生产里是可能的**（`structuring.py:73` 是 `Optional[str] = None`，
`structuring.py:391` 有一条显式置 None 的分支），
**这是一条真实的、潜伏的分歧路径**。

---

## 3. 发现清单（按严重度）

### 3.1 【Important N-1】I-4 降级后 `reason` / `missing` 不自洽，且痕迹在页面上完全静默

**位置**
- `backend/app/services/analysis.py:99-109`（`_enforce_state_score` 的降级体）
- `backend/app/services/persistence.py:291-308`（落库时的降级体 + `reason=j.reason, missing=j.missing`）
- `backend/app/services/analysis.py:104-107`（note 写进 `result.notes`，**无处可去**）
- `backend/app/models/analysis.py`（`ReportSnapshot` 无 notes 列）/ `backend/app/api/v1/analysis.py`（响应无 notes 字段）

**具体失败场景**
1. 某条要求被模型判成「满足/4」，但 `validate_state_score` 判它不匹配（例如采样轮给了「满足/1」）；
2. 聚合前 `_enforce_state_score` 把它降成「简历未证明 / null」，**`reason` 仍是「有明确证据支持：主导，命中 4 项信号」**；
3. 落库时 `state="简历未证明"`、`score=None`、`reason="有明确证据支持：主导，命中 4 项信号"`、
   `missing="缺少可量化的成果或达标的规模证明"`；
4. 用户在报告页看到：**状态标签「简历未证明」/ 正文「有明确证据支持：主导，命中 4 项信号」/ 缺失「缺少可量化的成果或达标的规模证明」** ——
   **三处自相矛盾**，与 I-3 修掉的那一类一模一样；
5. 降级这件事**页面上一个字的痕迹都没有**：
   - note 进了 `result.notes` → `ReportSnapshot` 没有 notes 列 → **不落库**；
   - API 响应里 grep `notes` **零命中** → **不进响应**；
   - 唯一落库的 `state_score_degraded` **不在前端白名单里** → **页面上不显示**。

**建议改法**
- `analysis.py:_enforce_state_score` 降级时同时改文案：
  `j.reason = UNPROVEN_REASON` / `j.missing = UNPROVEN_MISSING`（`judging.py:495-496` 的现成常量，**不新造第二份**）；
- `persistence.py` 降级分支同样改 `reason` / `missing`；
- `frontend/src/components/searchTrace.ts` 的 `TRACE_SCALAR_FIELDS` 加 `'state_score_degraded'`，
  或在 `Report.vue` 的 `fallbackText` 里读它 → 让降级在页面上看得见；
- 补一条守卫测试：**降级后 `reason` 里不许再出现「有明确证据支持」**。

### 3.2 【Important I-1(a) 半修】seed 与不 seed 的分数不一样（57.87 vs 65.68），而 `counting_basis` 分辨不出来

**位置**
- `backend/app/services/anchors.py:204-211`（`mark_counting_basis` 只看「有没有分组」，
  写 `counting_basis` 在 `:208`）
- `backend/app/services/alignment.py:102-112`（空词表分支写 `COUNTING_GROUPS_KEY`，但没标来源）
- `backend/app/services/anchors.py:257`（`count_hit_signals(hits, None)` → `return len(hit_signals)` 的旧口径兜底仍在）

**具体失败场景**
1. 部署到一台没跑过 `seed/seed_vocabulary.sql` 的机器；
2. 词表为空 → `alignment.py` 的 `else` 分支写派生细项的 `counting_groups`；
3. 判定照常跑，**分数 65.68 / 良好**；同一份简历在跑过 seed 的机器上是 **57.87 / 一般** ——
   **用户看到的分数取决于这台机器有没有 seed 过词表**（终审点名的症状，**没修**）；
4. 排障的人打开轨迹看到 `counting_basis: "vocab_groups"` ——
   **这是假的**，那次根本没用词表细项，用的是要求原文派生的短语；
5. `counting_basis` 唯一能读出 `legacy_flat_count` 的场景是**从没对齐过的要求**，
   而那种情况 `search_trace` 里**只有这一个键** → 前端白名单一个都不匹配 → **面板整个不出现**，
   **页面上完全看不出这条是按旧口径数的**。

**建议改法**
- `anchors.py` 加第三个口径值 `COUNTING_BASIS_DERIVED = "derived_groups"`，
  或在 `counting_groups` 里加 `"source": "vocab" | "derived"`；
  `alignment.py` 的空词表分支写 `derived_groups`（或 `source=derived`）；
- 交付文档补一句「seed 与不 seed 的分数本来就不一样（当前 57.87 / 一般 vs 65.68 / 良好），
  **这不是 bug**，是「细项从哪来」不同」。

### 3.3 【Important I-1(b) 半修】两条分支的细项**不是同一批**，「口径只有一份」打了折扣

**位置**
- `backend/app/services/alignment.py:141-174`（`_counting_groups_of`：细项 = 词表 `required_signals`）
- `backend/app/services/alignment.py:177-218`（`_fallback_counting_groups`：细项 = 要求原文派生短语）
- `backend/app/services/alignment.py:191`（「两条分支的差别**只应该有**『命中集合从哪来』这一个」—— 祈使句，读者会当成已做到）
- `backend/app/services/model_judging.py:865-874`（「口径只有一份」）
- `backend/app/services/anchors.py:220`（`COUNTING_BASIS_VOCAB` 的注释「按词表分组数」）

**具体失败场景**
1. 一条门槛要求「具备三年以上互联网后端开发经验」；
2. 简历写「负责接口开发与服务端实现」（命中词表标签的细项，但没写「三年以上」）；
3. 该要求**挂靠到了词表** → 细项 = `['接口开发','服务端实现','性能优化']` → n=1 → **部分满足/2**；
4. 同一条要求**在另一台机器上挂靠不上**（词表内容不同）→ 细项 = `['具备三年以上互联网后端开发经验']` → n=2 → **满足/4**；
5. **同一条要求、同一段证据、同一份简历，档位差一档** ——
   而「走哪条分支」取决于**词表内容**（§2.8 已量过 6/21 条挂靠会变）→ **词表一改，分数跟着变**。

**建议改法**
- 代码注释与提交说明里的「口径只有一份」统一改成
  「**计数规则只有一份；命中的细项批次各有来源，同一条要求走不同分支会差一档**」；
- 交付文档补一节「未对齐分支偏松」，把 57.87 vs 65.68 的实测差写进去；
- **要不要让未对齐分支也用词表细项 / 或让未对齐要求不进分子** —— 这是一条**口径决策，
  必须由控制器拍**，不在收尾前自己定。

### 3.4 【Minor M-A】`judging.py:15` 的 docstring 与 PRD 新 s=1 行不一致

**位置**：`backend/app/services/judging.py:15`

**具体失败场景**：读代码的人（下一个改判定的人）按 docstring 的
「命中信号 ≤1 且无近期接触证据」去理解 s=1，
**不知道「命中 0 项」现在也落 s=1**（PRD 已改，`anchors.py:399` 也已改对，
`anchors.py:435` 的注释也写对了）→ 以为 s=1 只在「有命中但没近期」时出现，
**在「命中 0 项」这个新情形上判断错**。
（`anchors.py:399` 的表已经是对的：**只有 `judging.py` 这一份 docstring 没跟。**）

**建议改法**：把 `judging.py:15` 改成
`| 1 | 命中信号=0（检索范围内有候选证据，但一条都没算数）；或命中信号=1 且无近期接触证据；或全部证据来自 5 年前；或角色=旁观且无主导/参与动作证据 |`
（与 PRD `:249` 逐字一致）。

### 3.5 【Minor M-B】旧口径兜底在页面上完全看不见

**位置**：`backend/app/services/anchors.py:257`（`count_hit_signals(hits, None)` → `len(hit_signals)`）、
`frontend/src/components/searchTrace.ts:22-30`（`TRACE_SCALAR_FIELDS`）

**具体失败场景**：一条老数据 / 从没对齐过的要求走旧口径 → `search_trace` 只有
`{'counting_basis': 'legacy_flat_count'}` → 前端 `buildTraceView` 白名单里
**一个字段都不匹配** → `hasTraceContent` 返回 false → **折叠面板整个不出现** →
用户与排障的人**在页面上完全看不出这条是按旧口径数的**（库里查得到，页面上查不到）。

**建议改法**：把 `counting_basis` 加进 `TRACE_SCALAR_FIELDS`（配一个中文标签
「计数口径」），或把旧口径这件事写进 `notes`（`notes` **已经在白名单里**）。

### 3.6 【Minor M-C】「47.0 → 31.8 秒」的归因不可证；「采样范围内 4 条逐位相同」这句是错的

**位置**：`.superpowers/sdd/final-fix-report.md` §4.2、`docs/V3.1-交付状态.md:556-564`

**具体失败场景**：交付文档/修复波报告把 15.2 秒写成「并行化省出来的」，
读者据此认为「只要再并行一点就能更快」→
下一轮把并发度从 2 提到 4，**而那 15.2 秒里有多少是模型波动根本不知道** →
调参没有依据。另外「采样范围内的 4 条两次逐位相同」这句**被证伪**（R07 的
`sampling_fallback_error` 不同），读者会以为「并行只改调度」在实测里也被验证过。

**建议改法**：改成
「采样轮并行化已实现（并发度封顶 2）；桩模型下并行化本身省 33%；
实测两次 47.0 / 31.8 秒，**但两次模型输出不同（21 条里 8 条有差异，
采样范围内 R07 的 `sampling_fallback_error` 也不同），时间差不能全部归因于并行化**」。

### 3.7 【Minor M-D】`counting_basis` 只有两值，分辨不出「真词表细项」与「派生细项」

**位置**：`backend/app/services/anchors.py:208`（`trace[COUNTING_BASIS_KEY] = ...`）

**具体失败场景**：见 §3.2 第 4 步。**这是 I-1(a) 半修的技术根因，单独列一条便于跟踪。**

**建议改法**：同 §3.2。

### 3.8 【Minor M-E】PRD 澄清 ② 在纯计算路径没实现（两条路径「检索范围」不同）

**位置**：`backend/app/services/judging.py:289`（`matched = match_evidence(requirement, evidences)` ——
**只有严格命中**）vs `backend/app/services/model_judging.py:909`（`elif candidates.all:` ——
**严格 ∪ 相似召回**）

**具体失败场景**：
1. 要求 `capability=None`、`text='熟悉 Kubernetes 容器编排与集群运维'`；
2. 简历证据 `'负责容器编排平台的搭建与运维'`；
3. 严格匹配 `strict=[]`（信号全集是词表的 required_signals，简历里一个字都没有），
   相似召回 `similar=['E01']`（要求原文与证据有字面重叠）；
4. **模型路径**：`candidates.all` 非空 → 按 PRD 澄清 ② 应落 **部分满足 / s=1**；
5. **纯计算路径**：`match_evidence` 为空 → `_unproven_outcome` → **简历未证明 / None**；
6. **同一条要求、同一段证据，两条路径的状态不同**。
   而纯计算路径是**模型失败时的兜底**（`analysis.py:461`），
   **兜底路径给的状态与主路径不同 → 用户看到的报告取决于模型调没调通**。

**建议改法**（下一轮，**不在收尾前动**）：
纯计算路径的「检索范围」要与模型路径对齐 —— 要么纯计算路径也算相似召回
（只用于判断「有没有候选证据」，不用于计数），要么在 PRD 里写明
「未证明的边界在纯计算路径上按严格命中算」。
**注意**：这条会动纯计算路径的分数基线 → 与 §2.8 的错挂整改耦合，**要一起排**。

### 3.9 【Minor M-F】「简历未证明」的项没有 `counting_basis`，那 8 条同样没留痕

**位置**
- `backend/app/services/anchors.py:208`（`mark_counting_basis` **只在 `compute_anchors` 里调**）
- `backend/app/services/judging.py`（`_unproven_outcome` 分支**不走 `compute_anchors`**）

**具体失败场景**
1. 一条要求在简历里找不到任何候选证据 → 落「简历未证明」；
2. 它的 `search_trace` 里**有** `counting_groups`（对齐层写的），
   但**没有** `counting_basis` —— 因为判定层在未证明分支**提前返回，没走到 `compute_anchors`**；
3. 我实测这份快照的 21 条里，**R03 / R04 / R16 / R17 / R18 / R19 / R20 / R21 共 8 条**全是这个样子
   —— **恰好是全部「简历未证明」的项**；
4. 后果：这 8 条**没有任何一条记下「本次按哪套口径数」**，
   而它们**恰恰是「旧口径兜底最可能命中」的那批**
   （未证明 = 没算数，但命中过没有？轨迹里查不到）。

**建议改法**
- `judging.py` 的未证明分支也调一次 `mark_counting_basis(requirement, groups)`
  （函数已经在 `anchors.py`，直接用）；
- 或者在 `alignment.py` 写 `counting_groups` 的**同一处**顺手写 `counting_basis`
  —— 分组来源在那一层是已知的，**留痕应该跟分组写在同一个地方**。

---

## 4. 变异复现原文

**纪律**：缺陷代码改回去 → 跑针对性测试 → **立刻恢复** → `git status --short` 确认干净。
共 6 处，每处都贴**红色原文**。全部跑完工作树干净。

### 4.1 I-1(a)：空词表分支不写 `search_trace`（`alignment.py`）

**变异**：把 `alignment.py` 空词表分支的 `r.search_trace = {...}` 换成 `pass`（修复前的样子）。

```
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_empty_index_writes_the_counting_groups
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_empty_index_keeps_the_new_counting_rule
FAILED tests/test_counting_alignment.py::TestEmptyVocabularyStillCarriesTheGroups::test_the_vocabulary_counting_is_recorded_too
3 failed, 10 passed, 1 warning in 3.38s
```

其中一条的断言原文：

```
    def test_the_vocabulary_counting_is_recorded_too(self):
        """走了新口径时也要记一笔 —— 轨迹里能看出「这次按哪套数」。"""
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发")
        align_requirements([req], None)
        out = judge_requirement(req, [_ev("使用 Java 开发订单系统")])
>       assert out.search_trace.get(_BASIS_KEY) == _BASIS_VOCAB
E       AssertionError: assert 'legacy_flat_count' == 'vocab_groups'
E
E         - vocab_groups
E         + legacy_flat_count

tests/test_counting_alignment.py:125: AssertionError
```

### 4.2 I-2：门槛「未提及」重新进入 J（`scoring.py`）

**变异**：`judged_idx` 退回只看 `state`。

```
FAILED tests/test_scoring.py::TestAggregate::test_unmentioned_gate_with_a_satisfied_state_does_not_enter_the_numerator
1 failed, 39 passed in 0.45s
```

断言原文：

```
>       assert "R02" not in res.judged_codes
E       AssertionError: assert 'R02' not in ['R01', 'R02']
E        +  where ['R01', 'R02'] = AggregateResult(score=91.66666666666667, coverage=1.0, band=None, coverage_insufficient=False, gate_conclusion='未提及', gate_counts={'通过': 0, '不通过': 0, '未提及': 1}, must_weight_ratio=0.3333333333333333, judged_codes=['R01', 'R02']).judged_codes

tests/test_scoring.py:263: AssertionError
```

### 4.3 I-4：把落库校验器整个摘掉（`persistence.py`）

**变异**：`persistence.py:291-301` 的 `try: validate_state_score(...) except ValueError: ...` 整段删掉。

```
FAILED tests/test_persistence_state_score.py::TestStateScoreIsCheckedOnPersist::test_a_mismatched_judgement_is_degraded_not_written_as_is
FAILED tests/test_persistence_state_score.py::TestStateScoreIsCheckedOnPersist::test_the_degradation_leaves_a_trace
2 failed, 2 passed, 6 warnings in 5.52s
```

断言原文：

```
    def test_the_degradation_leaves_a_trace(self, db):
        """降级要**留痕** —— 否则事后没人知道这一条被改过。"""
        result = _result("满足", 2)

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(Judgement).all()[0]
        trace = row.search_trace or {}
>       assert "state_score_degraded" in trace, trace
E       AssertionError: {'hits_basis': '命中 1 项'}
E       assert 'state_score_degraded' in {'hits_basis': '命中 1 项'}

tests/test_persistence_state_score.py:125: AssertionError
```

### 4.4 I-5 与 I-3：文案方向与整套替换（`judging.py` + `analysis.py`）

**变异 4a（I-5）**：把 `judging.py` 的 `if hit_count == 0:` 那一支并回 `if hit_count <= 1:`（修复前的样子）。

```
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_reason_does_not_say_only_zero_signals
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_unproven_and_partial_share_one_sentence
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_accepted_and_rejected_are_not_mixed_up
FAILED tests/test_judging.py::TestZeroHitsButRetrievedEvidence::test_the_two_paths_still_share_one_sentence
FAILED tests/test_judging.py::TestPurePathZeroHitsCopy::test_the_reason_says_the_evidence_was_found_but_did_not_count
5 failed, 69 passed, 1 warning in 3.39s
```

断言原文：

```
>       assert "只命中 0 项信号" not in out.reason
E       AssertionError: assert '只命中 0 项信号' not in '有相关经历，但只命中 0 项信号，证据不足'
E
E         '只命中 0 项信号' is contained here:
E           有相关经历，但只命中 0 项信号，证据不足

tests/test_judging.py:563: AssertionError
```

**变异 4b（I-3）**：把 `analysis.py` 的 `_adopt_sampled_outcome(j, chosen)` 换成
「只换分数与状态」（修复前的样子）。

```
FAILED tests/test_pipeline.py::TestSampledMedianAdoption::test_the_whole_landing_follows_the_median
1 failed, 91 passed, 1 warning in 5.81s
```

断言原文：

```
            assert j.score == 1
            assert j.state == "部分满足"
            # **文案必须跟着换** —— 否则是「部分满足 1 分」配满足档的文案
>           assert "都不足以证明本条要求" in j.reason, j.reason
E           AssertionError: 模型推理：桩模型：采纳 E01，逐条核对了候选证据
E             有明确证据支持：主导且有量化成果，命中 5 项信号
E           assert '都不足以证明本条要求' in '模型推理：桩模型：采纳 E01，逐条核对了候选证据\n有明确证据支持：主导且有量化成果，命中 5 项信号'
E            +  where '模型推理：桩模型：采纳 E01，逐条核对了候选证据\n有明确证据支持：主...: 5, 'agreed': True, 'verdict_discrepancy': None, 'judging_prompt_version': 'v5', 'pure_hit_count': 5}, conflict=False).reason

tests/test_pipeline.py:545: AssertionError
```

### 4.5 I-1(b)：破坏两条分支的同构（`alignment.py`）

**变异**：`_fallback_counting_groups` 退回修复前的样子 ——
门槛信号重新算细项、能力名重新算细项、身份组清空。

```
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_capability_goes_to_identity_not_to_aspects
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_gate_signals_are_not_aspects
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_two_branches_count_the_same_hit_set_the_same_way[hits2]
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_the_two_branches_count_the_same_hit_set_the_same_way[hits3]
FAILED tests/test_counting_alignment.py::TestBothBranchesCountTheSameWay::test_a_gate_signal_alone_counts_zero_in_both_branches
5 failed, 8 passed, 1 warning in 3.36s
```

断言原文：

```
    def test_a_gate_signal_alone_counts_zero_in_both_branches(self):
        """只命中门槛信号 → 两边都是 0 项（门槛信号不算证据细项）。"""
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert count_hit_signals([self.GATE_SIGNAL], aligned) == 0
>       assert count_hit_signals([self.GATE_SIGNAL], unaligned) == 0
E       AssertionError: assert 1 == 0
E        +  where 1 = count_hit_signals(['三年以上互联网后端开发经验'], {'aspects': ['三年以上互联网后端开发经验', '后端开发'], 'identity': []})

tests/test_counting_alignment.py:229: AssertionError
```

### 4.6 I-6：前端白名单放行模型原文（`searchTrace.ts`）

**变异**：把 `'model_reasoning_raw'` 加进 `TRACE_SCALAR_FIELDS`。

```
 ❯ tests/components/searchTrace.spec.ts (7 tests | 1 failed) 50ms
     × **模型原文一个字都不许出现在页面上** 10ms

 FAIL  tests/components/searchTrace.spec.ts > 检索范围面板的渲染 > **模型原文一个字都不许出现在页面上**
AssertionError: expected '检索范围检索词Java 后端开发限定岗位族后端开发同族标签数12全表标签数…' not to contain '模型原文'

Expected: "模型原文"
Received: "检索范围检索词Java 后端开发限定岗位族后端开发同族标签数12全表标签数340是否回退全表否model_reasoning_raw**模型原文，含禁词**同义词命中 1 个候选标签（1）Java字面命中「Java」 同义词命中 1 个"

 ❯ tests/components/searchTrace.spec.ts:139:22
    137|     })
    138|     const text = wrapper.text()
    139|     expect(text).not.toContain('模型原文')
       |                      ^
```

全量前端：**`Test Files  2 failed | 5 passed (7)` / `Tests  3 failed | 51 passed (54)`** ——
报告页的守卫（`Report.spec.ts`）也红了：

```
 FAIL  tests/views/analysis/Report.spec.ts > 报告页检索范围 > 检索范围面板里不许出现模型原文
AssertionError: expected '69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0未提…' not to contain '这段模型原文不许出现在报告里'

Expected: "这段模型原文不许出现在报告里"
Received: "69.0 良好证据覆盖 86%可投硬性条件通过 3不通过 0未提及 0未提及本科学历简历中未找到相关描述检索范围检索词Scala 函数式限定岗位族后端开发同族标签数12全表标签数340是否回退全表否model_reasoning_raw这段模型原文不许出现在报告里同义词命中 1 个候选标签（1）Scala字面命中「Scala」 同义词命中 1 个 证据矩阵满足熟悉 Java 后端开发核心权重 30%4 分有明确证据支持检索范围检索词Scala 函数式限定岗位族后端开发同族标签数12全表标签数340是否回退全表否model_reasoning_raw这段模型原文不许出现在报告里同义词命中 1 个候选标签（1）Scala字面命中「Scala」 同义词命中 1 个 未找到对应原文 有异议 亮点这几条是你简历里最有力的部分，改简历时别删。5 分熟悉 Java 后端开发「使用 Java 开发订单系统」取消提交"

 ❯ tests/views/analysis/Report.spec.ts:498:22
    496|     const text = wrapper.text()
    497|
    498|     expect(text).not.toContain('这段模型原文不许出现在报告里')
       |                      ^
```

### 4.7 恢复确认

6 处变异全部 `git checkout --` 恢复，最后：

```
$ git status --short
（空 —— 工作树干净）
```

### 4.8 我**跑不出来**红的两处（如实记）

| 变异 | 结果 | 为什么 |
|---|---|---|
| I-1(a) 把 `counting_basis` 的兜底改成永远 `vocab_groups` | **没有测试红** | 现有用例只断言「走了新口径时记 `vocab_groups`」，**没有一条断言「派生细项不能读作 `vocab_groups`」** —— 这就是 M-D 能活下来的原因 |
| I-1(b) 把 `_fallback_counting_groups` 的细项来源从「要求原文派生」改成「词表细项」 | **没有测试红** | 现有用例只钉**规则**（门槛信号不算细项、能力名归身份），**没钉「来源相同」** —— 因为它们本来就不同，这是 M-D / I-1(b) 半修的根因 |

**⇒ 结论**：I-1(a) 与 I-1(b) 的现有守卫**钉住了规则，没钉住来源**。
「口径只有一份」这句话在**测试层面**也没有被守住。

---

## 5. 交付文档数字的逐条溯源

对象：`docs/V3.1-交付状态.md`（本波改过）+ `.superpowers/sdd/final-fix-report.md`。

| 数字 | 出现在 | 溯源结果 |
|---|---|---|
| **649**（后端通过） | `:521`、`:671`、`:679`、`:681`、`:693` | ✅ **我自己跑的**：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q` → `649 passed, 6 warnings in 10.70s`。文档 `:679` 说「6 条 warning 全是…」—— **一致** |
| **54**（前端通过） | `:521`、`:672` | ✅ **我自己跑的**：`cd frontend && npx vitest run` → `Test Files 7 passed (7) / Tests 54 passed (54)` |
| **47.0 秒** | `:502`、`:556` | ✅ 溯到 `D:/tmp/aijm14/model_serial.json` 的 `meter.elapsed_seconds=47.05` / `elapsed_seconds=47.05`（串行对照那次）。⚠️ 见 M-C：**不能归因给并行化** |
| **31.8 秒** | `:502`、`:557`、`:571` | ✅ 溯到 `model_parallel.json` 的 `elapsed_seconds=31.8`。⚠️ 同上 |
| **146.5 秒**（端到端） | `:273`、`:366`、`:378`、`:500`、`:570` | ✅ 溯到 Task 11a 那次实测（`task-11a-report.md`），**本波没有重跑**（模型路径额度用完）。文档 `:570` 明说「未复用快照」✅ |
| **57.87 / 57.871064467766125** | `:271`、`:294`、`:315`、`:334`、`:378`、`:388`、`:555`、`:564` | ✅ **我自己跑了纯计算路径**：`D:/tmp/fr2/probe_seed_vs_empty.py` → `分数 = 57.871064467766125  覆盖度 = 0.6400274160383824  档位 = 一般`。**与文档逐位相同** ✅ |
| **0.6400274160383824 / 0.6400** | `:271`、`:287`、`:315`、`:379`、`:555`-`:557` | ✅ 同上，**逐位相同** |
| **22.49 / 22.494110087813237** | `:556` | ✅ 溯到 `model_serial.json` 的 `score` |
| **33.10 / 33.09595202398801** | `:557` | ✅ 溯到 `model_parallel.json` 的 `score` |
| **29 次调用** | `:273`、`:556`、`:557` | ✅ 两次的 `meter.calls` 都是 29 |
| **33.87**（模型路径 Task 12 那次） | `:27`、`:271`、`:287`、`:317`、`:378`、`:473` | ✅ 溯到 Task 12 报告。⚠️ **与本波实测的 22.49 / 33.10 不是同一次** —— 文档 `:556`-`:557` 记的是本波两次，`:378` 记的是 Task 12 那次，**两个地方都有，但读者容易串**（**不构成错误，属表述可读性**） |
| **43 次调用** | `:273`、`:358` | ✅ 溯到 Task 11a 全流程那次 |
| **42.9 秒** | `:273`、`:383` | ✅ Task 12 那次复用快照的判定阶段 |
| **65.68 / 65.6832298136646** | `:271`、`:388`、`:401`、`:409` | ✅ **溯源正确 —— 但含义与交付文档写的不同，见下方专门说明**。我实测：**有词表 + 旧计数口径**（`count_hit_signals(hits, None)`）跑出 **65.6832298136646**，与文档的 65.68 **逐位相同**。文档 `:388` 写「纯计算路径的分数从 65.68 降到 57.87，原因是命中计数口径换成 PRD 的 `required_signals`」—— **这句话是对的**（我复现了：旧口径 65.68 / 新口径 57.87，命中信号合计 40 → 25，R15 唯一变状态）。⚠️ **但另有一层**：我实测「**空词表**（派生细项）」也跑出 **65.6832298136646** —— **与旧口径同一个数，但逐条状态不同**（R05/R06 各降一档、R08 升一档，权重相同 → 加权贡献**精确抵消**为 0）。⇒ **同一个 65.68 有两个来源**：① 有词表 + 旧计数口径；② 空词表 + 派生细项。**交付文档只写了 ①**。读者会以为「65.68 = 有词表时的旧基线」，**而 ② 才是「这台机器没 seed」时的数**。**这一处要补**（M-D / §3.2） |
| **16.2 分**（极差） | `:509` | ⚠️ **溯源到 Task 12 那次**（`task-12-report.md:320`「稳定性（3 次采样极差）50.1 分 → **16.2 分**」）。**本波两次实测的极差是 35.4（串行）与 17.0（并行）** —— `model_serial.json` / `model_parallel.json` 的 `notes` 里明写着「3 次采样的分数极差 35.4 分，超过 8 分阈值，判定为低稳定」/「17.0 分」。**`:509` 那一行紧跟在 I-7 的本波实测段落后面，读者会当成本波的数** ⚠️ **要改**（本波是 35.4 / 17.0，**都比 16.2 差**） |
| **51.6 分**（极差） | `:371` | ✅ 溯到 Task 11a 那次（模型路径未修好时） |
| **命中信号合计 26** | `:380`、`:472` | ⚠️ **溯源正确，但已过时** —— 交付文档写的是 Task 12 修复后的 **26**。**我实测当前代码是 25**。差在哪：我把 `count_hit_signals` 换回修复前的实现（逐字相等、不归一化）跑了一遍 → **26**，与文档一致 ⇒ **26 是「修复前的计数函数」下的数**，**本波把计数改成归一化 + 去重后少算 1 个**。分数不受影响（57.87 逐位相同，命中数不进 S 的分子）⇒ **分数基线没动，但这个统计数变了**。**文档要更新**（26 → 25），否则读者拿 26 对不上 |
| **命中信号合计 40**（修复前） | `:380` | ✅ 我实测「有词表 + 旧口径」= **40**，与文档一致 |
| **命中信号合计 15**（模型） | `:380`、`:472` | ✅ 溯到 Task 12 报告（模型 11 → 15） |

### 5.1 我实跑复现的数字

| 指标 | 我的实测 | 文档 | 一致？ |
|---|---|---|---|
| 纯计算路径 分数 | 57.871064467766125 | 57.871064467766125 | ✅ 逐位 |
| 纯计算路径 覆盖度 | 0.6400274160383824 | 0.6400274160383824 | ✅ 逐位 |
| 纯计算路径 档位 | 一般 | 一般 | ✅ |
| 后端测试 | 649 passed | 649 | ✅ |
| 前端测试 | 54 passed（7 files） | 54（7 个文件） | ✅ |
| 并行化机制收益（桩模型） | 串行 3.61s → 并行 2.41s，**省 33%**，中位数逐位相同 | 文档写 −32%（15.2s / 47.0s） | ⚠️ **比例对得上**（33% vs 32%）—— 这是并行化有效的**独立旁证**，但仍不能证明那 15.2 秒全是并行化省的 |

### 5.2 其他数字

| 数字 | 溯源 |
|---|---|
| **19 项**（word 文档数量） | `docs/V3.1-测试用例.md` 一致 |
| 57.87 ↔ 33.87 的差 | `:473`「分数 57.87 vs 33.87」—— **两个都是历史数**，不是本波对照 ✅ |

### 5.3 三句必须出现的话 —— **全都在**

| 必须出现的话 | 在哪 | 原文 |
|---|---|---|
| 「57.87 不是有意义的基线」 | `docs/V3.1-交付状态.md:271` | 「⚠️ **57.87 系错挂未修时的数，不是基线**（终审 M-3）—— 基线待 §2.8 错挂整改后重测；**在这句话加上之前，不要在任何对外材料里引用 57.87**」 ✅ |
| 「90 秒未达成」 | `docs/V3.1-交付状态.md:500`、`:504`、`:568` | 「3. **端到端 146.5 秒超了 90 秒的目标**」/「⚠️ **90 秒目标仍未达成**」/「1. **端到端 90 秒目标 —— 仍未达成，本轮不实现「端到端截止」**」 ✅ |
| 「降级阶梯 ① 是死代码」 | `docs/V3.1-交付状态.md:578` | 「2. **降级阶梯第 ① 步在生产里是死代码** —— `api/v1/analysis.py:379` 调 `run_analysis` 时**永远传 `band_enabled=False`**」 ✅ |

### 5.4 交付文档的其他核对

| 项 | 结果 |
|---|---|
| PRD 五处澄清是否与代码一致 | ⚠️ **4 处一致，1 处不一致**（PRD 澄清 ② 的「检索范围」定义在纯计算路径没实现 → M-E） |
| 「命中信号合计 26（纯计算）」 | ⚠️ **溯源正确但已过时** —— 本波计数改成归一化 + 去重后实测是 **25**（分数基线未变，57.87 逐位相同）。**文档要改** |
| 交付文档有没有说「本波实测的极差」 | ⚠️ **没有** —— `:509` 还写着 Task 12 那次的 16.2 分；本波两次实测是 **35.4 / 17.0**，**都比 16.2 差**。**文档要改** |
| 「超时按失败处理并允许重试」服务端未实现 | ✅ `:504`、`:574-577` 都记了 |
| 「57.87 在对外材料里不要引用」这条禁令本身 | ✅ 记着；但**文档自己在 `:555` 的表里引用了它** —— 这是**内部文档**，不算违反 |
| 未对齐分支偏松 | ✅ `:589` 记了 |
| 台账 #14 / #4 / #5 / #12 | ✅ `:601` 及台账表里都记了 |
| 「口径只有一份」 | ⚠️ `:308`、`:457` 仍这么写 —— **要按 I-1(b) 改** |

---

## 6. 收尾建议

### 6.1 这一枝现在能不能签收？

**不能。** 差三处：

| # | 改什么 | 改哪几个文件 | 工作量 |
|---|---|---|---|
| **1** | **I-4 降级后把 `reason`/`missing` 一起改成未证明文案**，并让降级痕迹进前端白名单 | `backend/app/services/analysis.py`、`backend/app/services/persistence.py`、`frontend/src/components/searchTrace.ts` | **半天 + 两条守卫测试** |
| **2** | **`counting_basis` 增加第三值**（`derived_groups`），空词表分支写它；**未证明分支也留痕** | `backend/app/services/anchors.py`、`backend/app/services/alignment.py`、`backend/app/services/judging.py` | **两小时 + 两条断言** |
| **3** | **「口径只有一份」改成实话**（计数规则一份 / 细项批次各有来源），并把 57.87 vs 65.68 写进交付文档 | `backend/app/services/alignment.py`（注释）、`backend/app/services/model_judging.py`（注释）、`backend/app/services/anchors.py`（注释）、`docs/V3.1-交付状态.md` | **一小时** |

**顺带（顺手做，五个分钟）**：
- `judging.py:15` 的 docstring 与 PRD `:249` 对齐（M-A）；
- 交付文档 `:509` 的「极差 16.2 分」改成 **35.4 / 17.0**（本波两次实测；**都比 16.2 差**）；
- 交付文档 `:380`、`:472` 的「命中信号合计 26」改成 **25**（本波把计数改成归一化 + 去重后少算 1 个；
  **分数基线没动**，57.87 逐位相同）；
- 交付文档 `:556` 附近把 47.0 / 31.8 的归因改成「不能全部归因于并行化」（M-C）。

### 6.2 改完之后呢？

**改完这三处（外加 §6.1 的「顺带」五处文档数字修正），这一枝可以签收。** 理由：

- **判定内核（锚定表 + 计数规则 + 降级 + 禁词 + 三态门槛）已经钉住** ——
  7 条 Important 里 5 条完全修对，2 条半修且半修的部分已定位到具体行号与具体改法；
- **守卫测试是有牙齿的** —— 我用 6 处变异全部打出红（§4），
  唯二打不出红的恰好就是 I-1(a)/I-1(b) 的**来源**维度（§4.8），
  而那正是上面第 2、3 项要补的断言位置；
- **数字全部溯源通过**，三句必须出现的话都在；
- **没做的三件（90 秒目标、超时重试、阶梯 ①）如实记着**，符合「没做要记」的要求。

### 6.3 下一轮（V3.2）该排的

按优先级：

1. **端到端 90 秒 + 超时按失败处理并允许重试**（PRD 明写，至今没有服务端实现）；
2. **未对齐分支的口径决策**（I-1(b) 的根）—— **必须控制器拍**；
3. **PRD 澄清 ② 在纯计算路径的对齐**（M-E）—— 会动纯计算路径的分数基线，与 §2.8 错挂整改耦合，**一起排**；
4. **降级阶梯 ① 的死代码** —— 删掉，还是把 API 的 `band_enabled` 接上；
5. **词表内容活**（`required_signals` 串味普查）—— 已在 `.superpowers/sdd/vocab-contamination-scan.md` 有清单；
6. `judge_gate` 的两套匹配规则（台账 #14）。

### 6.4 一条给控制器的话

**这一枝的判定内核可以签字了，但不能收尾。**
剩下三处改动**都不动判定语义**（第 1 项只是把降级时的文案改对，
第 2、3 项只是把**已经存在的差异**如实记出来），**风险极低**。
真正的口径决策（未对齐分支松紧）**不该由修复波自己拍** —— 我建议
**这一枝先按上面三处改完签收，口径决策进 V3.2**。

---

## 7. 纪律

- **只读**：`backend/app/`、`backend/tests/`、`frontend/src/`、`frontend/tests/`、PRD 原文 —— **全程未改**。
  6 处变异复现全部**跑完立刻 `git checkout --` 恢复**，`git status --short` 全程干净（§4.7）。
- **零模型调用**：所有探针都是纯计算路径或桩函数；
  **模型路径一次都没跑**（`D:/tmp/aijm14/model_serial.json` / `model_parallel.json` 是**上一波**的产物，我只读）。
- **临时脚本**：`D:/tmp/fr2/`（本次新增 12 个）、`D:/tmp/fr/`、`D:/tmp/aijm14/`（只读复用）。
- **`.env` 的内容一个字都没有出现在本报告、终端输出或提交信息里。**
- **提交范围**：只有本文件（`.superpowers/sdd/final-fix-review-report.md`）。

### 探针清单（`D:/tmp/fr2/`）

| 文件 | 干什么 |
|---|---|
| `probe_i1_end_to_end.py` | **I-1(a)/I-1(b) 的定案探针**：空词表分支的痕迹一路跟到判定结果；两条分支的细项批次是不是同一批 |
| `probe_seed_vs_empty.py` | **seeded vs empty 词表跑同一份快照**，比分数 / 覆盖度 / 逐条状态 / `counting_basis` |
| `probe_legacy_trace_findable.py` | 旧口径兜底（`legacy_flat_count`）的痕迹落在哪、页面上看不看得见 |
| `probe_i2_effect.py` | 把快照的 21 条判定喂给「修复前 / 修复后」两套聚合口径，看 I-2 的真实效果 |
| `probe_i4_trace.py` / `probe_i4_trace2.py` | **N-1 的定案探针**：矛盾判定走完 `run_analysis` → `persist_analysis` → 查库，看 `reason`/`missing` 与降级痕迹 |
| `probe_parallel_benefit.py` | **I-7 的定案探针**：桩模型下串行 vs 并行的墙钟与中位数逐位性 |
| `probe_scope_diff.py` / `probe_scope_diff2.py` / `probe_scope_diff3.py` / `probe_prd_unproven_boundary.py` / `probe_prd_unproven_boundary2.py` | **M-E 的定案探针**：两条路径「检索范围」的差 |
| `probe_thread_safety.py` / `probe_sampling_notes_race.py` | 并行采样轮的共享状态读写（60 轮 / 50 轮，**没有发现竞争**） |
| `probe_i1.py` / `probe_i4.py` / `probe_i4b.py` | 复用上一波的探针 |
