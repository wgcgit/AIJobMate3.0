# Task 1 报告：抽出锚定表，命中信号改并集口径

**Status:** DONE_WITH_CONCERNS（实现完成，300 条测试全绿；有 1 处对 brief 的偏离，详见「与 brief 的偏离」）

---

## 一、实现内容

### 1. 新建 `backend/app/services/anchors.py`

把原先内联在 `judging.py` 里的锚定表计算整体搬出来，成为**唯一一份**锚定表实现：

- `ROLE_RANK` / `DEFAULT_ANCHOR_ORDER` —— 常量迁走
- `AcceptedEvidence` —— 带 `hit_signals` 的证据容器，`signal_count` 是**这条证据**命中的信号数
- `AnchorFacts` —— 锚定表的全部输入（命中信号、角色、时效、量化、规模）
- `select_best(accepted, anchor_order=None)` —— 按锚点顺序挑最优证据
- `compute_anchors(requirement, accepted, role)` —— 算锚点事实
- `apply_anchor_table(facts, required_signals_hit=2)` —— 落 (state, score)
- `scale_meets(requirement, evidences)` —— 从 `judging._scale_meets` 迁来

### 2. 修改 `backend/app/services/judging.py`

- `DEFAULT_ANCHOR_ORDER` 的定义删掉，改为 `from app.services.anchors import DEFAULT_ANCHOR_ORDER`。
  **保留这条 import**，`app/services/stability.py` 仍然从 `app.services.judging` 导入它，导入路径不变，`stability.py` 一行未改（已实测 `stability` 与 `judging` 拿到的是同一个 tuple）。
- `judge_requirement` 重写：内联的排序/统计/落档逻辑全部换成 `select_best` → `compute_anchors` → `apply_anchor_table` 三步；「简历未证明」分支抽成 `_unproven_outcome`。
- `_build_reason` 签名精简为 `(state, score, role, hit_count)` —— 删掉 `best` / `has_quant` / `scale_ok` 三个**在函数体里根本没被用到**的参数。
- 新增 `compose_reason(state, score, role, hit_count, model_reasoning="", rejected_count=0)` —— 公开函数，纯计算路径与（将来的）模型路径共用；模型路径把 `model_reasoning` 拼在锚定表摘要前面。
- `_build_missing` → **`build_missing`**（公开）。跨模块 import 一个下划线开头的私有名不合适，且 linter 会报。
- `_scale_meets` 删除（迁到 `anchors.scale_meets`）；**`_scale_meets_any` 保留**（`judge_gate` 在用）。

### 3. 修改 `backend/tests/test_judging.py`

在 `class TestMatching` 之后加 `class TestUnionSignalCount`，两条回归断言把并集口径钉死。

### 4. 新建 `backend/tests/test_anchors.py`

18 条，逐档锁住锚定表：`TestUnionSignalCount`（3）+ `TestApplyAnchorTable`（12）+ `TestSelectBest`（3）。

---

## 二、口径变更：并集 vs 最大值

`hit_signal_count` 从「各证据命中数的**最大值**」改成「所有被采纳证据命中信号的**并集大小**」。

理由：一条证据命中信号 A、另一条命中信号 B，这是「命中了 **2** 项信号」。取最大值会算成 1，把满足判成部分满足 —— 白扣一档。

实现位置：`anchors.compute_anchors` 里逐条 `accepted` 收集 `hit_signals`，去重保序。

**兼容性核实**：现有断言里只有 `test_cited_ev_capped_at_five` 用了多条证据（8 条同 quote，每条命中 Java + Spring = 2 项），最大口径与并集口径都算 2，**不改动任何既有断言**。所以补了两条专门的回归断言。

---

## 三、测试与 TDD 证据

### RED（实现前）

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_anchors.py -q
tests\test_anchors.py:17: in <module>
    from app.services.anchors import (  # noqa: E402
E   ModuleNotFoundError: No module named 'app.services.anchors'
1 error in 2.08s
```

**为什么这个失败是预期的**：测试文件先写好，`anchors.py` 还不存在，导入必然失败 —— 这正是「模块尚未创建」的正确红灯。

### GREEN（实现后）

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_anchors.py -q
..................                                                       [100%]
18 passed, 1 warning in 12.16s
```

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py tests/test_anchors.py -q
........................................................                 [100%]
56 passed, 1 warning in 21.05s
```

### 全量

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
300 passed, 1 warning in 28.46s
```

**300 = 基线 280 + test_anchors.py 18 条 + test_judging.py 2 条**，与 brief 预期一致。

测试输出干净：唯一的 warning 是环境自带的 `pytest_asyncio` 弃用提示与 `pydantic` 的 `PydanticDeprecatedSince20`，改动前后完全相同，不是本次引入的。

---

## 四、与 brief 的偏离（一处，已核实是 brief 自身的矛盾）

**brief 的 Step 7 断言 `assert out.score == 5` 与 brief 自己的五档锚定表冲突。**

brief 的 `apply_anchor_table` 写得很清楚：

> | 5 | 主导 + 命中≥2 + 近3年 + **有量化或规模达标** |

而 brief 给的 fixture 里两条证据都没有 `result_quant`，`rubric` 也是空的（无 `min_scale`），`scale` 也是 `None` —— 三个通向 s=5 的条件一个都不满足。实测结果是 `("满足", 4)`：

```
$ .venv/Scripts/python.exe -c "...judge_requirement(req,[a,b])..."
count 2 state 满足 score 4
```

s=4 才是符合 brief 自己那张表的结果（主导 + 命中 2 项 + 近 3 年，但无量化/规模不达标）。

**处理方式**：没有把断言改成 4（那会削弱断言强度），而是**给 fixture 补上 `quant`** —— 让证据真正满足 brief 表格里的 s=5 条件。这样断言 `score == 5` 保持原样、逐字未改，且测试真正验证的是「并集口径把命中数从 1 提到 2，从而满足/5 分」这条主线。docstring 里补了一行说明为什么带量化。

**没有为了迁就实现去改任何一条既有断言** —— `test_judging.py` 原有 38 条断言全部未动。

---

## 五、变更文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/services/anchors.py` | 新建 | 五档锚定表的唯一实现（~250 行） |
| `backend/tests/test_anchors.py` | 新建 | 18 条锚定表断言 |
| `backend/app/services/judging.py` | 修改 | `DEFAULT_ANCHOR_ORDER` 迁走、`judge_requirement` 重写、`_scale_meets` 迁走、`_build_reason` 精简、新增 `compose_reason`、`_build_missing` → `build_missing` |
| `backend/tests/test_judging.py` | 修改 | 新增 `TestUnionSignalCount`（2 条） |

**提交**：`a03637d refactor(判定): 抽出五档锚定表，命中信号数改并集口径`（commit message 用 brief 给的原文）

仓库里还有一批与本任务无关的改动（`.gitignore`、`frontend/e2e/`、`backend/exp/` 等，是别的任务留下的），**没有**被 add 进这次提交。

---

## 六、自查发现（已修）

1. **`_numeric_values` 被误删** —— 第一次改 `judging.py` 时，删除 `_scale_meets` 的 Edit 把相邻的 `_NUM` / `_numeric_values` 一起吞了（`_scale_meets_any` 还在用它）。自查 diff 时发现，已补回。
2. **`anchors.py` 的 `ROLE_RANK` 标注了 `Dict[str, int]`** —— brief 的代码块里没标，但 brief 的 Interfaces 段标了。`Dict` import 只有在有标注时才用得上，不标就是 unused import。按 Interfaces 段标注。
3. **`judging.py` 模块 docstring 里那张五档表**保留（它是判定的规范说明），但加了一句指向 `anchors.py` 的说明 —— 避免读者以为实现还在这个文件里。
4. **`DEFAULT_ANCHOR_ORDER` 的 re-export** 加了 `# noqa: F401` 注释说明用途。

---

## 七、遗留关注点

1. **`_unproven_outcome` 带了 `search_trace`** —— brief 明确要求（「简历未证明」恰恰是用户最需要看轨迹的状态）。commit message 里也写了这条「顺手修掉」。已核实 `test_prd_acceptance.py` 的检索轨迹断言仍然通过。
2. **`stability.py` 未改** —— 它从 `app.services.judging` 导入 `DEFAULT_ANCHOR_ORDER`，靠 re-export 保持路径不变。等 Task 4–7 的模型路径落地后，`stability.py` 可能需要改成直接从 `anchors` 导入（更直白），但那不在本任务范围内。
3. **`compose_reason` 的 `rejected_count` 分支目前无调用方** —— 纯计算路径走不到（无证据时直接 `_unproven_outcome`）。它是给 Task 4–7 的模型路径预留的接口，按 brief 实现，未擅自简化。
4. **`anchors.py` 从 `app.services.evidence` / `app.services.structuring` import** —— 两者都只用到类型标注，没有循环导入风险（`evidence` 不 import `anchors`）。

**没有遗留的已知缺陷。**
