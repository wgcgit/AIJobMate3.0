## Task：补 superpowers 留痕 + CI

**Status:** DONE

**Files:**
- Create: `docs/superpowers/specs/2026-11-30-e2e-suite-design.md`（e2e 套件的设计文档）
- Create: `docs/superpowers/specs/2026-11-30-v3.1-测试基线与缺口.md`（**生成**的）
- Create: `tools/{gen_inventory.py,assemble_baseline.py,baseline_template.md,ci_selfcheck.sh}`
- Create: `.superpowers/sdd/{global-constraints.md,task-e2e-suite-brief.md,task-e2e-suite-report.md,task-retro-docs-brief.md,task-retro-docs-report.md,progress-e2e-suite.md}`
- Create: `.github/workflows/ci.yml`

**背景（实现者必读）：**

用户问「V3.1 写测试用例了吗？是按 superpowers 流程开发的吗？」——
核查结果是：**测试写了**（后端三百多条 / 前端 32 条）✓ ✓，但**没按 superpowers 流程** ✓ ✗
（无 `.superpowers/` 留痕、文档里 grep 不到 TDD/superpowers/测试先行 ✓ ✗）

用户选的是 **B 档** ✓ ✓：e2e 套件 + 留痕 + CI ✓ ✓（**不倒补 TDD 历史** ✓ ✓）

三条拍板 ✓ ✓：
- 留痕**两份都入库** ✓ —— `docs/superpowers/specs/` 和 `.superpowers/sdd/` ✓ ✓
- e2e **两档** ✓ —— 快档（桩模型，默认跑）+ `@live`（真模型，默认跳过）✓ ✓
- CI **加 workflow + 本地能跑** ✓ ✓

---

## 一、⚠️ 一件必须说清楚的事

**做这一批的时候，仓库里另一个会话已经在按 superpowers 流程干活了** ✓ ✗

它建了：
- `docs/superpowers/specs/2026-11-30-per-item-model-judging-design.md`（491 行）✓ ✓
- `docs/superpowers/plans/2026-11-30-per-item-model-judging.md`（3977 行）✓ ✓
- `.superpowers/sdd/progress.md` + 10 个 task brief + 若干 report ✓ ✓

→ **「没按 superpowers 流程开发」这句话，只对 V3.1 的主体开发成立** ✓ ✓
→ **那条线（逐项判定独立调模型）现在正按流程跑着** ✓ ✓

**处置** ✓：
- **不覆盖它的 `progress.md`** ✓ ✓ —— 那是它**正在写**的文件（写到一半 ✓ ✗）
  → 本批另起 `.superpowers/sdd/progress-e2e-suite.md` ✓ ✓
- **不提交它的半成品** ✓ ✓ —— `app/services/anchors.py` 等**它自己提交** ✓ ✓

---

## 二、这一批产出什么

### 2.1 `docs/superpowers/specs/2026-11-30-e2e-suite-design.md`

e2e 套件的设计定稿：为什么分两档、桩模型怎么设计、端口为什么必须错开、
选择器为什么沿用 `exp/verify_ui.mjs`、CI 的两个跨平台坑、**以及那个 id bug** ✓ ✓

### 2.2 `docs/superpowers/specs/2026-11-30-v3.1-测试基线与缺口.md` —— **最有价值的一份**

三块：
1. **全量用例清单**（后端 + 前端，**三百多行**）—— **生成，不手抄** ✓ ✓
2. **硬约束 → 用例 的覆盖映射**（18 条硬约束逐条落到实际存在的断言上）✓ ✓
3. **⚠️ 缺口清单** —— **哪条硬约束没有人守** ✓ ✓

> **清单必须生成** ✓ —— 三百多行**手抄必然抄漏** ✓ ✗
> → 抄漏的那几条**就当它不存在** ✓ ✗ → **清单骗人** ✓ ✗
> → 所以 `tools/gen_inventory.py` **每次跑都重新生成** ✓ ✓

### 2.3 `.superpowers/sdd/global-constraints.md`

硬约束清单 + **谁守着它** + 缺口 + 已知 bug ✓ ✓

### 2.4 `.github/workflows/ci.yml`

三个 job：后端（pytest）、前端（vitest + vue-tsc）、e2e 快档 ✓ ✓

---

## 三、⚠️ 三个真发现（**这一批最值钱的东西**）

### 3.1 「没按 superpowers 流程」这句话**已经不准确了**

另一个会话**正在**按流程跑（spec → plan → task brief → 实现 → 评审 → report）✓ ✓
→ **两条线并存** ✓ ✓ → 台账**不能混** ✓ ✗ → 本批另起 `progress-e2e-suite.md` ✓ ✓

### 3.2 硬约束 12「无定位不展示」—— **没人守**

`source_span` 全链路**只被搬运** ✓ ✓ → **没有任何一层按它过滤** ✓ ✗
→ 前端 `Report.vue:150` **无条件渲染** `ev.raw_quote` ✓ ✗
→ **改坏了不会红** ✓ ✗

### 3.3 硬约束 15 的「60 / 45」**没被钉**

机制有 ✓ ✓ → 但**没有一条断言写着「60 就是 60」** ✓ ✗
→ 有人把 `LLM_CALL_BUDGET` 改成 600 ✓ ✗ → **用例全绿** ✓ ✗ → **预算悄悄翻十倍** ✓ ✗
