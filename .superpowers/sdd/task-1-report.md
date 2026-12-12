# Task 1 报告：信号覆盖层（overrides 机制）

**Status: DONE_WITH_CONCERNS**（实现完成，全绿；一处必要偏离 brief 实现片段，见「偏离说明」）
**Commit: `51e0990` feat(词表): 信号覆盖层——按标签名整体替换派生信号（波1 Task1）**

## Files Changed

- 新建 `backend/tests/test_vocab_signal_overrides.py` — 4 个用例（逐字照抄 brief）
- 修改 `backend/app/data/build_vocabulary.py` — `derive_all_signals` 之后新增 `DEFAULT_OVERRIDES_PATH` / `load_signal_overrides` / `apply_signal_overrides`；`main()` 里接在泛用信号清理块之后、写 SQL 之前
- 新建 `backend/app/data/tag_signal_overrides.json` — 内容 `{}`

## TDD Evidence

**RED**（实现前）:

```
$ PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest tests/test_vocab_signal_overrides.py -q
ImportError: cannot import name 'apply_signal_overrides' from 'app.data.build_vocabulary'
1 error in 0.64s
```

与 brief Step 2 预期的失败完全一致。

**GREEN**（实现后，focused）:

```
$ PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest tests/test_vocab_signal_overrides.py -q
....   [100%]
4 passed in 0.14s
```

**全量**:

```
$ PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q
824 passed, 6 warnings in 14.97s
```

零失败，基线持平（DB 依赖的 test_fill_embeddings 用例在套件里，均过）。唯一的 warning 是环境自带的 `pytest_asyncio` 弃用提示，非本次引入。

## 前置确认（brief Step 1 要求的核对）

- `backend/app/models/tag.py:12-27`：字段为 `standard_name` / `tag_desc` / `required_signals`（JSON 数组）/ `negative_signals` / `family_id` / `canonical_id`，与覆盖层「按标签标准名整体替换 required_signals」的语义对得上。
- `build_vocabulary.py` 的行 dict 键是 `id` / `name` / `desc`（`clean_rows` 分配确定 id），与测试 `_rows()` 的假行一致。
- `typing` 的 `Dict` / `List` / `Tuple` 已在既有 import 块（第 28 行），未加新 import。

## 偏离说明（唯一一处，必要）

**Brief 里 `apply_signal_overrides` 的实现片段只写 `signals_by_id[tid] = list(sigs)`，没有清洗；但 brief 自己的测试 3（`test_override_signals_are_cleaned`：输入 `["Python", "", "Python", "  "]` 断言输出 `["Python"]`，注释明写「去空、去重、strip」）要求在 `apply_signal_overrides` 里清洗。** 逐字照抄片段则测试 3 必挂，Step 4 的「4 passed」无法达成——brief 自身矛盾，测试是规格，实现向测试对齐。

做法：在 `apply_signal_overrides` 里内联了与 `load_signal_overrides` 相同的清洗循环（strip、`s or ""` 兜底、保序去重、清完为空则不替换该标签）；`load_signal_overrides` 保持逐字未动。真实流程里 `load_signal_overrides` 已先把清洗后为空的条目丢掉，所以 `if cleaned:` 这道闸在真实路径不触发，只在直接调用（如测试 3）时兜底。

## Self-Review

- **完整性**：4 个用例全在；`main()` 接入（`derive_all_signals` 之后、`os.makedirs`/写 SQL 之前）；空覆盖 JSON 已建。✓
- **命名/接口**：`apply_signal_overrides` / `load_signal_overrides` / `DEFAULT_OVERRIDES_PATH` 与 brief Interfaces 一字不差，返回 `(覆盖后的 dict, unknown 列表)`，后续 Task 可依赖。✓
- **纪律**：没多建任何东西（无 CLI 参数、无 schema 校验、无多余日志）。✓
- **测试质量**：4 例分别覆盖「整体替换且未覆盖项不动」「未知名进 unknown 且不生效」「清洗」「文件读写往返」，全是真实行为断言。✓
- **接线有效性**：`apply_signal_overrides` 原地改 `signals_by_id`，`main()` 后续 `build_vocabulary_sql(rows, signals_by_id)` 自然拿到覆盖后的信号——brief 的接线片段在这一点上自洽。✓
- **Git 纪律**：显式路径 stage（只 3 个文件）；提交前 secret-grep 无输出（exit 1）；工作树里 `.superpowers/` 与 `exp/` 的他人改动未被卷入；`.env` 未读未碰。✓

## 给后续 Task 的备注

- 覆盖文件键是**标签标准名**；`main()` 真实跑时行 id 是 int，测试用 str id——`apply_signal_overrides` 对键类型无假设，两条路都通。
- 清洗后为空的覆盖条目会被静默丢弃（`load_signal_overrides` 与 `apply_signal_overrides` 行为一致），即「想把某标签信号清成空数组」目前做不到——若波 1 后续 Task 有此需求，需另行约定。
- 本文件原先是旧计划（锚定表重构，commit `a03637d`）的 Task 1 报告，已按新计划的指示覆盖。
