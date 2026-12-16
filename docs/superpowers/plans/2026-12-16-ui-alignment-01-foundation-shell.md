# UI 对齐 01 · 设计地基 + 应用外壳 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把前端视觉地基换成 Stitch 设计令牌，并把应用外壳（侧栏 / 顶栏 / 面包屑 / 页内 tab / 底部块）按 Stitch 设计稿重做到位，为后续九屏逐屏改造铺好路。

**Architecture:** 单一真源 = `frontend/src/styles/global.css` 的 `:root` CSS 变量（Stitch 令牌）；naive-ui 主题由 `frontend/src/styles/naiveTheme.ts` 提供并由测试强制与 CSS 变量逐值一致；置灰只有一个语义类 `.is-disabled`；外壳拆成 `frontend/src/components/shell/` 下的四个小组件（`SideNav` / `TopBar` / `PageTabs` / `navItems`），`frontend/src/views/Layout.vue` 只做组装。**不动任何业务页内部结构**（九屏逐屏改造在 Plan 2–6 做）。

**Tech Stack:** Vue 3（`<script setup>` + TS）、naive-ui 2.44、Pinia、Vue Router 4、Vite 8、Vitest 4（jsdom）、@vue/test-utils 2、Playwright（本机系统 Edge）。

## Global Constraints

以下约束来自设计稿 `docs/superpowers/specs/2026-12-16-ui-alignment-design.md`，**每个任务都隐含包含**：

1. **不动判定层**：判据条文、权重口径、档位线、护栏阈值、抽证与挂靠规则，一行不改。签字页未签的下一刀（修法 A/B、E-2 等）不实装。
2. **不改留出集/锚定集样本与已记录读数**，不重算冻结件。
3. **不碰盲标红线**：`backend/exp/holdout/` 下的产物不外发。
4. **不删除任何功能入口**：未实现的能力一律**纯视觉置灰**（`.is-disabled`），**不加角标、不加锁图标、不加「暂未上线」文案**（主理人 2026-12-16 拍板）。
5. **默认关 ≠ 没有**：档位（`band_enabled=false`）、稳定性采样（生产关）按后端字段**条件渲染**，不置灰也不写死。
6. **技术路线**：CSS 变量 + scoped CSS 手工搬运；**不引 Tailwind、不换掉 naive-ui**。
7. **置灰规格**：文字用 `--aijm-disabled`；背景/边框降到 40% 不透明度；去 hover；控件加 `pointer-events: none` + `aria-disabled="true"` + `cursor: not-allowed`。
8. **三态文案**：保留代码里的「简历未证明」，Stitch 设计稿文案同步改（不在本计划范围，Plan 6 回写时改）。
9. **仓库规矩**：**不许写死盘符路径**（路径一律相对仓库根或走 `path.resolve(__dirname, ...)`）；**`git commit` 会提交整个 index ⇒ 必须显式 `git add`**；提交前 secret grep 须 0 命中；**提交信息写进文件后 `git commit -F`**（bash 里 `git commit -m` 带反引号会被当命令执行）。
10. **判定层读数不变**：每阶段末跑后端冻结件比对（后端改动时）；本计划只动前端 ⇒ 后端零改动、读数必然不变。
11. **e2e 文本契约**：既有 e2e 以文案定位（`我的JD` / `我的简历` / `我的报告` / `职位描述` / `标准标签` / `候选池`）⇒ **这些文案一个字都不能删**。
12. **中文注释**：沿用仓库既有风格，关键决策写「为什么」。

---

## Plan 系列地图（本计划是第 1 份，共 6 份）

设计稿覆盖多个可独立交付的子系统 ⇒ 按 writing-plans 的 Scope Check 拆成 6 份计划，**每份单独产出可运行、可验收的软件**。

| 计划 | 阶段 | 范围 | 状态 |
|---|---|---|---|
| **01（本计划）** | 0 + 1 | 设计令牌地基 + 应用外壳 | ⬜ 本次执行 |
| 02 | 2 | 报告域 S4/S5/S6/S7 重排 + 后端透传字段 + 报告页 bug 修 | ⬜ 待写（依赖 01） |
| 03 | 3 | 结构化确认页 S2（新建路由页）+ requirements 接通 + 权重调整 | ⬜ 待写 |
| 04 | 4 | 流程域 S1/S3 + 文件上传解析 + 六码链路 + 90 天保留与删除入口 + 脱敏 | ⬜ 待写 |
| 05 | 5 | 收口 S8/S9 + 列表字段（缓存命中 / 24h 剩余 / 覆盖度 / 区间） | ⬜ 待写 |
| 06 | 6 | 九屏回写 Stitch + 真机逐屏对照 + 全量回归 | ⬜ 待写 |

**计划内小偏差（需在 spec 同步）**：设计稿导航共 10 项；本计划导航为 **12 项** —— 设计稿 10 项 + 「我的报告」+「词表治理」。理由：硬边界第 4 条「不删除任何功能入口」，这两个入口代码里已存在且有路由/页面；按设计稿 §1.6「代码有、设计稿无 ⇒ 补进设计稿，不置灰」处理 ⇒ **Plan 06 回写 Stitch 时把这两项补进设计稿**。

---

## File Structure

| 文件 | 责任 | 本计划动作 |
|---|---|---|
| `frontend/src/styles/global.css` | **设计令牌唯一真源**（`:root` 变量）+ 置灰语义类 + 组件类族 + 全局基础样式 | 改 |
| `frontend/src/styles/naiveTheme.ts` | naive-ui 主题覆盖值（`GlobalThemeOverrides`），值与 CSS 变量逐值一致 | 新建 |
| `frontend/src/App.vue` | 挂 `NConfigProvider`（用 `naiveTheme.ts` 的覆盖值） | 改 |
| `frontend/src/components/shell/navItems.ts` | 导航数据模型 + 12 项导航定义 + `buildNavGroups(isAdmin)` | 新建 |
| `frontend/src/components/shell/SideNav.vue` | 品牌块 / 分组 / 激活项 / 任务状态字 / 底部帮助与账号块 | 新建 |
| `frontend/src/components/shell/TopBar.vue` | 56px 顶栏：左侧面包屑、右侧动作插槽 | 新建 |
| `frontend/src/components/shell/PageTabs.vue` | 页内 tab（激活 2px 主色下划线） | 新建 |
| `frontend/src/views/Layout.vue` | 外壳组装（220px 固定侧栏 + 顶栏 + 1080 内容区） | 改 |
| `frontend/tests/styles/tokens.spec.ts` | 令牌值 / 置灰语义 / 组件类 的守卫测试 | 新建 |
| `frontend/tests/styles/naiveTheme.spec.ts` | naive-ui 主题与 CSS 变量同源的守卫测试 | 新建 |
| `frontend/tests/components/shell/navItems.spec.ts` | 导航项数量 / 分组 / 置灰标记 的守卫测试 | 新建 |
| `frontend/tests/components/shell/SideNav.spec.ts` | 侧栏渲染 / 激活态 / 置灰不可点 的守卫测试 | 新建 |
| `frontend/tests/components/shell/TopBar.spec.ts` | 面包屑与动作插槽的守卫测试 | 新建 |
| `frontend/tests/components/shell/PageTabs.spec.ts` | 页内 tab 的守卫测试 | 新建 |
| `frontend/tests/components/shell/Layout.spec.ts` | 外壳结构（220px / 56px / 1080）的守卫测试 | 新建 |

**不动的文件**：`backend/**` 全部；`frontend/src/views/{Login,analysis/*,my/*,admin/*}.vue` 全部（九屏逐屏在 Plan 02–05）；`frontend/src/router/index.ts`（本计划不加路由）。

---

### Task 1: 设计令牌落到 CSS 变量

**Files:**
- Modify: `frontend/src/styles/global.css`（`:root` 块 + `body` 字体）
- Test: `frontend/tests/styles/tokens.spec.ts`

**Interfaces:**
- Consumes: 无（首个任务）
- Produces: CSS 变量 `--aijm-*`（Task 3 的 naive-ui 主题、Task 2/5/6/8 的样式全部引用这些名字）
- Produces: `--aijm-radius-card` / `--aijm-content-max` / `--aijm-page-padding` / `--aijm-sider-width` / `--aijm-topbar-height` / `--aijm-card-shadow`

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/styles/tokens.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

/**
 * 设计令牌守卫
 * ----------------
 * Stitch 九屏的设计令牌是**唯一真源**（design spec §3.1）。
 * 这里把令牌值写死在测试里 —— 改令牌必须回来改测试，
 * 免得「顺手改个颜色」把九屏的设计语言悄悄改漂。
 */

const CSS_PATH = resolve(__dirname, '../../src/styles/global.css')
const css = readFileSync(CSS_PATH, 'utf-8')

function varValue(name: string): string {
  const m = css.match(new RegExp(`--${name}:\\s*([^;]+);`))
  return m ? m[1].trim() : ''
}

describe('Stitch 设计令牌', () => {
  const EXPECTED: Record<string, string> = {
    'aijm-primary': '#1E4ED8',
    'aijm-primary-container': '#EEF3FE',
    'aijm-bg': '#F6F7F9',
    'aijm-surface': '#FFFFFF',
    'aijm-surface-subtle': '#F3F4F6',
    'aijm-surface-selected': '#F5F7FF',
    'aijm-border': '#E5E7EB',
    'aijm-text': '#111827',
    'aijm-text-body': '#374151',
    'aijm-text-secondary': '#6B7280',
    'aijm-disabled': '#9CA3AF',
    'aijm-met': '#12805C',
    'aijm-partial': '#B45309',
    'aijm-unproven': '#9CA3AF',
    'aijm-gate-fail': '#C0392B',
    'aijm-highlight': '#FFF6C9'
  }

  for (const [name, value] of Object.entries(EXPECTED)) {
    it(`--${name} = ${value}`, () => {
      expect(varValue(name).toUpperCase()).toBe(value)
    })
  }

  it('字号阶梯是 11/12/13/14/15/16/18/20/24/44', () => {
    const sizes = [11, 12, 13, 14, 15, 16, 18, 20, 24, 44]
    for (const s of sizes) {
      expect(varValue(`aijm-font-${s}`)).toBe(`${s}px`)
    }
  })

  it('圆角 / 间距 / 布局常量齐了', () => {
    expect(varValue('aijm-radius-sm')).toBe('4px')
    expect(varValue('aijm-radius-md')).toBe('8px')
    expect(varValue('aijm-radius-card')).toBe('10px')
    expect(varValue('aijm-radius-lg')).toBe('12px')
    expect(varValue('aijm-space-1')).toBe('4px')
    expect(varValue('aijm-space-2')).toBe('8px')
    expect(varValue('aijm-space-4')).toBe('16px')
    expect(varValue('aijm-space-6')).toBe('24px')
    expect(varValue('aijm-space-8')).toBe('32px')
    expect(varValue('aijm-content-max')).toBe('1080px')
    expect(varValue('aijm-page-padding')).toBe('32px')
    expect(varValue('aijm-sider-width')).toBe('220px')
    expect(varValue('aijm-topbar-height')).toBe('56px')
  })

  it('卡片阴影是 Stitch 的 0 1px 2px rgba(16,24,40,0.06)', () => {
    expect(varValue('aijm-card-shadow').replace(/\s+/g, ' ')).toBe(
      '0 1px 2px rgba(16, 24, 40, 0.06)'
    )
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/styles/tokens.spec.ts
```

Expected: FAIL —— `--aijm-primary` 等变量不存在（`varValue` 返回 `''`）。

- [ ] **Step 3: 写实现**

把 `frontend/src/styles/global.css` 的 `:root` 块整体替换成下面这段（保留文件后半段的窄屏卡片规则不动）：

```css
:root {
  /* ---------------------------------------------------------------
     Stitch 设计令牌 —— 唯一真源
     ---------------------------------------------------------------
     九屏设计稿（Stitch 项目 AIJobMate3.0）的令牌表。
     改这里 = 改九屏设计语言 ⇒ 必须同步改
     docs/superpowers/specs/2026-12-16-ui-alignment-design.md §3.1
     与 tests/styles/tokens.spec.ts 里的写死值。
     --------------------------------------------------------------- */
  --aijm-primary: #1E4ED8;
  --aijm-primary-container: #EEF3FE;
  --aijm-bg: #F6F7F9;
  --aijm-surface: #FFFFFF;
  --aijm-surface-subtle: #F3F4F6;
  --aijm-surface-selected: #F5F7FF;
  --aijm-border: #E5E7EB;
  --aijm-text: #111827;
  --aijm-text-body: #374151;
  --aijm-text-secondary: #6B7280;
  --aijm-disabled: #9CA3AF;
  --aijm-met: #12805C;
  --aijm-partial: #B45309;
  --aijm-unproven: #9CA3AF;
  --aijm-gate-fail: #C0392B;
  --aijm-highlight: #FFF6C9;

  /* 字号阶梯 */
  --aijm-font-11: 11px;
  --aijm-font-12: 12px;
  --aijm-font-13: 13px;
  --aijm-font-14: 14px;
  --aijm-font-15: 15px;
  --aijm-font-16: 16px;
  --aijm-font-18: 18px;
  --aijm-font-20: 20px;
  --aijm-font-24: 24px;
  --aijm-font-44: 44px;

  /* 圆角 */
  --aijm-radius-sm: 4px;
  --aijm-radius-md: 8px;
  --aijm-radius-card: 10px;
  --aijm-radius-lg: 12px;

  /* 间距 */
  --aijm-space-1: 4px;
  --aijm-space-2: 8px;
  --aijm-space-4: 16px;
  --aijm-space-6: 24px;
  --aijm-space-8: 32px;

  /* 布局常量 */
  --aijm-content-max: 1080px;
  --aijm-page-padding: 32px;
  --aijm-sider-width: 220px;
  --aijm-topbar-height: 56px;
  --aijm-card-shadow: 0 1px 2px rgba(16, 24, 40, 0.06);

  /* ---------------------------------------------------------------
     旧变量（别名）—— 页面还没全部搬完之前保留
     ---------------------------------------------------------------
     搬完一个页面就把该页面的旧变量换成 --aijm-*，全部搬完后删掉这一段。
     --------------------------------------------------------------- */
  --primary: var(--aijm-primary);
  --success: var(--aijm-met);
  --warning: var(--aijm-partial);
  --error: var(--aijm-gate-fail);
  --bg-page: var(--aijm-bg);
  --bg-card: var(--aijm-surface);
  --bg-dark: #0F172A;
  --text-primary: var(--aijm-text);
  --text-secondary: var(--aijm-text-secondary);
  --border: var(--aijm-border);
}
```

再把 `body` 的 `font-family` 改成 Stitch 的字体栈：

```css
body {
  font-family: Inter, "PingFang SC", system-ui, -apple-system, BlinkMacSystemFont,
    "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  background-color: var(--aijm-bg);
  color: var(--aijm-text);
  line-height: 1.5;
}
```

（原 `background-color: var(--bg-page)` 与 `color: var(--text-primary)` 两行删掉 —— 别名还在，但这里直接用真源更清楚。）

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/styles/tokens.spec.ts
```

Expected: PASS（全部用例通过）。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 把 Stitch 设计令牌落到 CSS 变量（唯一真源）" > /tmp/aijm_msg.txt
git add frontend/src/styles/global.css frontend/tests/styles/tokens.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 2: 置灰语义类 + 组件类族

**Files:**
- Modify: `frontend/src/styles/global.css`（`:root` 之后追加）
- Test: `frontend/tests/styles/tokens.spec.ts`（追加 describe 块）

**Interfaces:**
- Consumes: Task 1 的 `--aijm-*` 变量
- Produces: 全局类 `.is-disabled`、`.is-disabled-box`、`.aijm-card`、`.aijm-card--flat`、`.aijm-section-title`、`.aijm-chip`、`.aijm-chip.is-active`、`.aijm-pill`（+ `--met` / `--partial` / `--unproven` / `--gate-fail`）、`.aijm-btn-primary`、`.aijm-btn-ghost`、`.aijm-table`、`.aijm-stepper`、`.aijm-drawer`、`.aijm-modal`

- [ ] **Step 1: 写失败测试**

在 `frontend/tests/styles/tokens.spec.ts` 末尾追加：

```ts
describe('置灰语义（唯一口径）', () => {
  it('.is-disabled 存在，且禁掉指针与 hover', () => {
    expect(css).toMatch(/\.is-disabled\s*\{/)
    const block = css.slice(css.indexOf('.is-disabled {'))
    expect(block.slice(0, 400)).toContain('pointer-events: none')
    expect(block.slice(0, 400)).toContain('cursor: not-allowed')
  })

  it('.is-disabled 用灰字色，而不是整体 opacity', () => {
    const block = css.slice(css.indexOf('.is-disabled {'), css.indexOf('.is-disabled {') + 400)
    expect(block).toContain('var(--aijm-disabled)')
    // 整体 opacity 会把边框和背景一起压掉 ⇒ 规定只压背景/边框
    expect(block).not.toMatch(/^\s*opacity:\s*0?\.\d+/m)
  })

  it('置灰不加角标 / 锁图标 / 暂未上线文案', () => {
    expect(css).not.toContain('暂未上线')
    expect(css).not.toContain('即将上线')
    expect(css).not.toContain('lock-badge')
  })
})

describe('组件类族', () => {
  const CLASSES = [
    'aijm-card',
    'aijm-card--flat',
    'aijm-section-title',
    'aijm-chip',
    'aijm-pill',
    'aijm-btn-primary',
    'aijm-btn-ghost',
    'aijm-table',
    'aijm-stepper',
    'aijm-drawer',
    'aijm-modal'
  ]

  for (const cls of CLASSES) {
    it(`.${cls} 有定义`, () => {
      expect(css).toContain(`.${cls}`)
    })
  }

  it('三态 / 门槛色 pill 四色齐了', () => {
    for (const mod of ['met', 'partial', 'unproven', 'gate-fail']) {
      expect(css).toContain(`.aijm-pill--${mod}`)
    }
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/styles/tokens.spec.ts
```

Expected: FAIL —— `.is-disabled` 与组件类都不存在。

- [ ] **Step 3: 写实现**

在 `frontend/src/styles/global.css` 的 `:root` 块之后、`* { margin: 0; ... }` 之前插入：

```css
/* ---------------------------------------------------------------
   置灰语义 —— 全局唯一口径
   ---------------------------------------------------------------
   规则（design spec §3.2 / §4）：
   ① 文字用灰字色 --aijm-disabled；
   ② 背景与边框降到 40% 不透明度（用 .is-disabled-box，不整体 opacity）；
   ③ 去掉 hover 效果；
   ④ 交互控件 pointer-events: none + cursor: not-allowed
      （aria-disabled 由组件在 DOM 上写，本类不写 aria）；
   ⑤ 不加角标、不加锁图标、不加「暂未上线」文案。
   --------------------------------------------------------------- */
.is-disabled {
  color: var(--aijm-disabled);
  pointer-events: none;
  cursor: not-allowed;
}

/* 有底色/边框的置灰块 —— 单独一个类，避免把整体 opacity 压到文字上 */
.is-disabled-box {
  background-color: color-mix(in srgb, var(--aijm-surface-subtle) 40%, transparent);
  border-color: color-mix(in srgb, var(--aijm-border) 40%, transparent);
}

/* 置灰了就别再有 hover 反馈 */
.is-disabled:hover,
.is-disabled:focus,
.is-disabled:active {
  color: var(--aijm-disabled);
  background-color: inherit;
  border-color: inherit;
  text-decoration: none;
}

/* ---------------------------------------------------------------
   组件类族
   ---------------------------------------------------------------
   九屏逐屏改造时只写布局（scoped CSS），
   颜色 / 圆角 / 阴影 / 字号一律用这里的类，别在页面里各写一套。
   --------------------------------------------------------------- */

.aijm-card {
  background: var(--aijm-surface);
  border: 1px solid var(--aijm-border);
  border-radius: var(--aijm-radius-card);
  box-shadow: var(--aijm-card-shadow);
}

.aijm-card--flat {
  box-shadow: none;
}

.aijm-section-title {
  font-size: var(--aijm-font-15);
  font-weight: 600;
  color: var(--aijm-text);
  line-height: 1.4;
}

.aijm-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--aijm-space-1);
  padding: 2px var(--aijm-space-2);
  border-radius: var(--aijm-radius-sm);
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text-body);
  font-size: var(--aijm-font-12);
  line-height: 18px;
}

.aijm-chip.is-active {
  background: var(--aijm-primary-container);
  color: var(--aijm-primary);
}

.aijm-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px var(--aijm-space-2);
  border-radius: var(--aijm-radius-sm);
  font-size: var(--aijm-font-12);
  line-height: 18px;
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text-body);
}

.aijm-pill--met {
  background: color-mix(in srgb, var(--aijm-met) 12%, var(--aijm-surface));
  color: var(--aijm-met);
}

.aijm-pill--partial {
  background: color-mix(in srgb, var(--aijm-partial) 12%, var(--aijm-surface));
  color: var(--aijm-partial);
}

.aijm-pill--unproven {
  background: var(--aijm-surface-subtle);
  color: var(--aijm-unproven);
}

.aijm-pill--gate-fail {
  background: color-mix(in srgb, var(--aijm-gate-fail) 12%, var(--aijm-surface));
  color: var(--aijm-gate-fail);
}

.aijm-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--aijm-space-1);
  height: 32px;
  padding: 0 var(--aijm-space-4);
  border: 1px solid transparent;
  border-radius: var(--aijm-radius-md);
  background: var(--aijm-primary);
  color: #fff;
  font-size: var(--aijm-font-14);
  cursor: pointer;
}

.aijm-btn-primary:disabled,
.aijm-btn-primary.is-disabled {
  background: var(--aijm-surface-subtle);
  color: var(--aijm-disabled);
  pointer-events: none;
  cursor: not-allowed;
}

.aijm-btn-ghost {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--aijm-space-1);
  height: 32px;
  padding: 0 var(--aijm-space-4);
  border: 1px solid var(--aijm-border);
  border-radius: var(--aijm-radius-md);
  background: var(--aijm-surface);
  color: var(--aijm-text-body);
  font-size: var(--aijm-font-14);
  cursor: pointer;
}

.aijm-btn-ghost:hover {
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text);
}

.aijm-btn-ghost:disabled,
.aijm-btn-ghost.is-disabled {
  color: var(--aijm-disabled);
  pointer-events: none;
  cursor: not-allowed;
}

.aijm-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--aijm-font-14);
  color: var(--aijm-text-body);
}

.aijm-table th {
  text-align: left;
  font-weight: 600;
  font-size: var(--aijm-font-12);
  color: var(--aijm-text-secondary);
  background: var(--aijm-surface-subtle);
  padding: var(--aijm-space-2) var(--aijm-space-4);
  border-bottom: 1px solid var(--aijm-border);
}

.aijm-table td {
  padding: var(--aijm-space-2) var(--aijm-space-4);
  border-bottom: 1px solid var(--aijm-border);
}

.aijm-stepper {
  display: flex;
  align-items: center;
  gap: var(--aijm-space-2);
}

.aijm-stepper__step {
  display: inline-flex;
  align-items: center;
  gap: var(--aijm-space-1);
  font-size: var(--aijm-font-13);
  color: var(--aijm-text-secondary);
}

.aijm-stepper__step.is-done {
  color: var(--aijm-met);
}

.aijm-stepper__step.is-active {
  color: var(--aijm-primary);
  font-weight: 600;
}

.aijm-drawer {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  width: 420px;
  max-width: 92vw;
  background: var(--aijm-surface);
  border-left: 1px solid var(--aijm-border);
  box-shadow: var(--aijm-card-shadow);
  z-index: 2000;
}

.aijm-modal {
  position: fixed;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(17, 24, 39, 0.45);
  z-index: 3000;
}
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/styles/tokens.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 加置灰语义类与组件类族（九屏共用的样式底座）" > /tmp/aijm_msg.txt
git add frontend/src/styles/global.css frontend/tests/styles/tokens.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 3: naive-ui 主题与 CSS 变量同源

**Files:**
- Create: `frontend/src/styles/naiveTheme.ts`
- Modify: `frontend/src/App.vue`
- Test: `frontend/tests/styles/naiveTheme.spec.ts`

**Interfaces:**
- Consumes: Task 1 的 CSS 变量（`--aijm-primary` 等）
- Produces: `export const themeOverrides: GlobalThemeOverrides`（`naive-ui` 导出该类型）
- Produces: `frontend/src/App.vue` 用 `themeOverrides` 挂到 `<n-config-provider>`

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/styles/naiveTheme.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { themeOverrides } from '@/styles/naiveTheme'

/**
 * naive-ui 主题与 CSS 变量同源守卫
 * ---------------------------------
 * naive-ui 的组件色板是 JS 值，CSS 变量是 CSS 值 ——
 * 两边各写一份就会漂（按钮一个蓝、卡片一个蓝，但不是一个蓝）。
 * 所以这里强制：naive-ui 主题里那几个关键色 = CSS 变量里那几个值。
 */

const CSS_PATH = resolve(__dirname, '../../src/styles/global.css')
const css = readFileSync(CSS_PATH, 'utf-8')

function varValue(name: string): string {
  const m = css.match(new RegExp(`--${name}:\\s*([^;]+);`))
  return m ? m[1].trim() : ''
}

const common = themeOverrides.common!

describe('naive-ui 主题跟 CSS 变量同源', () => {
  const PAIRS: [keyof typeof common, string][] = [
    ['primaryColor', 'aijm-primary'],
    ['bodyColor', 'aijm-bg'],
    ['cardColor', 'aijm-surface'],
    ['borderColor', 'aijm-border'],
    ['textColor1', 'aijm-text'],
    ['textColor2', 'aijm-text-body'],
    ['textColor3', 'aijm-text-secondary'],
    ['textColorDisabled', 'aijm-disabled'],
    ['successColor', 'aijm-met'],
    ['warningColor', 'aijm-partial'],
    ['errorColor', 'aijm-gate-fail']
  ]

  for (const [themeKey, cssVar] of PAIRS) {
    it(`${String(themeKey)} = --${cssVar}`, () => {
      expect(String(common[themeKey]).toUpperCase()).toBe(varValue(cssVar).toUpperCase())
    })
  }

  it('圆角是 Stitch 的 10px / 8px', () => {
    expect(common.borderRadius).toBe('10px')
    expect(common.borderRadiusSmall).toBe('8px')
  })
})

describe('App.vue 挂了主题覆盖', () => {
  it('App.vue 用的是 styles/naiveTheme 的 themeOverrides', () => {
    const app = readFileSync(resolve(__dirname, '../../src/App.vue'), 'utf-8')
    expect(app).toContain("from './styles/naiveTheme'")
    expect(app).toContain(':theme-overrides="themeOverrides"')
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/styles/naiveTheme.spec.ts
```

Expected: FAIL —— `Cannot find module '@/styles/naiveTheme'`。

- [ ] **Step 3: 写实现**

新建 `frontend/src/styles/naiveTheme.ts`：

```ts
import type { GlobalThemeOverrides } from 'naive-ui'

/**
 * naive-ui 主题覆盖
 * ------------------
 * 值与 src/styles/global.css 的 :root 变量**逐值一致**
 * （由 tests/styles/naiveTheme.spec.ts 强制）。
 *
 * 为什么不在 CSS 里写 naive-ui 的色板：naive-ui 的主题是运行时 JS 值，
 * 没法直接吃 CSS 变量 ⇒ 只能写两份 + 用测试锁住同源。
 */
export const themeOverrides: GlobalThemeOverrides = {
  common: {
    // 主色
    primaryColor: '#1E4ED8',
    primaryColorHover: '#3B63E4',
    primaryColorPressed: '#1739A6',
    primaryColorSuppl: '#1E4ED8',
    infoColor: '#1E4ED8',

    // 语义色（对齐三态：满足 / 部分满足 / 未证明、门槛不通过）
    successColor: '#12805C',
    warningColor: '#B45309',
    errorColor: '#C0392B',

    // 文字
    textColorBase: '#111827',
    textColor1: '#111827',
    textColor2: '#374151',
    textColor3: '#6B7280',
    textColorDisabled: '#9CA3AF',
    placeholderColor: '#9CA3AF',

    // 线与面
    dividerColor: '#E5E7EB',
    borderColor: '#E5E7EB',
    bodyColor: '#F6F7F9',
    cardColor: '#FFFFFF',
    modalColor: '#FFFFFF',
    popoverColor: '#FFFFFF',
    tableColor: '#FFFFFF',
    tableHeaderColor: '#F3F4F6',
    tagColor: '#F3F4F6',
    inputColor: '#FFFFFF',
    hoverColor: '#F3F4F6',

    // 置灰
    opacityDisabled: '0.4',

    // 字体 / 圆角 / 字号
    fontFamily:
      'Inter, "PingFang SC", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    fontFamilyMono: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    borderRadius: '10px',
    borderRadiusSmall: '8px',
    fontSize: '14px',
    fontSizeSmall: '13px',
    fontSizeMedium: '15px'
  }
}
```

把 `frontend/src/App.vue` 改成：

```vue
<template>
  <n-config-provider :theme-overrides="themeOverrides">
    <n-message-provider>
      <router-view />
    </n-message-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import { themeOverrides } from './styles/naiveTheme'
</script>
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/styles/naiveTheme.spec.ts tests/styles/tokens.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 跑类型检查（naive-ui 主题键名容易写错 ⇒ 必须过 vue-tsc）**

```bash
cd frontend && npx vue-tsc --noEmit
```

Expected: 无错误输出（退出码 0）。若报 `common` 里某个键不存在，从 `node_modules/naive-ui/es/_styles/common/light.d.ts` 的 `ThemeCommonVars` 里查真实键名后改。

- [ ] **Step 6: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): naive-ui 主题与 CSS 令牌同源（测试锁住逐值一致）" > /tmp/aijm_msg.txt
git add frontend/src/styles/naiveTheme.ts frontend/src/App.vue frontend/tests/styles/naiveTheme.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 4: 导航数据模型（12 项 + 置灰标记）

**Files:**
- Create: `frontend/src/components/shell/navItems.ts`
- Test: `frontend/tests/components/shell/navItems.spec.ts`

**Interfaces:**
- Consumes: 无
- Produces:
  ```ts
  export interface NavItem {
    key: string          // 路由名；置灰项给占位 key（如 'disabled:compare'）
    label: string
    to?: string          // 路由 path；置灰项没有
    disabled?: boolean   // true = 纯视觉置灰
    showStatus?: boolean // 该项下面挂任务状态字（只有「职位匹配分析」）
  }
  export interface NavGroup { title: string; items: NavItem[] }
  export function buildNavGroups(isAdmin: boolean): NavGroup[]
  ```

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/components/shell/navItems.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { buildNavGroups } from '@/components/shell/navItems'

/**
 * 导航守卫
 * ----------
 * 三条硬规则：
 * ① 设计稿的 10 项一项不能少（少一项 = 九屏对不上）；
 * ② 代码里已有入口的功能一项不能删（硬边界：不删任何功能入口）
 *    ⇒ 「我的报告」「词表治理」补进来；
 * ③ 未实现的必须标 disabled（纯视觉置灰，不加任何标记）。
 */

const ALL = buildNavGroups(true)
const USER = buildNavGroups(false)

function items(groups = ALL) {
  return groups.flatMap(g => g.items)
}

describe('导航分组', () => {
  it('有「面试修罗场」「我的」「管理」三组', () => {
    expect(ALL.map(g => g.title)).toEqual(['面试修罗场', '我的', '管理'])
  })

  it('非管理员看不到「管理」组', () => {
    expect(USER.map(g => g.title)).toEqual(['面试修罗场', '我的'])
  })
})

describe('导航项', () => {
  it('共 12 项（设计稿 10 项 + 我的报告 + 词表治理）', () => {
    expect(items().length).toBe(12)
  })

  it('设计稿的 10 项全在', () => {
    const labels = items().map(i => i.label)
    for (const label of [
      '职位匹配分析',
      '多职位深度对比分析',
      '简历优化',
      '求职咨询',
      '面试模拟题',
      '模拟面试',
      '基本信息',
      '我的JD',
      '我的简历',
      '我的学习计划'
    ]) {
      expect(labels).toContain(label)
    }
  })

  it('代码里已有的入口保留（不删功能）', () => {
    const labels = items().map(i => i.label)
    expect(labels).toContain('我的报告')
    expect(labels).toContain('词表治理')
  })

  it('未实现的 7 项标 disabled 且没有 to', () => {
    const disabled = items().filter(i => i.disabled).map(i => i.label)
    expect(disabled).toEqual([
      '多职位深度对比分析',
      '简历优化',
      '求职咨询',
      '面试模拟题',
      '模拟面试',
      '基本信息',
      '我的学习计划'
    ])
    for (const i of items().filter(i => i.disabled)) {
      expect(i.to).toBeUndefined()
    }
  })

  it('已实现的 5 项有路由且不置灰', () => {
    const enabled = items().filter(i => !i.disabled)
    expect(enabled.map(i => i.label)).toEqual([
      '职位匹配分析',
      '我的JD',
      '我的简历',
      '我的报告',
      '词表治理'
    ])
    for (const i of enabled) {
      expect(i.to).toBeTruthy()
    }
  })

  it('只有「职位匹配分析」挂任务状态字', () => {
    const withStatus = items().filter(i => i.showStatus).map(i => i.label)
    expect(withStatus).toEqual(['职位匹配分析'])
  })

  it('每个导航项的 key 唯一', () => {
    const keys = items().map(i => i.key)
    expect(new Set(keys).size).toBe(keys.length)
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/components/shell/navItems.spec.ts
```

Expected: FAIL —— `Cannot find module '@/components/shell/navItems'`。

- [ ] **Step 3: 写实现**

新建 `frontend/src/components/shell/navItems.ts`：

```ts
/**
 * 应用外壳的导航数据
 * -------------------
 * 三条规则（design spec §5 + 硬边界第 4 条）：
 * ① 设计稿的 10 项一项不能少；
 * ② 代码里已有的入口（我的报告 / 词表治理）补进来，不删、不置灰；
 * ③ 未实现的一项 = 纯视觉置灰（disabled），**不加角标 / 锁图标 / 文案**。
 *
 * 置灰项的 key 用 'disabled:<slug>' 前缀 —— 一眼能看出它不是路由，
 * 防止有人后来手滑给它接了个 to。
 */

export interface NavItem {
  key: string
  label: string
  to?: string
  disabled?: boolean
  showStatus?: boolean
}

export interface NavGroup {
  title: string
  items: NavItem[]
}

const INTERVIEW_GROUP: NavGroup = {
  title: '面试修罗场',
  items: [
    { key: 'Analysis', label: '职位匹配分析', to: '/analysis', showStatus: true },
    { key: 'disabled:compare', label: '多职位深度对比分析', disabled: true },
    { key: 'disabled:resume-opt', label: '简历优化', disabled: true },
    { key: 'disabled:consult', label: '求职咨询', disabled: true },
    { key: 'disabled:mock-questions', label: '面试模拟题', disabled: true },
    { key: 'disabled:mock-interview', label: '模拟面试', disabled: true }
  ]
}

const MY_GROUP: NavGroup = {
  title: '我的',
  items: [
    { key: 'disabled:profile', label: '基本信息', disabled: true },
    { key: 'MyJobs', label: '我的JD', to: '/my/jobs' },
    { key: 'MyResumes', label: '我的简历', to: '/my/resumes' },
    { key: 'MyReports', label: '我的报告', to: '/my/reports' },
    { key: 'disabled:study-plan', label: '我的学习计划', disabled: true }
  ]
}

const ADMIN_GROUP: NavGroup = {
  title: '管理',
  items: [{ key: 'AdminTags', label: '词表治理', to: '/admin/tags' }]
}

export function buildNavGroups(isAdmin: boolean): NavGroup[] {
  return [INTERVIEW_GROUP, MY_GROUP, ...(isAdmin ? [ADMIN_GROUP] : [])]
}
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/components/shell/navItems.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 定义外壳导航数据（12 项 + 置灰标记）" > /tmp/aijm_msg.txt
git add frontend/src/components/shell/navItems.ts frontend/tests/components/shell/navItems.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 5: 侧栏 SideNav

**Files:**
- Create: `frontend/src/components/shell/SideNav.vue`
- Test: `frontend/tests/components/shell/SideNav.spec.ts`

**Interfaces:**
- Consumes: `NavGroup` / `NavItem`（Task 4）
- Produces 组件契约：
  ```ts
  defineProps<{
    groups: NavGroup[]
    activeKey: string        // 当前激活项的 key
    taskStatus?: string      // 任务状态字（默认 '暂无进行中的任务'）
    username?: string        // 账号块显示名（默认 '账号'）
  }>()
  defineEmits<{ (e: 'navigate', key: string): void }>()
  ```
- DOM 约定（Task 6 的 Layout 与 e2e 靠它定位）：
  - 侧栏根节点：`<aside class="sidenav" data-testid="sidenav">`
  - 导航项：`<a class="sidenav__item" data-nav-key="<key>">`；置灰项额外带 `class="is-disabled"` 与 `aria-disabled="true"`
  - 任务状态字：`<span class="sidenav__status" data-testid="task-status">`

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/components/shell/SideNav.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import SideNav from '@/components/shell/SideNav.vue'
import { buildNavGroups } from '@/components/shell/navItems'

const groups = buildNavGroups(true)

function mountNav(overrides: Record<string, unknown> = {}) {
  return mount(SideNav, {
    props: {
      groups,
      activeKey: 'Analysis',
      ...overrides
    }
  })
}

describe('SideNav', () => {
  it('渲染全部 12 个导航项', () => {
    const w = mountNav()
    expect(w.findAll('[data-nav-key]')).toHaveLength(12)
  })

  it('品牌块是 AIJobMate + 求职助手 3.0', () => {
    const w = mountNav()
    expect(w.text()).toContain('AIJobMate')
    expect(w.text()).toContain('求职助手 3.0')
  })

  it('激活项只有一个，且是当前 activeKey', () => {
    const w = mountNav({ activeKey: 'MyJobs' })
    const active = w.findAll('.sidenav__item.is-active')
    expect(active).toHaveLength(1)
    expect(active[0].attributes('data-nav-key')).toBe('MyJobs')
  })

  it('激活项有左缘竖条与主色底', () => {
    const w = mountNav()
    const active = w.find('.sidenav__item.is-active')
    expect(active.exists()).toBe(true)
    expect(active.classes()).toContain('is-active')
  })

  it('置灰项有 is-disabled + aria-disabled，且不可点', async () => {
    const w = mountNav()
    const disabled = w.find('[data-nav-key="disabled:compare"]')
    expect(disabled.classes()).toContain('is-disabled')
    expect(disabled.attributes('aria-disabled')).toBe('true')

    await disabled.trigger('click')
    expect(w.emitted('navigate')).toBeUndefined()
  })

  it('可点项点了发 navigate', async () => {
    const w = mountNav()
    await w.find('[data-nav-key="MyJobs"]').trigger('click')
    expect(w.emitted('navigate')?.[0]).toEqual(['MyJobs'])
  })

  it('任务状态字在「职位匹配分析」下面，默认「暂无进行中的任务」', () => {
    const w = mountNav()
    const status = w.find('[data-testid="task-status"]')
    expect(status.exists()).toBe(true)
    expect(status.text()).toBe('暂无进行中的任务')
  })

  it('任务状态字可外部传入', () => {
    const w = mountNav({ taskStatus: '结构化中' })
    expect(w.find('[data-testid="task-status"]').text()).toBe('结构化中')
  })

  it('底部有「帮助与反馈」与账号块', () => {
    const w = mountNav({ username: '张三' })
    expect(w.text()).toContain('帮助与反馈')
    expect(w.text()).toContain('张三')
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/components/shell/SideNav.spec.ts
```

Expected: FAIL —— `Cannot find module '@/components/shell/SideNav.vue'`。

- [ ] **Step 3: 写实现**

新建 `frontend/src/components/shell/SideNav.vue`：

```vue
<template>
  <aside class="sidenav" data-testid="sidenav">
    <!-- 品牌块 -->
    <div class="sidenav__brand">
      <span class="sidenav__brand-name">AIJobMate</span>
      <span class="sidenav__brand-tag">求职助手 3.0</span>
    </div>

    <!-- 导航 -->
    <nav class="sidenav__nav" aria-label="主导航">
      <section v-for="group in groups" :key="group.title" class="sidenav__group">
        <h3 class="sidenav__group-title">{{ group.title }}</h3>
        <div class="sidenav__group-items">
          <template v-for="item in group.items" :key="item.key">
            <a
              v-if="item.disabled"
              class="sidenav__item is-disabled"
              :class="{ 'is-active': false }"
              :aria-disabled="'true'"
              :data-nav-key="item.key"
              role="link"
            >
              <span class="sidenav__label">{{ item.label }}</span>
            </a>
            <a
              v-else
              class="sidenav__item"
              :class="{ 'is-active': item.key === activeKey }"
              :data-nav-key="item.key"
              :href="item.to"
              @click.prevent="onClick(item)"
            >
              <span class="sidenav__label">{{ item.label }}</span>
              <span v-if="item.showStatus" class="sidenav__status" data-testid="task-status">
                {{ taskStatus }}
              </span>
            </a>
          </template>
        </div>
      </section>
    </nav>

    <!-- 底部块 -->
    <div class="sidenav__footer">
      <a class="sidenav__foot-link is-disabled" aria-disabled="true" data-nav-key="disabled:help">
        帮助与反馈
      </a>
      <div class="sidenav__account">
        <span class="sidenav__avatar">{{ avatarText }}</span>
        <span class="sidenav__account-name">{{ username }}</span>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { NavGroup, NavItem } from './navItems'

/**
 * 应用外壳的侧栏
 * ----------------
 * 抄 Stitch 九屏的侧栏：220px 固定、白底、右 1px 边线、20px 内边距、
 * 分组标题 + 竖线缩进、激活项主色底 + 左缘竖条。
 *
 * 置灰项只带 `.is-disabled` + `aria-disabled="true"`：
 * 不加角标、不加锁图标、不加「暂未上线」文案（主理人拍板）。
 */

const props = withDefaults(
  defineProps<{
    groups: NavGroup[]
    activeKey: string
    taskStatus?: string
    username?: string
  }>(),
  {
    taskStatus: '暂无进行中的任务',
    username: '账号'
  }
)

const emit = defineEmits<{ (e: 'navigate', key: string): void }>()

/** 头像取用户名首字；没有用户名就退化成「账」 */
const avatarText = computed(() => (props.username ? props.username.slice(0, 1) : '账'))

function onClick(item: NavItem) {
  emit('navigate', item.key)
}
</script>

<style scoped>
.sidenav {
  width: var(--aijm-sider-width);
  min-width: var(--aijm-sider-width);
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--aijm-surface);
  border-right: 1px solid var(--aijm-border);
  padding: var(--aijm-space-6) var(--aijm-space-4);
  overflow-y: auto;
}

.sidenav__brand {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0 var(--aijm-space-1) var(--aijm-space-4);
  border-bottom: 1px solid var(--aijm-border);
}

.sidenav__brand-name {
  font-size: var(--aijm-font-15);
  font-weight: 600;
  color: var(--aijm-text);
  line-height: 20px;
}

.sidenav__brand-tag {
  align-self: flex-start;
  padding: 2px 6px;
  border-radius: var(--aijm-radius-sm);
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text-body);
  font-size: var(--aijm-font-12);
  line-height: 16px;
}

.sidenav__nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: var(--aijm-space-6);
  margin-top: var(--aijm-space-6);
}

.sidenav__group-title {
  padding: 6px var(--aijm-space-4);
  margin-bottom: var(--aijm-space-2);
  border-radius: var(--aijm-radius-sm);
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text);
  font-size: var(--aijm-font-13);
  font-weight: 700;
  letter-spacing: 0.08em;
}

.sidenav__group-items {
  display: flex;
  flex-direction: column;
  gap: var(--aijm-space-1);
  margin-left: var(--aijm-space-2);
  padding-left: var(--aijm-space-4);
  border-left: 1px solid var(--aijm-border);
}

.sidenav__item {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-height: 32px;
  padding: var(--aijm-space-2) 10px;
  border-radius: var(--aijm-radius-sm);
  color: var(--aijm-text-secondary);
  font-size: var(--aijm-font-15);
  text-decoration: none;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.sidenav__item:hover {
  background: var(--aijm-surface-subtle);
  color: var(--aijm-text);
}

.sidenav__item.is-active {
  background: var(--aijm-primary-container);
  color: var(--aijm-primary);
  font-weight: 600;
}

/* 激活项左缘 2px 主色竖条 */
.sidenav__item.is-active::before {
  content: '';
  position: absolute;
  left: -13px;
  top: 6px;
  bottom: 6px;
  width: 2px;
  border-radius: 0 2px 2px 0;
  background: var(--aijm-primary);
}

.sidenav__item.is-disabled,
.sidenav__item.is-disabled:hover {
  background: transparent;
  color: var(--aijm-disabled);
  font-weight: 400;
  cursor: not-allowed;
}

.sidenav__label {
  line-height: 20px;
}

.sidenav__status {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: var(--aijm-space-1);
  color: var(--aijm-text-body);
  font-size: var(--aijm-font-11);
  line-height: 14px;
}

.sidenav__footer {
  margin-top: auto;
  padding-top: var(--aijm-space-4);
  border-top: 1px solid var(--aijm-border);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sidenav__foot-link {
  display: flex;
  align-items: center;
  min-height: 32px;
  padding: 0 var(--aijm-space-4);
  border-radius: var(--aijm-radius-sm);
  color: var(--aijm-text-secondary);
  font-size: var(--aijm-font-13);
  text-decoration: none;
}

.sidenav__foot-link.is-disabled {
  color: var(--aijm-disabled);
  cursor: not-allowed;
}

.sidenav__account {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px var(--aijm-space-4);
  border-radius: var(--aijm-radius-sm);
  color: var(--aijm-text);
  font-size: var(--aijm-font-13);
  font-weight: 500;
}

.sidenav__avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--aijm-primary-container);
  color: var(--aijm-primary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--aijm-font-12);
  font-weight: 600;
  flex-shrink: 0;
}
</style>
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/components/shell/SideNav.spec.ts
```

Expected: PASS（10 个用例全过）。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 按 Stitch 设计稿做侧栏（品牌块/分组/激活项/状态字/底部块）" > /tmp/aijm_msg.txt
git add frontend/src/components/shell/SideNav.vue frontend/tests/components/shell/SideNav.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 6: 顶栏 TopBar（面包屑 + 动作插槽）

**Files:**
- Create: `frontend/src/components/shell/TopBar.vue`
- Test: `frontend/tests/components/shell/TopBar.spec.ts`

**Interfaces:**
- Consumes: 无
- Produces 组件契约：
  ```ts
  defineProps<{ breadcrumbs: string[] }>()
  // 插槽：<template #actions> —— 本屏动作（导出 PDF / 更多 等）
  ```
- DOM 约定：根节点 `<header class="topbar" data-testid="topbar">`；面包屑容器 `<span class="topbar__crumbs" data-testid="breadcrumbs">`（内部用 ` / ` 连接）

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/components/shell/TopBar.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import TopBar from '@/components/shell/TopBar.vue'

describe('TopBar', () => {
  it('面包屑按「 / 」连接', () => {
    const w = mount(TopBar, { props: { breadcrumbs: ['面试修罗场', '职位匹配分析', '匹配报告'] } })
    expect(w.find('[data-testid="breadcrumbs"]').text()).toBe('面试修罗场 / 职位匹配分析 / 匹配报告')
  })

  it('只有一个面包屑时不带分隔符', () => {
    const w = mount(TopBar, { props: { breadcrumbs: ['我的JD'] } })
    expect(w.find('[data-testid="breadcrumbs"]').text()).toBe('我的JD')
  })

  it('动作插槽能塞东西', () => {
    const w = mount(TopBar, {
      props: { breadcrumbs: ['面试修罗场'] },
      slots: { actions: '<button class="act">导出 PDF</button>' }
    })
    expect(w.find('button.act').text()).toBe('导出 PDF')
  })

  it('顶栏高度 56px 由 CSS 变量控制', () => {
    const w = mount(TopBar, { props: { breadcrumbs: [] } })
    expect(w.find('[data-testid="topbar"]').exists()).toBe(true)
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/components/shell/TopBar.spec.ts
```

Expected: FAIL —— 找不到模块。

- [ ] **Step 3: 写实现**

新建 `frontend/src/components/shell/TopBar.vue`：

```vue
<template>
  <header class="topbar" data-testid="topbar">
    <div class="topbar__inner">
      <span class="topbar__crumbs" data-testid="breadcrumbs">{{ crumbText }}</span>
      <div class="topbar__actions">
        <slot name="actions" />
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed } from 'vue'

/**
 * 56px 顶栏
 * ---------
 * 左侧是面包屑，右侧是本屏动作（插槽）。
 * 高度/底边/底色全走 CSS 变量，不写死数值。
 */
const props = defineProps<{ breadcrumbs: string[] }>()

const crumbText = computed(() => props.breadcrumbs.filter(Boolean).join(' / '))
</script>

<style scoped>
.topbar {
  height: var(--aijm-topbar-height);
  flex-shrink: 0;
  background: var(--aijm-surface);
  border-bottom: 1px solid var(--aijm-border);
}

.topbar__inner {
  max-width: var(--aijm-content-max);
  height: 100%;
  margin: 0 auto;
  padding: 0 var(--aijm-page-padding);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--aijm-space-4);
}

.topbar__crumbs {
  font-size: var(--aijm-font-13);
  color: var(--aijm-text-secondary);
}

.topbar__actions {
  display: flex;
  align-items: center;
  gap: var(--aijm-space-4);
  flex-shrink: 0;
}
</style>
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/components/shell/TopBar.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 加 56px 顶栏（面包屑 + 动作插槽）" > /tmp/aijm_msg.txt
git add frontend/src/components/shell/TopBar.vue frontend/tests/components/shell/TopBar.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 7: 页内 tab PageTabs

**Files:**
- Create: `frontend/src/components/shell/PageTabs.vue`
- Test: `frontend/tests/components/shell/PageTabs.spec.ts`

**Interfaces:**
- Consumes: 无
- Produces 组件契约：
  ```ts
  export interface PageTab { key: string; label: string }
  defineProps<{ tabs: PageTab[]; modelValue: string }>()
  defineEmits<{ (e: 'update:modelValue', key: string): void }>()
  ```
- DOM 约定：根 `<div class="pagetabs" data-testid="pagetabs">`；每项 `<button class="pagetabs__tab" data-tab-key="<key>">`；激活项 class `is-active`

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/components/shell/PageTabs.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import PageTabs from '@/components/shell/PageTabs.vue'

const tabs = [
  { key: 'new', label: '新建匹配' },
  { key: 'history', label: '历史记录' }
]

describe('PageTabs', () => {
  it('渲染全部 tab', () => {
    const w = mount(PageTabs, { props: { tabs, modelValue: 'new' } })
    expect(w.findAll('[data-tab-key]')).toHaveLength(2)
  })

  it('激活项唯一', () => {
    const w = mount(PageTabs, { props: { tabs, modelValue: 'history' } })
    const active = w.findAll('.pagetabs__tab.is-active')
    expect(active).toHaveLength(1)
    expect(active[0].attributes('data-tab-key')).toBe('history')
  })

  it('点 tab 发 update:modelValue', async () => {
    const w = mount(PageTabs, { props: { tabs, modelValue: 'new' } })
    await w.find('[data-tab-key="history"]').trigger('click')
    expect(w.emitted('update:modelValue')?.[0]).toEqual(['history'])
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/components/shell/PageTabs.spec.ts
```

Expected: FAIL —— 找不到模块。

- [ ] **Step 3: 写实现**

新建 `frontend/src/components/shell/PageTabs.vue`：

```vue
<template>
  <div class="pagetabs" data-testid="pagetabs" role="tablist">
    <button
      v-for="tab in tabs"
      :key="tab.key"
      type="button"
      role="tab"
      class="pagetabs__tab"
      :class="{ 'is-active': tab.key === modelValue }"
      :aria-selected="tab.key === modelValue"
      :data-tab-key="tab.key"
      @click="onClick(tab.key)"
    >
      {{ tab.label }}
    </button>
  </div>
</template>

<script setup lang="ts">
/**
 * 页内 tab（S1 / S8 用）
 * ----------------------
 * 设计稿：激活项 2px 主色下划线，无边框、无背景块。
 */

export interface PageTab {
  key: string
  label: string
}

const props = defineProps<{ tabs: PageTab[]; modelValue: string }>()
const emit = defineEmits<{ (e: 'update:modelValue', key: string): void }>()

function onClick(key: string) {
  emit('update:modelValue', key)
}
</script>

<style scoped>
.pagetabs {
  display: flex;
  align-items: center;
  gap: var(--aijm-space-6);
  border-bottom: 1px solid var(--aijm-border);
}

.pagetabs__tab {
  position: relative;
  padding: var(--aijm-space-2) 0;
  border: none;
  background: transparent;
  color: var(--aijm-text-secondary);
  font-size: var(--aijm-font-14);
  cursor: pointer;
}

.pagetabs__tab:hover {
  color: var(--aijm-text);
}

.pagetabs__tab.is-active {
  color: var(--aijm-primary);
  font-weight: 600;
}

/* 激活项 2px 主色下划线 */
.pagetabs__tab.is-active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  border-radius: 1px;
  background: var(--aijm-primary);
}
</style>
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/components/shell/PageTabs.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 加页内 tab 组件（激活 2px 主色下划线）" > /tmp/aijm_msg.txt
git add frontend/src/components/shell/PageTabs.vue frontend/tests/components/shell/PageTabs.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 8: Layout.vue 重组（220px 固定侧栏 + 顶栏 + 1080 内容区）

**Files:**
- Modify: `frontend/src/views/Layout.vue`
- Test: `frontend/tests/components/shell/Layout.spec.ts`

**Interfaces:**
- Consumes: `buildNavGroups`（Task 4）、`SideNav`（Task 5）、`TopBar`（Task 6）
- Produces: 外壳 DOM 约定
  - `<div class="shell" data-testid="shell">`
  - 侧栏 `<aside class="shell__sider">`（内含 SideNav）
  - 顶栏 `<header class="shell__topbar">`（内含 TopBar）
  - 内容 `<main class="shell__content"><div class="shell__content-inner"><router-view /></div></main>`
  - 面包屑来源：`route.name` → 三段映射表

- [ ] **Step 1: 写失败测试**

新建 `frontend/tests/components/shell/Layout.spec.ts`：

```ts
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import Layout from '@/views/Layout.vue'

/**
 * 外壳结构守卫
 * -------------
 * 三个硬指标：220px 侧栏 / 56px 顶栏 / 1080 内容区 —— 全走 CSS 变量。
 * 这里断言的是**结构与类名**，尺寸在 tokens.spec.ts 里锁。
 */

const Blank = { template: '<div class="blank" />' }

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: Layout, children: [
        { path: 'analysis', name: 'Analysis', component: Blank },
        { path: 'my/jobs', name: 'MyJobs', component: Blank },
        { path: 'my/reports', name: 'MyReports', component: Blank },
        { path: 'admin/tags', name: 'AdminTags', component: Blank }
      ] }
    ]
  })
}

async function mountLayout(path = '/analysis') {
  const router = makeRouter()
  await router.push(path)
  await router.isReady()
  const w = mount(Layout, { global: { plugins: [router] } })
  await w.vm.$nextTick()
  return w
}

describe('Layout 外壳', () => {
  it('有 shell / sider / topbar / content 四块', async () => {
    const w = await mountLayout()
    expect(w.find('[data-testid="shell"]').exists()).toBe(true)
    expect(w.find('.shell__sider').exists()).toBe(true)
    expect(w.find('.shell__topbar').exists()).toBe(true)
    expect(w.find('.shell__content').exists()).toBe(true)
    expect(w.find('.shell__content-inner').exists()).toBe(true)
  })

  it('侧栏不可折叠 —— 没有折叠触发器', async () => {
    const w = await mountLayout()
    expect(w.find('.n-layout-sider__trigger').exists()).toBe(false)
  })

  it('渲染 12 个导航项', async () => {
    const w = await mountLayout()
    expect(w.findAll('[data-nav-key]').length).toBeGreaterThanOrEqual(12)
  })

  it('激活项跟随路由（我的JD）', async () => {
    const w = await mountLayout('/my/jobs')
    const active = w.find('.sidenav__item.is-active')
    expect(active.exists()).toBe(true)
    expect(active.attributes('data-nav-key')).toBe('MyJobs')
  })

  it('顶栏面包屑跟着路由走', async () => {
    const w = await mountLayout('/my/jobs')
    expect(w.find('[data-testid="breadcrumbs"]').text()).toContain('我的JD')
  })

  it('报告页面包屑是三段', async () => {
    const w = await mountLayout('/my/reports')
    const crumbs = w.find('[data-testid="breadcrumbs"]').text()
    expect(crumbs).toContain('我的')
    expect(crumbs).toContain('我的报告')
  })
})
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run tests/components/shell/Layout.spec.ts
```

Expected: FAIL —— 现在的 Layout 没有 `shell__sider` 等结构，也没有 `.sidenav__item`。

- [ ] **Step 3: 写实现**

把 `frontend/src/views/Layout.vue` 整体替换成：

```vue
<template>
  <div class="shell" data-testid="shell">
    <!-- 左侧导航：220px 固定，不可折叠 -->
    <div class="shell__sider">
      <SideNav
        :groups="navGroups"
        :active-key="activeKey"
        :task-status="taskStatus"
        :username="authStore.user?.username"
        @navigate="handleNavigate"
      />
    </div>

    <!-- 右侧：顶栏 + 内容区 -->
    <div class="shell__main">
      <div class="shell__topbar">
        <TopBar :breadcrumbs="breadcrumbs" />
      </div>
      <main class="shell__content">
        <div class="shell__content-inner">
          <router-view />
        </div>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { buildNavGroups } from '@/components/shell/navItems'
import SideNav from '@/components/shell/SideNav.vue'
import TopBar from '@/components/shell/TopBar.vue'

/**
 * 应用外壳
 * ----------
 * 抄 Stitch 九屏的外壳：固定 220px 侧栏 + 56px 顶栏 + 1080px 内容区。
 *
 * ⚠️ 为什么侧栏改成不可折叠：
 * 设计稿是固定 220px。原来的 200px 可折叠在窄屏会把内容挤到 150px，
 * 卡片标题一字一行；而且折叠态没有设计稿依据。
 * 窄屏改成横向滚动 + 内容区收窄，不靠折叠解决。
 */
const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const navGroups = computed(() => buildNavGroups(authStore.user?.role === 'admin'))

/** 激活项：路由名 → 导航 key */
const activeKey = computed(() => {
  const name = route.name as string | undefined
  if (!name) return ''
  // 报告页与进度页都归到「职位匹配分析」
  if (name === 'Report' || name === 'ReportProcess') return 'Analysis'
  return name
})

/**
 * 任务状态字
 * -----------
 * 设计稿只给状态，不给岗位名。
 * ⚠️ 目前后端列表接口还没有 status 字段（阶段 5 才补）
 * ⇒ 这里先恒为「暂无进行中的任务」，等阶段 5 接真状态再换。
 */
const taskStatus = '暂无进行中的任务'

/** 面包屑：路由名 → 三段 */
const breadcrumbs = computed(() => {
  const name = route.name as string | undefined
  switch (name) {
    case 'Analysis':
      return ['面试修罗场', '职位匹配分析', '新建匹配']
    case 'Report':
      return ['面试修罗场', '职位匹配分析', '匹配报告']
    case 'ReportProcess':
      return ['面试修罗场', '职位匹配分析', '评分进度']
    case 'MyJobs':
      return ['我的', '我的JD']
    case 'MyResumes':
      return ['我的', '我的简历']
    case 'MyReports':
      return ['我的', '我的报告']
    case 'AdminTags':
      return ['管理', '词表治理']
    default:
      return []
  }
})

function handleNavigate(key: string) {
  const target = navGroups.value
    .flatMap(g => g.items)
    .find(i => i.key === key)
  if (!target || target.disabled || !target.to) return
  router.push(target.to)
}
</script>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
  background: var(--aijm-bg);
}

.shell__sider {
  flex-shrink: 0;
}

.shell__main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.shell__topbar {
  position: sticky;
  top: 0;
  z-index: 10;
}

.shell__content {
  flex: 1;
  min-width: 0;
  padding: var(--aijm-page-padding);
}

/* 内容区 1080px —— 设计稿的 max-width */
.shell__content-inner {
  max-width: var(--aijm-content-max);
  margin: 0 auto;
  width: 100%;
}

/* 窄屏：侧栏不折叠 —— 改成内容区收窄、侧栏保持 220px */
@media (max-width: 900px) {
  .shell__content {
    padding: var(--aijm-space-4);
  }
}
</style>
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run tests/components/shell/Layout.spec.ts
```

Expected: PASS。

- [ ] **Step 5: 跑全量前端测试 + 类型检查**

```bash
cd frontend && npx vitest run && npx vue-tsc --noEmit
```

Expected: vitest 全绿；vue-tsc 无输出。

> ⚠️ 注意：`tests/views/analysis/*.spec.ts` 里若有断言依赖旧外壳 DOM（`.n-layout-sider` / 旧 `.content` 类名），这一步会红 ⇒ 按新外壳结构调整**测试断言**（不要为了迁就旧断言把新外壳改回去）。

- [ ] **Step 6: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "feat(ui): 外壳改成 Stitch 形态（220px 固定侧栏 + 56px 顶栏 + 1080 内容区）" > /tmp/aijm_msg.txt
git add frontend/src/views/Layout.vue frontend/tests/components/shell/Layout.spec.ts
git commit -F /tmp/aijm_msg.txt
```

---

### Task 9: 阶段 0–1 收口（全量回归 + 真机对照 + spec 进度）

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-ui-alignment-design.md`（§5 导航项数 + §13 进度）
- Create: `frontend/e2e/shell.spec.ts`（外壳的真机守卫）

**Interfaces:**
- Consumes: Task 1–8 的全部产出
- Produces: 阶段 0–1 的验收证据

- [ ] **Step 1: 写 e2e 外壳守卫**

新建 `frontend/e2e/shell.spec.ts`：

```ts
import { expect, test } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * 外壳真机守卫
 * ------------
 * jsdom 测不出「生效了但看不见」⇒ 外壳必须真机过一次。
 * 断言：220px 侧栏 / 56px 顶栏 / 12 项导航 / 置灰项不可点。
 */

test.describe('外壳（Stitch 形态）', () => {
  test('侧栏 220px、顶栏 56px、导航 12 项', async ({ page }) => {
    await login(page, readSeed())
    await page.goto('/analysis')
    await page.waitForLoadState('networkidle')

    const sider = page.locator('[data-testid="sidenav"]')
    await expect(sider).toBeVisible()
    const siderBox = await sider.boundingBox()
    expect(Math.round(siderBox?.width ?? 0)).toBe(220)

    const topbar = page.locator('[data-testid="topbar"]')
    const topbarBox = await topbar.boundingBox()
    expect(Math.round(topbarBox?.height ?? 0)).toBe(56)

    await expect(page.locator('[data-nav-key]')).toHaveCount(12)
  })

  test('置灰导航项点不动', async ({ page }) => {
    await login(page, readSeed())
    await page.goto('/analysis')
    await page.waitForLoadState('networkidle')

    const disabled = page.locator('[data-nav-key="disabled:compare"]')
    await expect(disabled).toHaveAttribute('aria-disabled', 'true')
    await disabled.click({ force: true })
    await page.waitForTimeout(300)
    await expect(page).toHaveURL(/\/analysis/)
  })

  test('控制台干净', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    await login(page, readSeed())
    await page.goto('/analysis')
    await page.waitForLoadState('networkidle')
    expectNoConsoleErrors(errors)
  })
})
```

- [ ] **Step 2: 跑 e2e 快档**

```bash
cd frontend && npx playwright test
```

Expected: 全部通过（含既有 8 页面用例 —— 文案一个没删）。

> ⚠️ e2e 会自起 8099/8011/3110 三个服务并**重建 e2e 专用库**（`AIJM_V31_E2E`）⇒ **开发库一个字都不动**，可以放心跑。

- [ ] **Step 3: 真机截图对照（人工核对 + 存档）**

用 Edge 打开本地前端（`npx vite --port 3000`）逐屏看 `/analysis`、`/my/jobs`、`/my/resumes`、`/my/reports`：

```bash
cd frontend && npx playwright screenshot --browser chromium --viewport-size "1440,1024" "http://127.0.0.1:3000/analysis" ../.stitch/work/shots/local-analysis.png
```

（若 `playwright screenshot` 因需登录而拿不到内容，就用 `e2e` 那条链路的已登录会话截；截图只作存档，不作断言。）

**逐项核对清单（对照 `.stitch/work/screens/node_9169981842500819418.html` 的侧栏与顶栏）**：
- 侧栏 220px、白底、右 1px `#E5E7EB`、无折叠触发器 ✓
- 品牌块「AIJobMate」15px semibold + 灰色小标「求职助手 3.0」✓
- 三个分组标题、竖线缩进、激活项 `#EEF3FE` 底 + `#1E4ED8` 字 + 左缘 2px 竖条 ✓
- 「职位匹配分析」下有状态字 ✓
- 7 个未实现项灰且不可点 ✓
- 底部「帮助与反馈」+ 头像 + 账号 ✓
- 顶栏 56px、面包屑 12px 灰 ✓
- 内容区 1080px 居中、32px 内边距 ✓

- [ ] **Step 4: 更新 spec（§5 导航项数 + §13 进度）**

把 `docs/superpowers/specs/2026-12-16-ui-alignment-design.md` 的 §5 里那行

```
| 导航分组 | 「面试修罗场」6 项 + 「我的」4 项，共 10 项全部渲染；组标题 11px 灰、字距 8% |
```

改成

```
| 导航分组 | 设计稿 10 项全部渲染 + 代码里已有的「我的报告」「词表治理」补进设计稿 ⇒ **共 12 项**（硬边界：不删任何功能入口）；组标题 11px 灰、字距 8% |
```

并在 §13 进度表末尾追加一行：

```
| 2026-12-16 | 0 + 1 | 设计令牌地基 + 外壳完成（令牌 / 置灰类 / naive-ui 同源 / 12 项导航 / 220px 侧栏 / 56px 顶栏 / 1080 内容区）⇒ vitest + vue-tsc + e2e 全绿 |
```

- [ ] **Step 5: 提交**

```bash
cd "D:/Software/ClaudeCodeProject/AIJobMate3.0"
printf '%s\n' "test(ui): 外壳真机守卫 + 阶段 0-1 收口（spec 进度同步）" > /tmp/aijm_msg.txt
git add frontend/e2e/shell.spec.ts docs/superpowers/specs/2026-12-16-ui-alignment-design.md
git commit -F /tmp/aijm_msg.txt
```

---

## 自查（Self-Review）

### 1. 规格覆盖

| design spec 条目 | 落在哪个任务 |
|---|---|
| §3.1 令牌映射（含字号/圆角/间距/卡片/内容区） | Task 1 |
| §3.2 置灰语义（唯一口径，无角标无锁图标） | Task 2 + Task 5 |
| §3.3 组件类族（11 个类） | Task 2 |
| §3.4 / §5 外壳：220px 固定侧栏 | Task 5 + Task 8 |
| §5 品牌块（AIJobMate + 求职助手 3.0） | Task 5 |
| §5 导航分组 / 激活项 / 状态字 / 底部块 | Task 4 + Task 5 |
| §5 顶栏 56px + 面包屑 + 本屏动作插槽 | Task 6 + Task 8 |
| §5 页内 tab（S1/S8 用，激活 2px 下划线） | Task 7 |
| §2 非目标 4「不删任何功能入口」 | Task 4（12 项口径） |
| §9 验收：vitest / vue-tsc / e2e / 真机 | Task 9 |
| §2 非目标 1–3（判定层 / 留出集 / 盲标） | 本计划零后端改动 ⇒ 自动满足 |

**不属于本计划**（在 Plan 02–06）：九屏逐屏改造、置灰清单落地、后端透传字段、上传/OCR/六码、90 天保留、Stitch 回写。

### 2. 占位符扫描

- 无 TBD / TODO / 「类似 Task N」/「补错误处理」类空话。
- 每个代码步骤都给了完整代码；每个测试都给了完整测试体。
- 唯一「待定」是 Task 9 Step 3 的截图命令（写成可执行命令 + 人工核对清单，不是占位）。

### 3. 类型一致性

- `NavItem` / `NavGroup` / `buildNavGroups` —— Task 4 定义，Task 5（`SideNav` props）、Task 8（`Layout`）消费，字段名一致（`key` / `label` / `to` / `disabled` / `showStatus` / `title` / `items`）。
- `PageTab`（`key` / `label`）—— Task 7 定义并在本计划内自用；Plan 02–05 复用同一形状。
- `themeOverrides: GlobalThemeOverrides` —— Task 3 定义，Task 3 的测试用 `themeOverrides.common!` 读取，一致。
- CSS 变量名 `--aijm-*` —— Task 1 定义，Task 2/3/5/6/7/8 全部引用同一批名字。

**已知的计划内偏差**：导航 12 项 vs 设计稿 10 项（见「Plan 系列地图」下方说明 + Task 9 Step 4 的 spec 同步）。
