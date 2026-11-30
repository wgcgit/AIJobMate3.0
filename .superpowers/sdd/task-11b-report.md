# Task 11b —— 真机 UI 验收报告（报告页的三件事）

日期：2026-12-01
验收对象：`frontend/src/views/analysis/Report.vue`（**一行没改** ✓ ✓）

---

## 一、结论速览

| # | 要验的事 | 结论 | 证据 |
|---|---|---|---|
| 1 | 多行 reason 真的分行显示 | ✅ **验到了**（真浏览器：行盒数 + 高度 + 换行符落点） | 见 §三.1 |
| 2 | 降级标记看得见 | ✅ **验到了**（真浏览器：6 条「降级：…」都渲染出来了） | 见 §三.2 |
| 3 | 顶部告警文案按「有无被标记的条目」分别显示 | ✅ **验到了**（两半句都验了：有标记 → 含；无标记 → 不含） | 见 §三.3 |

**没有发现 `frontend/src/` 里的产品 bug** ✓ ✓ —— 本单**没有改任何产品代码** ✓ ✓。

---

## 二、跑的命令与结果

### 2.1 先确认底子是绿的 ✓ ✓

```bash
cd frontend && npm run test:e2e
```
→ **12 passed** ✓ ✓（改动之前的基线 ✓ ✓）。

### 2.2 改动之后（新增 `e2e/report-render.spec.ts`）

```bash
cd frontend && npm run test:e2e
```
→ **14 passed / 2 skipped** ✓ ✓（新增的 2 条在默认档通过，另外 2 条按设计跳过 ✓ ✓）。

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -q
```
→ **535 passed** ✓ ✓（`stub_fixtures.py` 改了之后，后端单测一条没红 ✓ ✓）。

### 2.3 三个档（**这才是本单的正题** ✓ ✓）

```bash
# ① 默认档（桩模型一切正常）
cd frontend && npx playwright test e2e/report-render.spec.ts
#   → 2 passed / 2 skipped

# ② 判定阶段失败（造出「带兜底条目的报告」✓ ✓）
cd frontend && STUB_JUDGING_FAIL=1 npx playwright test e2e/report-render.spec.ts
#   → 1 passed / 3 skipped

# ③ 结构化阶段失败（造出「降级了但一条都没被标记」✓ ✓）
cd frontend && STUB_STRUCTURING_FAIL=1 npx playwright test e2e/report-render.spec.ts
#   → 2 passed / 2 skipped
```

### 2.4 真模型档（`@live` ✓ ✓）

```bash
cd frontend && npm run test:e2e:live -- -g "多行 reason"
#   → 1 passed (2.9m)
```
⚠️ **只跑了这一条** ✓ ✓ —— 全量 live 会再跑两次真模型评分 ✓ ✗ → 白烧配额 ✓ ✗
→ 本单只需要「真模型的多行 reason」这一条 ✓ ✓。

---

## 三、三件事各自**看到了什么**

### 3.1 多行 reason 真的分行显示 ✓ ✓

**真浏览器（Playwright + 系统 Edge，1440×1000）✓ ✓。**

断言方式（**不是** `getComputedStyle` 单点断言 ✓ ✓ —— 那是 jsdom 会假绿的那条路 ✓ ✗）：

1. `white-space` 计算值 == `pre-line` ✓ ✓；
2. `Range.getClientRects().length` ≥ 2 —— **浏览器实际排出来的行盒数** ✓ ✓；
3. 元素高度 > 单行行高 × 1.5 ✓ ✓；
4. **决定性的一条** ✓ ✓：**换行符后面那个字落在内容区左边** ✓ ✓
   （`pre-line` → 它在下一行的行首 ✓ ✓；没 `pre-line` → 换行符被折成空格 ✓ ✗ → 它在上一行中间 ✓ ✗）
   → 这条把「文字太长自己折行」这个假阳性排掉了 ✓ ✓。

实测输出（默认档，桩模型）：

```
✓ 多行 reason：3 行 / 高 41.59375px（单行 20.8px）/ white-space=pre-line
  文本首行：模型推理：桩模型：采纳 E01，逐条核对了候选证据
```

实测输出（**真模型** ✓ ✓，`@live` 档）：

```
✓ 真模型多行 reason：3 行 / white-space=pre-line / 简历中未找到相关描述，可展开查看检索范围
```

⚠️ **注意** ✓ ✓ —— 真模型这一条的多行来自
「简历中未找到相关描述，可展开查看检索范围」**+\n+** 「检索范围内找到 N 条相关经历，但都不足以证明本条要求」
（`compose_reason` 的 `rejected_count` 分支 ✓ ✓）✓ ✓。
真模型**模型推理**那类条目的 reason 也是多行 ✓ ✓
（库里能看到「模型推理：E01 …\n有明确证据支持：…」✓ ✓）✓ ✓ —— 但**本次断言抓到的是第一条多行的** ✓ ✓。

截图 ✓ ✓：
- `.superpowers/sdd/shots/normal/judge-reason-multiline.png`
- `.superpowers/sdd/shots/live/live-judge-reason-multiline.png`
（⚠️ **不提交图片** ✓ ✓ —— `.superpowers/sdd/` 整个被 gitignore ✓ ✓）

### 3.2 降级标记看得见 ✓ ✓

**真浏览器 ✓ ✓。** 断言：`STUB_JUDGING_FAIL=1` 那档 → 报告里出现 `.judge-fallback` 元素 ✓ ✓，
数量 == 判定条数 ✓ ✓，文案含「降级」✓ ✓。

```
✓ 降级标记 6 条（判定 6 条），首条：降级：模型判定失败，本条按规则匹配得出
```

后端那一侧也对得上 ✓ ✓（查库）✓ ✓：

```
(8,'R01', source_span ok, search_trace.fallback_error = "模型判定失败，本条按规则匹配得出")
…（R02–R07 同上）
```

⚠️ **怎么造出来的** ✓ ✓ —— 新增两个**环境变量开关** ✓ ✓（**默认全关** ✓ ✓）✓ ✓：
`STUB_JUDGING_FAIL=1` → 桩模型在**判定阶段**返回 HTTP 500 ✓ ✓
→ 后端真的抛异常 ✓ ✓ → 走**真的兜底路径** ✓ ✓ → 轨迹里落 `fallback_error` ✓ ✓。
（不是往库里塞假报告 ✓ ✓ —— 顺带把后端的兜底标记逻辑也验了 ✓ ✓。）

截图 ✓ ✓：`.superpowers/sdd/shots/judging-fail/fallback-markers.png`

### 3.3 顶部告警文案按「有无被标记的条目」分别显示 ✓ ✓

**真浏览器 ✓ ✓。** 告警选择器：`.block-alert` + 文本「本次部分结论基于规则匹配」✓ ✓。

**① 有被标记的条目**（`STUB_JUDGING_FAIL=1` 档 ✓ ✓）：

```
✓ 降级告警：本次部分结论基于规则匹配（模型调用失败或超预算），已标注受影响的条目。
```
→ **含**「已标注受影响的条目」✓ ✓（断言用 `toContain` ✓ ✓）。

**② 一条都没有**（`STUB_STRUCTURING_FAIL=1` 档 ✓ ✓ —— 结构化失败 → `degraded=true` ✓ ✓
→ 但判定是模型跑出来的 ✓ ✓ → **没有逐条降级标记** ✓ ✓）：

```
✓ 降级告警（无标记）：本次部分结论基于规则匹配（模型调用失败或超预算）。
```
→ **不含**那半句 ✓ ✓（断言用 `not.toContain` ✓ ✓）✓ ✓。

截图 ✓ ✓：`.superpowers/sdd/shots/structuring-fail/fallback-alert-no-marks.png`

**③ 默认档（一切正常）** ✓ ✓ → 报告里**既没有**逐条降级标记，**也没有**顶部降级告警 ✓ ✓
（断言 `.judge-fallback` 计数 0 ✓ ✓、降级告警计数 0 ✓ ✓）。

---

## 四、哪些是**真浏览器**验的、哪些是 vitest/jsdom 验的

| 事项 | 怎么验的 | 说明 |
|---|---|---|
| 多行 reason 分行 | ✅ **真浏览器**（Playwright + 系统 Edge） | 行盒数 / 高度 / 换行符落点 —— **不是** `getComputedStyle` 断言 ✓ ✓ |
| 降级标记可见 | ✅ **真浏览器** | 元素可见 + 数量 + 文案 ✓ ✓ |
| 顶部告警文案 | ✅ **真浏览器** | `toContain` / `not.toContain` ✓ ✓ |
| 后端兜底落 `fallback_error` | ✅ **真浏览器 + 查库**（MySQL `AIJM_V31_E2E`） | `judgements.search_trace` ✓ ✓ |
| 后端单测 | ✅ **pytest**（535 passed ✓ ✓） | `stub_fixtures.py` 改动没打破任何一条 ✓ ✓ |
| **vitest / jsdom** | ⛔ **没有用** | 本单这三件事 **jsdom 一个都测不出来** ✓ ✗ → **没有拿 vitest 的绿当证据** ✓ ✓ |

⚠️ **说明** ✓ ✓ —— 仓库里**没有**为这三件事新增 vitest 用例 ✓ ✓
→ 因为 jsdom 不加载 SFC 的 `<style>` ✓ ✗ → `getComputedStyle` 会**假绿** ✓ ✗
→ 加了反而是**假证据** ✓ ✗。

---

## 五、这一单改了哪些文件

| 文件 | 改了什么 |
|---|---|
| `backend/exp/stub_fixtures.py` | **加失败开关** ✓ ✓：`STUB_JUDGING_FAIL` / `STUB_STRUCTURING_FAIL` + `failing_stages()` + `STAGE_BY_SCHEMA` ✓ ✓（**默认全关** ✓ ✓）✓ ✓ |
| `backend/exp/stub_llm_server.py` | **一行钩子** ✓ ✓：认完阶段 → 命中开关就返回 HTTP 500 ✓ ✓（⚠️ 任务书只列了 `stub_fixtures.py` ✓ ✗ → 但**必须在这里挂** ✓ ✓ → 桩服务才会**真的失败** ✓ ✓ → 否则「失败」只是「返回了坏 JSON」✓ ✗ → 走的不是同一条兜底路径 ✓ ✗）✓ ✓ |
| `frontend/e2e/report-render.spec.ts` | **新增** ✓ ✓：本单的四条断言 + 三个档的分支 ✓ ✓ |
| `frontend/e2e/live.spec.ts` | **新增一条** ✓ ✓：真模型的多行 reason ✓ ✓ |

⚠️ **开关的影响面** ✓ ✓ —— 只影响 **HTTP 桩服务** ✓ ✓；
进程内的 `StubLLM`（`seed_e2e.py` 用的那份）**不受影响** ✓ ✓
→ **种子报告不会变形** ✓ ✓ → 别的用例不会跟着红 ✓ ✓
→ **默认档 e2e 与 CI 的行为一个字都没变** ✓ ✓（§二.2 的 14 passed 就是证据 ✓ ✓）。

---

## 六、发现的真问题

### 6.1 产品代码：**没有发现 bug** ✓ ✓ —— 一行没改 ✓ ✓

### 6.2 但有两条**要记着**的事 ✓ ✓

**① e2e 侧的坑（已在本单修掉，是测试的坑，不是产品的坑）** ✓ ✓

`waitForLoadState('networkidle')` **不等于**「报告渲染完了」✓ ✗
—— 报告是**组件挂载后**才发的那次请求 ✓ ✗ → `networkidle` 可能**先**满足 ✓ ✗
→ 后面 `count()` 拿到 0 ✓ ✗
→ **断言「没有降级标记」会假绿** ✓ ✗（页面还没画出来，当然是 0 ✓ ✗）。

→ 本单的 spec 里**显式等 `.judge-row` 出现**再断言 ✓ ✓
→ 「没有」才是真的没有 ✓ ✓。**别的 e2e 如果要断言「页面上没有某东西」，得照这个来** ✓ ✓。

**② PRD N2「无定位不展示」的副作用 —— 降级标记的覆盖面 < 实际降级范围** ✓ ✓

⚠️ **实测** ✓ ✓ —— `STUB_JUDGING_FAIL=1` 那档：
库里 **7 条**判定**全都**带 `fallback_error` ✓ ✓，但报告页只显示 **6 条** ✓ ✓
→ 少的那条（R07）`source_span` 定位不到 → **按 PRD N2 不展示** ✓ ✓
→ **它的降级标记用户也看不到** ✓ ✗。

→ 这**不是代码 bug** ✓ ✓（是 PRD 的取舍 ✓ ✓）✓ ✓
→ 但**报告结论要说清楚** ✓ ✓：**「页面上看到的降级标记条数 ≠ 实际降级条数」** ✓ ✓。

**③ JD 正文必须用桩模型那份，否则报告里几乎什么都看不到** ✓ ✓

桩模型返回的固定要求带 `quote` ✓ ✓ → 后端按 quote **在 JD 原文里定位** ✓ ✓
→ JD 换了 → quote 定位不到 → `source_span` 为空 ✓ ✗ → **那一条不展示** ✓ ✗
→ 第一次跑时 7 条里只有 **1 条**显示 ✓ ✗（用 flow.spec 那份 JD ✓ ✗）✓ ✗。
→ 本单的 spec 改用桩模型那份 JD 正文 ✓ ✓ → 6/7 可见 ✓ ✓。

---

## 七、遗留 / 未验

1. **`sampling_fallback_error` 单独出现时的渲染：未单独验** ✓ ✗
   → UI 读的是**同一个** `fallbackText()`（`fallback_error || sampling_fallback_error`）✓ ✓
   → 而判定失败那档的 API 响应里**两个键都在** ✓ ✓（实测见过 ✓ ✓）✓ ✓
   → 但「主判定成功、只有采样轮失败」这个组合**没造出来**（需要只让采样轮失败）✓ ✗ → **未验** ✓ ✓。
2. **降级路径没进 CI** ✓ ✗ —— CI 只跑默认档 ✓ ✓
   → 建议后续在 `.github/workflows/ci.yml` 加一步
   `STUB_JUDGING_FAIL=1 npx playwright test e2e/report-render.spec.ts` ✓ ✓
   （本单**没动** CI 配置 —— 任务书没列 ✓ ✓ → 留给下一单决定 ✓ ✓）。
3. **窄视口 / 移动端下的分行：未验** ✓ ✗ —— e2e 固定 1440×1000 ✓ ✓。
4. **真模型的「模型推理」那类多行 reason：没有单独断言** ✓ ✗
   → 本次抓到的是 `rejected_count` 分支那条 ✓ ✓
   → 「模型推理：…\n…」那种形状在**库里确认存在** ✓ ✓，但**没在浏览器里量过行数** ✓ ✗ → **未验** ✓ ✓。
5. **`.superpowers/sdd/progress.md` 有别人的未提交改动** ✓ ✓ → 本单**没碰** ✓ ✓。
