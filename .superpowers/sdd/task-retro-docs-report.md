# Task 报告：补 superpowers 留痕 + CI

**Status:** DONE

---

## 一、产出

| 文件 | 内容 |
|---|---|
| `docs/superpowers/specs/2026-11-30-e2e-suite-design.md` | e2e 套件的设计定稿 ✓ ✓ |
| `docs/superpowers/specs/2026-11-30-v3.1-测试基线与缺口.md` | 全量清单（**生成**）+ 硬约束映射 + **缺口清单** ✓ ✓ |
| `.superpowers/sdd/global-constraints.md` | 硬约束清单 + 谁守着 + 缺口 + 已知 bug ✓ ✓ |
| `.superpowers/sdd/task-e2e-suite-{brief,report}.md` | e2e 那批的 brief / report ✓ ✓ |
| `.superpowers/sdd/task-retro-docs-{brief,report}.md` | 本批的 brief / report ✓ ✓ |
| `.superpowers/sdd/progress-e2e-suite.md` | 本批的台账 ✓ ✓ |
| `tools/{gen_inventory.py,assemble_baseline.py,baseline_template.md,ci_selfcheck.sh}` | **可重跑的生成器** ✓ ✓ |
| `.github/workflows/ci.yml` | 三个 job ✓ ✓ |

---

## 二、验收

| 项 | 结果 |
|---|---|
| 清单**生成** | 后端 300+ / 前端 32 ✓ ✓（**跑一次就有最新数字** ✓ ✓） |
| 硬约束映射 | 18 条**逐条**落到实际存在的断言上 ✓ ✓ |
| 缺口 | **3 条** ✓ ✓（12 无定位不展示 / 14 降级不得合并 / 15 阈值没被钉）+ 1 条规则空转 ✓ ✓ |
| CI 配置自证 | **干净库上通过** ✓ ✓（建库 → 建表 → 灌词表 → 校验条数 → 跑 e2e）✓ ✓ |
| 后端 pytest | 308 过 / 1 挂（**挂的那条是另一个会话正在修的** ✓ ✗ → 它的台账里写着「Task 2 修复中」✓ ✓） |
| 前端 vitest | 32 过 ✓ ✓ |
| vue-tsc | 0 错 ✓ ✓ |

---

## 三、⚠️ 三件必须说清楚的事

### 3.1 仓库里**另一个会话正在按 superpowers 流程干活** ✓ ✓

它建了 `docs/superpowers/specs/2026-11-30-per-item-model-judging-design.md`（491 行）✓ ✓
与 `docs/superpowers/plans/2026-11-30-per-item-model-judging.md`（3977 行）✓ ✓
→ **「V3.1 没按 superpowers 流程开发」这句话，现在只对主体开发成立** ✓ ✓
→ **那条线（逐项判定独立调模型）正按流程跑着** ✓ ✓

**处置** ✓ —— 本批**不覆盖它的 `progress.md`** ✓ ✓（那是它**正在写**的文件 ✓ ✗）
→ 另起 `progress-e2e-suite.md` ✓ ✓ → **台账不混** ✓ ✓

### 3.2 `.superpowers/sdd/` **本来是 gitignore 的** ⚠️

那个目录里有个 `.gitignore`，内容是 `*` —— **整个目录都被忽略** ✓ ✗
→ 用户拍的是「**两份都入库**」✓ ✓ → 所以**这一批的文件要显式 `git add`** ✓ ✓
→ （那个会话的注释写着「台账文件本身是 gitignore 的草稿」✓ ✗ → **与用户的决定冲突** ✓ ✗
　 → 本批按**用户的决定**走 ✓ ✓ → 那份 `.gitignore` **由用户决定要不要改** ✓ ✓）

### 3.3 三条硬约束**没人守** ✓ ✗

| # | 缺口 | 后果 |
|---|---|---|
| 12 | **无定位不展示** —— `source_span` 全链路只被搬运 ✓ ✓ → **没有任何一层过滤** ✓ ✗ | 用户看到**指着不存在位置的引用** ✓ ✗（比没有引用更糟 ✓ ✓） |
| 14 | **降级时不得合并调用** —— 现在**没有对象** ✓ ✗（判定是纯本地计算 ✓ ✓） | 逐项判定那条线落地后 ✓ → **合并成一次**（省 90% 的钱 ✓ ✓）→ **没人拦** ✓ ✗ |
| 15 | **60 / 45 没被钉** —— 机制有 ✓ ✓ → 但**没有一条断言写着那两个数** ✓ ✗ | `LLM_CALL_BUDGET` 改成 600 ✓ ✗ → **用例全绿** ✓ ✗ → **预算悄悄翻十倍** ✓ ✗ |

**第 15 条最便宜** ✓ ✓ → 补两行断言 ✓ ✓ → 建议 V3.2 先补它 ✓ ✓

---

## 四、⚠️ 一个环境事实

**这一批做的时候，另一个会话同时在改后端** ✓ ✗
→ `app/services/anchors.py`（新建）、`app/services/judging.py`（改）、`tests/test_anchors.py`（新建）✓ ✓
→ **后端用例数从 280 涨到 309** ✓ ✓（本批跑的过程中**一直在动** ✓ ✓）

**所以** ✓ ——
- 所有数字都是**快照** ✓ ✓ → 最新数字**跑生成器就有** ✓ ✓
- 本批的提交**只加自己的路径** ✓ ✓ → **不碰**那三个文件 ✓ ✓

---

## 五、下一步建议

1. **拍板那个 id bug** ✓ —— 推荐修法 A（不改 schema）✓ ✓ → 改完去掉 `flow.spec.ts` 的 `fixme` ✓ ✓
2. **补硬约束 15 的阈值断言** ✓ —— 两行 ✓ ✓
3. **补硬约束 12 的过滤** ✓ —— 后端一处 ✓ ✓
4. **把 `.superpowers/sdd/.gitignore` 的决定落下来** ✓ —— 用户说入库 ✓ ✓ → 要不要删那个 `*` ✓ ✓
5. **@live 档找真 key 验一次** ✓ ✓
