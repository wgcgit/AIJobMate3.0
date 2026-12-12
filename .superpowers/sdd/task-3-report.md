# Task 3 报告：毒标签 × 信号草案生成脚本

**Status: DONE** — commit `34b6b6d feat(词表): 毒标签信号草案生成脚本 + 波1工作清单（波1 Task3）`

## 实现了什么

`backend/exp/build_signal_overrides.py`（按 brief 代码块逐字落地），产出
`backend/exp/packs/信号重写草案_波1.json` + `.md`。零模型调用：读
`%TEMP%/aijm_caliber/aijm_caliber_reqs.json`（1215 条要求）+ `manifest_anchor50.json`
50 组的简历证据（`model_input_cache` DB 缓存），按毒度（≥3 条未证明）排榜，
候选信号 = 要求文本与证据原文共现的原子词（CJK 2-gram + ASCII 词）。

## Step 2 字段名核对（brief 预期的偏差，均已按授权修正）

实测首条记录的实际键与 brief 代码块假定的中文名**不一致**：

| brief 假定 | 实际 | 处理 |
|---|---|---|
| `挂靠标签id` | `tag_id`（int，非 str） | 改键 + 注解 `Dict[int, Dict]` |
| `挂靠标签名` | `tag_name` | 改键 |
| `标签信号` | `tag_signals` | 改键 |

`text` / `组` / `score` 与 brief 一致，未动。另核对两处 brief 之外的硬伤（仅改事实、不改逻辑）：
1. `resume_hash` 实际定义在 `app.services.analysis`（:239），非 `app.services.structuring`
   —— 与 `exp/caliber_probe.py` 的既有用法一致；
2. `load_resume_evidences` 返回 `Optional[List[EvidenceBlock]]`，加了 `(evs or [])` 防 None。
3. `score is None ⇔ state=="简历未证明"` 全量核对一致（633/633），毒度门槛语义正确。

## 运行结果（sanity check 全过）

- **入榜标签 96 个**（≥20 ✓）
- 前 8：产品运营、运营设计、**绩效管理**、**OA办公自动化**、用户运营、品牌设计、标题优化SEO、**招聘管理**
- **Python后端开发** 排第 11 —— U2 四个实锤标签全部在榜 ✓
- md 表格渲染正常；8 个标签候选为空（证据共现稀薄，供起草人知悉，符合草案定位）

## 全量测试

`pytest -q`：**828 passed / 0 failed**（13.83s），与基线持平。

## 变更文件（已提交，`git diff --cached` 核对仅 3 个、密钥守卫 grep 无输出）

- `backend/exp/build_signal_overrides.py`（新增）
- `backend/exp/packs/信号重写草案_波1.json`（运行产物）
- `backend/exp/packs/信号重写草案_波1.md`（运行产物）

## 自审

- 脚本只做 brief 规定的事，无额外功能；唯一逻辑级差异是 None 防护（必要，否则首组无缓存即崩）。
- 无硬编码盘符/用户名（grep 验证；`%TEMP%` 走环境变量展开）。
- 文件写入均 `encoding="utf-8"`，运行带 `PYTHONIOENCODING=utf-8`。
