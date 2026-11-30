# e2e 套件 —— 设计文档

日期：2026-11-30
状态：已落地（快档 8 通过 / 2 fixme，CI 配置已就位）
规范来源：`V3.1 PRD：JD 与简历匹配度评分.md` §验收、§性能与成本；`docs/V3.1-实施计划.md` §4
代码位置：`AIJobMate3.0/frontend/{playwright.config.ts,playwright.live.config.ts,e2e/}`、`AIJobMate3.0/backend/exp/{stub_fixtures.py,stub_llm_server.py,seed_e2e.py}`

---

## 1. 为什么做这件事

V3.1 的代码写完了，后端三百多条 / 前端 32 条测试全绿。
（⚠️ **条数在动** ✓ —— 「逐项判定独立调模型」那条线正在并行加测试 ✓ ✓
→ **精确数字看** `2026-11-30-v3.1-测试基线与缺口.md` ✓ ✓ —— 那是**生成**的 ✓ ✓）
但核查下来有一个真缺口：

**e2e 是空的。**

`frontend/package.json` 里有 `"test:e2e": "playwright test"` 这条命令，
`@playwright/test` 也装了 —— 但**没有 `playwright.config.*`，没有任何 e2e spec 文件**。
→ 那条命令跑起来是空的。

**真机验证全靠 `frontend/exp/*.mjs` 三个手工脚本**，
跑一次要人手动敲，**接不了 CI、回归靠人记**。
手工脚本里已经写着登录 → 提交 → 进度 → 报告的完整主链路和选择器，
**把它转成正式测试套件是顺水推舟的事，不是从零搭**。

### 1.1 为什么单测顶不上

单测（vitest + pytest）验的是**函数**。
但 V3.1 这半年翻过的车，**几乎全在函数之外**：

| 翻过的车 | 单测为什么测不到 |
|---|---|
| 真模型接上后 `<think>` 块把 JSON 提取打坏 → **静默降级** | 假 LLM 直接返回合法 JSON ✓ → **一次都测不出来** |
| 前端白屏、组件炸、控制台报错 | jsdom 里没有真渲染 ✓ |
| 报告页 404 | 路由和接口分别都对 ✓ → **只有串起来才炸** |
| 词表治理页非 admin 被踢走 | 单测没有角色 ✓ |

> **一句话**：单测验「零件对」，e2e 验「**这台机器能开**」。

---

## 2. 分两档

| 档 | 模型 | 默认 | 命令 | 耗时 |
|---|---|---|---|---|
| **快档** | 桩模型 | ✅ 跑 | `npm run test:e2e` | ~2.5 分钟 |
| **@live** | 真模型 | ❌ 跳过 | `npm run test:e2e:live` | 几分钟 |

### 2.1 为什么快档要**桩模型**而不是直接打真模型

三条理由，缺一条都不成立：

1. **不花钱** ✓ —— CI 每次提交都跑 ✓ ✗ → 打真模型就是每次提交烧一次钱 ✗
2. **结果确定** ✓ —— 真模型**会抽风** ✓ ✗ → 同一次提交这次绿下次红 ✓ ✗ → **CI 变成随机噪声** ✓ ✗
3. **快** ✓ —— 真模型一次几十秒 ✓ ✗ → 8 个页面加主链路**要等半小时** ✓ ✗

### 2.2 但桩模型**测不出什么** ⚠️

**这才是 @live 存在的理由。**

V3.1 接上真模型的**第一次**就崩出四个问题 ——
其中最要命的是 MiniMax-M2.7 的 `<think>` 块把 JSON 提取打坏，
**结构化每次都失败并静默降级成规则匹配**（不报错、不警告，只是结果更粗）。

**桩模型一个都测不出来** —— 因为桩返回的就是合法 JSON。

→ 所以 **@live 档专门有一条用例查「结构化没有静默降级」** ✓ ✓
→ 这一档**不进 CI** ✓ ✓（CI 里没有真 key，而且**也不该有** ✓ ✓）。

---

## 3. 桩模型的设计

### 3.1 一份桩数据，两处用 ⚠️

`backend/exp/stub_fixtures.py` 里放 JD、简历、requirements、evidence、think 块。
**`seed_report.py` 和 `stub_llm_server.py` 共用同一份** ✓ ✓

> **为什么不能各写各的** ✓ —— 桩服务和种子脚本**各说各话** ✓ ✗
> → 种子跑出来的报告和桩返回的报告**结构不一样** ✓ ✗
> → e2e 测的是「**能跑通**」而不是「**跑对**」✓ ✗。

### 3.2 桩故意带 `<think>` 块 ⚠️

桩返回的内容**故意**以 `<think>...</think>` 开头。

> **为什么** ✓ —— V2.0 踩过的坑就是它 ✓ ✓
> → 在 e2e 里**主动**钉住这个坑 ✓ ✓
> → 哪天 `extract_json` 退化了 ✓ ✗ → e2e **当场变红** ✓ ✓
> → 而不是等到接真模型那天才发现 ✓ ✗。

### 3.3 桩怎么区分「要 requirements 还是要 evidence」

`app/services/llm.py:chat_json` 把 `schema_hint` **拼进 user message** ✓ ✓
→ 桩服务看 `messages[0].content` 里有没有 `requirements` / `evidence` 关键字 ✓ ✓
→ 分别返回两份固定 JSON ✓ ✓。

### 3.4 桩还提供 embeddings

`POST /v1/embeddings` → 768 维零向量。

> **分析链路其实用不到 embedding** ✓ ✓（`embed()` 只被批处理调用 ✓ ✓）
> → 但**防一手** ✓ —— 哪天分析链路碰了 embedding ✓ ✗
> → 没这一手的话 e2e 会**当场炸** ✓ ✗ → 而不是**悄悄走了降级路径** ✓ ✗。

---

## 4. 端口隔离 ⚠️

**这一条是整个设计里最容易踩的坑。**

| 服务 | e2e 用的 | 现役的 | 为什么不能复用 |
|---|---|---|---|
| 桩 LLM | **8099** | — | 新起 |
| 后端（指桩） | **8011** | 8010 | ⚠️ **8010 指着真模型** ✓ ✗ |
| 前端 dev | **3110** | 3000 / 3100 | ⚠️ **3100 代理的是 8010** ✓ ✗ |

→ 复用现役的后端 = **e2e 打真模型** = 慢 + 烧钱 + 模型抽风就红 ✓ ✗
→ 三个 `webServer` 全部 `reuseExistingServer: false` ✓ ✓

### 4.1 Vite 的 command-lock ⚠️

Vite 8 有「同项目只能起一个 dev server」的锁。本机已经跑着一个 3100，
不绕过就起不来 3110：

```
Error: Found another Vite dev process for this project at http://localhost:3100/ (PID 125152).
```

→ 前端的 `webServer` 用 `npx vite --bypass-lock` ✓ ✓
→ 绕过之后**两个 dev server 并存** ✓ ✓ → 端口不同 ✓ ✓ → 互不干扰 ✓ ✓

---

## 5. 数据种子

`backend/exp/seed_e2e.py` —— **一条命令产出 e2e 要的一切** ✓ ✓

- 建/更新用户 `e2e`（**role=admin** —— `/admin/tags` 要 admin 才进得去 ✓ ✓）
- 用 `StubLLM` 跑一遍 `run_analysis` + `persist_analysis` → 落一份**真结构**的报告
- stdout 打一行 JSON：`{username, password, user_id, report_id, job_id, score, coverage}`

`frontend/e2e/global-setup.ts` 调它 → 输出写进 `frontend/e2e/.seed.json`（**已进 .gitignore** ✓）

> **种子失败就直接抛** ✓ ✓ —— 不让后面每个 spec 报**误导性的错** ✓ ✗

### 5.1 JD 必须每次都不一样 ⚠️

后端有 **24 小时重跑窗口**（PRD §N8）→ 同样的 (用户, JD, 简历) 命中窗口就**直接返回既有报告** ✓ ✗
→ **不跑分析** ✓ ✗ → 进度页不会出现 ✓ ✗ → **这个用例什么都测不到** ✓ ✗

→ 所以 e2e 的 JD 里塞一个 `new Date().toISOString()` 时间戳 ✓ ✓

---

## 6. 用例

| 文件 | 覆盖 | 档 |
|---|---|---|
| `e2e/pages.spec.ts` | 未登录跳登录 + 8 个页面逐个断言（**含控制台零报错**） | 快 |
| `e2e/flow.spec.ts` | 主链路：提交 → 进度 → 报告四块；门槛「未提及」不许写成「不可投」 | 快 |
| `e2e/live.spec.ts` | 真模型跑完整评分 + **查结构化没有静默降级** | **@live** |

### 6.1 选择器沿用 `exp/verify_ui.mjs` 里已经跑通的那些 ⚠️

账号密码框按 placeholder、两个 `textarea`、`button:has-text("开始评分")`、`button:has-text("查看报告")`。
**不重新发明** ✓ ✓

### 6.2 控制台零报错要断言 ⚠️

`exp/verify_ui.mjs` 已经在收 `console` / `pageerror` 了 ✓ ✓
→ 搬进 `beforeEach`/`afterEach` 的 fixture ✓ ✓
→ **白屏这类问题在 CI 里能红** ✓ ✓

### 6.3 断言 URL 而不是只断言「画出来了」⚠️

非 admin 访问 `/admin/tags` 会被路由守卫送回 `/`。
只看「页面画出来了」**不够** ✓ ✗ → **得看 URL 还在原地** ✓ ✓

---

## 7. 已知缺口 ⚠️

> **2026-11-30 晚更新** ✓ ✓ —— §7.1 那个真 bug **已修** ✓ ✓
> → 修法就是**下面的 A** ✓ ✓ → §7.2 里两条修法**已经选完并落地** ✓ ✓
> → 主链路那条 `test.fixme` **已去掉** ✓ ✓ → **快档 10 条全过** ✓ ✓。

### 7.1 报告页的 URL id 不是同一个 id 空间（**真 bug** → ✅ **已修**）

**这条不是 e2e 的问题，是 e2e 挖出来的真 bug。**

| 来源 | 那个 id 是什么 |
|---|---|
| `POST /analysis` 返回的 `job_id` | **`jobs` 表的 id** ✓ ✓ |
| `GET /analysis/reports` 每条的 `job_id` | **`job_snapshots` 表的 id** ✓ ✓ |
| `GET /analysis/report/{id}` 按什么查 | **`job_snapshots.id`** ✓ ✓ |

→ 提交页拿到的是 **`jobs.id`** ✓ ✗ → 拿它去查报告 → **404** ✓ ✗ → **主链路断在最后一步** ✓ ✗

**为什么之前没露馅** ✓ —— 两个表**各自从 1 开始递增** ✓ ✓ → 早期两边**恰好一样** ✓ ✓
→ 一旦用户**手动建过 JD**（`jobs` 表多一行 ✓ ✗）或者**跑过种子脚本** ✓ ✗
→ 两边就**错开了** ✓ ✗ → **主链路就断了** ✓ ✗

**当前处置** ✓ —— ✅ **已修** ✓ ✓（2026-11-30）✓ ✓：
- `create_analysis` **提交时就建 `JobSnapshot`** ✓ ✓ → 返回**它的 id** ✓ ✓
- `persist_analysis` 加 `job_snapshot_id` 参数 → **复用**那条快照 ✓ ✓（不新建 ✓ ✓）
- **五个调用点**（提交 / 缓存命中 / 列报告 / 查报告 / 查要求项 / 调权重）**全在同一个 id 空间** ✓ ✓
- `e2e/flow.spec.ts` 的 `test.fixme` **已去掉** ✓ ✓ → **快档 10 条全过**（原来 8 过 / 2 跳过 ✓ ✓）

⚠️ **e2e 自己也得能抓住这个回归** ✓ ✓ —— 干净库上两个表**id 恰好一样** ✓ ✗
→ 种子 `ensure_id_drift` **故意让两个 id 空间错开** ✓ ✓
→ 验证：把修复退回去 + 全新库 → **e2e 红了** ✓ ✓ → 恢复 → **10 条全过** ✓ ✓

**回归测试** ✓ ✓ —— `backend/tests/test_analysis_id_space.py`（4 条 ✓ ✓）
→ **SQLite 内存库** ✓ ✓ → 不依赖 MySQL ✓ ✓
→ 故意**先建一条多余的 Job** ✓ ✓ → 让两个 id 空间**从一开始就不一样** ✓ ✓
→ 不这么做的话**会假绿** ✓ ✗

**修法**（见 §7.2，**选了 A** ✓ ✓）

### 7.2 两条修法

| 方案 | 做法 | 代价 |
|---|---|---|
| **A：不改 schema** | `create_analysis` 提交时就建 `JobSnapshot` 并返回它的 id；`persist_analysis` 复用 | 改 2–3 处，**不动表结构** ✓ ✓ |
| **B：加外键** | `job_snapshots` 加可空 `job_id` 外键，`persist_analysis` 写入，`get_report` 按它查 | 改 schema + 迁移 + 改查法 ✓ ✗ |

**推荐 A** ✓ —— 表结构一动就要迁移 ✓ ✗；而 A 还能让**四个调用点**（提交、缓存命中、列表、查报告）
**用同一个 id 空间** ✓ ✓（缓存命中那条**本来就返回 `job_snapshot_id`** ✓ ✓ → 已经是 A 的形状了 ✓ ✓）。

✅ **已按 A 落地** ✓ ✓（2026-11-30 ✓ ✓）—— 见 §7.1 ✓ ✓。

---

## 8. CI

`.github/workflows/ci.yml` —— 三个 job：

1. **后端** —— MySQL 8 service → 三条 SQL（表 + 词表 + 同义词）→ `pytest -q`
2. **前端** —— `npm ci` → `vitest run` → `vue-tsc --noEmit`
3. **e2e 快档** —— 同上建库 → `npx playwright install --with-deps chromium` → `npm run test:e2e`

### 8.1 CI 上的两个跨平台坑 ⚠️

| 坑 | 本机 | CI（Linux） | 怎么处理的 |
|---|---|---|---|
| venv 路径 | `.venv\Scripts\python.exe` | `.venv/bin/python` | 配置里按 `process.platform` 分支 ✓ |
| 浏览器 | 系统 Edge（`channel: 'msedge'`） | **没有 Edge** | CI 装 chromium，配置里按平台给 channel ✓ |

### 8.2 CI 里**不写真 key** ✓

快档的后端 `OPENAI_BASE_URL` 指向**本地桩模型** ✓ ✓，`OPENAI_API_KEY` 写 `stub-key` ✓ ✓
→ **真 key 一个字都不进 CI** ✓ ✓

### 8.3 @live 不进 CI ✓

要真模型 ✓ → CI 里没有真 key ✓ ✗ → 而且**也不该**有 ✓ ✓ → 真模型慢 ✓ ✗
→ **这一档要人盯着跑** ✓ ✓。

### 8.4 仓库没有远端 ⚠️

→ 这个 workflow **现在不会自动跑** ✓ ✗
→ 它的价值是「将来推上 GitHub 就能直接用」✓ ✓
→ 而且**配置本身现在就能本地照着验证** ✓ ✓ → 见 §9。

---

## 9. 怎么验这份东西

```bash
# ---- 快档（不花钱、几十秒到两分半）----
cd frontend && npm run test:e2e

# ---- @live（要真 key、慢）----
cd frontend && npm run test:e2e:live

# ---- CI 配置自证：在干净库上照着 workflow 跑一遍 ----
bash tools/ci_selfcheck.sh
```

### 9.1 干净库这一步为什么不能省 ⚠️

本机库里**有词表向量** ✓ ✓（早前跑批处理灌进去的 ✓ ✓）
→ 在本机跑通**不能证明**「从零建库也能跑通」✓ ✗
→ 而 CI 面对的**永远是空库** ✓ ✓
→ 所以**必须**在 `AIJM_V31_CI` 这样的干净库上再跑一遍 ✓ ✓。

---

## 10. 复盘：这一批补了什么、没补什么

### 补上的 ✓

- [x] `npm run test:e2e` 从**空命令**变成**一条能跑通、能进 CI 的命令** ✓
- [x] 8 个页面 + 主链路**有断言了** ✓ —— 以前只有人眼 ✓
- [x] **控制台零报错**进了断言 ✓ —— 白屏能红了 ✓
- [x] CI workflow **就位** ✓ —— 仓库有远端就能直接用 ✓
- [x] **挖出一个真 bug** ✓ —— 报告页的 id 空间分裂 ✓

### 没补的 ⚠️

- [ ] **那个 id bug 还没修** ✓ ✗ —— 越界改产品代码，等拍板 ✓ ✓
- [ ] `@live` 档**还没在真模型上验过** ✓ ✗ —— 要真 key ✓ ✓
- [ ] e2e **只覆盖了 8 个页面和 1 条主链路** ✓ ✗ —— 词表治理的**写操作**（审批、合并）**没覆盖** ✓ ✗
- [ ] **CI 还没在远端跑过** ✓ ✗ —— 仓库没有远端 ✓ ✗
