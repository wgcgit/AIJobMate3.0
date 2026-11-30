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

## 验收

| 项 | 结果 |
|---|---|
| 快档 e2e（开发库） | 8 通过 / 2 skipped（fixme），2.4 分钟 |
| 快档 e2e（**干净库**） | 8 通过 / 2 skipped，**50.5 秒** ✓ |
| CI 配置自证 | ✅ 通过（干净库上照着 workflow 跑一遍） |
| 后端 pytest | 308 过 / 1 挂（**挂的那条是另一条线正在修的** ✓） |
| 前端 vitest | ✅ 32 过 |
| vue-tsc | ✅ 0 错 |

## 还没做的

- [ ] **报告页 id 空间分裂**（真 bug）—— **等拍板** → 推荐修法 A（不改 schema）
- [ ] **硬约束 12**（无定位不展示）—— 没人守 → 后端一处过滤
- [ ] **硬约束 15**（60 / 45 没被钉）—— 两行断言
- [ ] **@live 档没在真模型上验过** —— 要真 key
- [ ] **词表治理的写操作没覆盖**（审批、合并）
- [ ] **CI 没在远端跑过** —— 仓库没有远端
- [ ] **`.superpowers/sdd/.gitignore`（内容 `*`）要不要删** —— 用户说「两份都入库」✓ → 但那个会话的注释说它是草稿 ✓ → **要用户拍板** ✓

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
