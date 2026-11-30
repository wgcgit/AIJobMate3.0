# SDD 进度台账 —— e2e 套件 + 留痕 + CI

计划：`docs/superpowers/specs/2026-11-30-e2e-suite-design.md`
分支：master（本地仓库，无 remote）
批次：2026-11-30（用户拍板「B 档」= e2e + 留痕 + CI）

> ⚠️ **另有一条台账** ✓ —— `.superpowers/sdd/progress.md` ✓ ✓
> → 那是**逐项判定独立调模型**那条线的 ✓ ✓
> → **那个会话正在写它** ✓ ✗ → 本批**不碰** ✓ ✓
> → 两条线**台账不混** ✓ ✓

## 任务

| 任务 | 状态 | 产出 |
|---|---|---|
| 桩 LLM 服务（一份桩数据两处用） | ✅ 完成 | `backend/exp/{stub_fixtures,stub_llm_server}.py` |
| e2e 数据种子 | ✅ 完成 | `backend/exp/seed_e2e.py` |
| 快档配置 + 三个 webServer | ✅ 完成 | `frontend/playwright.config.ts` |
| @live 配置 + spec | ✅ 完成 | `frontend/playwright.live.config.ts`、`frontend/e2e/live.spec.ts` |
| 8 个页面 + 主链路 spec | ✅ 完成 | `frontend/e2e/{pages,flow}.spec.ts` |
| CI workflow | ✅ 完成 | `.github/workflows/ci.yml` |
| 留痕：设计文档 + 基线与缺口 + 硬约束清单 | ✅ 完成 | `docs/superpowers/specs/*`、`global-constraints.md` |

## 后续批次：补缺口 + 修 id bug（2026-11-30 晚）

| 任务 | 状态 | 产出 |
|---|---|---|
| 硬约束 12：无定位不展示 | ✅ 完成 | `analysis.py::build_report_response` + `test_report_response.py`（4 条） |
| 硬约束 15：60 / 45 被钉住 | ✅ 完成 | `backend/tests/test_hard_constraints.py`（6 条） |
| **报告页 id 空间分裂**（真 bug） | ✅ 完成 | `create_analysis` / `persist_analysis` + `test_analysis_id_space.py`（4 条） |
| `.superpowers/sdd/.gitignore` 收窄 | ✅ 完成 | 只挡 `*.diff` → **两份都入库**的约定落地 |
| @live 真模型实跑 | ✅ 完成 | 2 条全过 |
| 词表治理的**写操作** e2e | ✅ 完成 | `e2e/vocab.spec.ts`（2 条）✓ |
| **e2e 专用库** `AIJM_V31_E2E` | ✅ 完成 | `backend/exp/prepare_e2e_db.py` + `playwright.config.ts` ✓ |
| 修「搜索框从来没渲染过」的真 UI bug | ✅ 完成 | `frontend/src/views/admin/Tags.vue` ✓ |

## 验收

| 项 | 结果 |
|---|---|
| 快档 e2e（开发库） | ✅ **12 通过 / 0 跳过**（补完 id bug + 词表写操作 ✓ ✓） |
| 快档 e2e（**干净库**） | ✅ **12 通过**，1.6 分钟 ✓ |
| e2e **@live**（真模型） | ✅ **2 通过**，1.4 分钟 ✓ |
| **开发库零污染**（实测前后对比） | ✅ **0 条** E2E 候选 / **0 条** E2E 同义词 ✓ |
| CI 配置自证 | ✅ 通过（干净库上照着 workflow 跑一遍） |
| 后端 pytest | ✅ **359 过** |
| 前端 vitest | ✅ **32 过** |
| vue-tsc | ✅ 0 错 |

## 还没做的

- [x] **报告页 id 空间分裂**（真 bug）—— ✅ **已修**（修法 A，不改 schema）
- [x] **硬约束 12**（无定位不展示）—— ✅ **已补**（后端一处过滤 + 4 条用例）
- [x] **硬约束 15**（60 / 45 没被钉）—— ✅ **已补**（6 条锁值用例）
- [x] **@live 档没在真模型上验过** —— ✅ **验过了**（2 条全过）
- [x] **`.superpowers/sdd/.gitignore`（内容 `*`）** —— ✅ **收窄成只挡 `*.diff`** ✓
      → 「两份都入库」的约定**落地** ✓ ✓ → **另一条线的 20 份留痕现在能入库** ✓ ✓
      → 但**内容一个字没动** ✓ ✓ → **等那条线自己收尾时提交** ✓ ✓
- [ ] **硬约束 14**（降级时不得合并调用）—— 还是**半条** → 等「逐项判定独立调模型」那条线落地
- [ ] **硬约束 18** —— 规则**空转** → 不是缺口 → 建议 V3.2 里删掉或标成已失效
- [x] **词表治理的写操作没覆盖**（审批、合并）—— ✅ **已覆盖**（2 条 ✓ ✓）
      → 顺带**隔离了数据库** ✓ ✓（`AIJM_V31_E2E` ✓ ✓）→ 开发库**零污染** ✓ ✓（实测 ✓ ✓）
      → 顺带撞见并修掉一个**真 UI bug**：搜索框从来没渲染过 ✓ ✓
- [ ] **多用户 e2e** —— 隔离解决了「改库」✓ ✓ → 但**用户之间的隔离**还没测 ✓ ✗
- [ ] **CI 没在远端跑过** —— 仓库没有远端

## Minor 发现（留给最终整体审查分诊）

- **`init_db.sql` 是导出件，不是加载器** —— 它**一句分号都没有** ✓ ✗
  → 直接灌会报语法错 ✓ ✗ → 真正的入口是 `python -m app.data.init_db` ✓ ✓
  → **CI 的建库步骤必须用那个模块** ✓ ✓
- **`app.data.init_db` 的 seed 导入会静默跳过失败的语句** ✓ ✗
  → 「词表没灌进去」**不会报错** ✓ ✗ → CI 里**必须加条数校验** ✓ ✓
- **Vite 8 有同项目只能起一个 dev server 的锁** ✓ ✓
  → 本机跑着 3100 时起 3110 必须 `--bypass-lock` ✓ ✓
- **`devices['Desktop Chrome']` 会覆盖 `viewport`** ✓ ✗
  → 设了 `viewport: {1440, 1000}` 又用 devices → **被悄悄改回 1280x720** ✓ ✗
