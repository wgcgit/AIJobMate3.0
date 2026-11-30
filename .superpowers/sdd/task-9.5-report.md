# Task 9.5 报告 —— 降级在报告里看得见

## 改了什么

只改了一个文件：`frontend/src/views/analysis/Report.vue`。

### 1. 逐条「降级」标记

模板片段（区块三「证据矩阵」，每条判定 `j` 里，紧跟 `.judge-missing` 之后）：

```html
<p v-if="j.reason" class="judge-reason">{{ j.reason }}</p>
<p v-if="j.missing" class="judge-missing">缺失：{{ j.missing }}</p>

<!-- 降级标记：search_trace 只在兜底判定的条目上有 fallback_error，
     正常判定出来的条目 search_trace 是 null 或没有这个键。
     只读 fallback_error 一个键 —— search_trace 里还有模型原文
     （model_reasoning_raw）与 accepted_detail[].why，不许整个渲染出来。 -->
<p v-if="j.search_trace?.fallback_error" class="judge-fallback">
  降级：{{ j.search_trace.fallback_error }}
</p>
```

文案就是 `fallback_error` 本身，前面加「降级：」前缀作标签。

### 2. 顶部告警文案改准

模板：

```html
<n-alert v-if="report.degraded" type="default" :bordered="false" class="block-alert">
  {{ degradedNote }}
</n-alert>
```

新增 computed：

```ts
// 降级告警的文案。
//
// degraded 的四个来源里，结构化失败、证据抽取失败、逐项判定失败都是
// 模型调用失败，只有第四个是调用超预算 —— 原来只写「超预算」不准确。
// 「已标注受影响的条目」这半句只有在确实存在逐条降级标记时才能说：
// 结构化降级、证据抽取降级不会逐条标记。
const degradedNote = computed(() => {
  const head = '本次部分结论基于规则匹配（模型调用失败或超预算）'
  const items = report.value?.judgements || []
  const hasMarked = items.some(j => !!j.search_trace?.fallback_error)
  return hasMarked ? `${head}，已标注受影响的条目。` : `${head}。`
})
```

两处不准都改掉了：

1. 「（模型调用超预算）」→「（模型调用失败或超预算）」——`degraded` 的四个来源里
   结构化失败、证据抽取失败、逐项判定失败都是模型调用失败，不全是超预算。
2. 「已标注受影响的条目」这半句改成**有条件**显示：只有报告里真的存在
   `search_trace?.fallback_error` 的条目才保留；一条都没有时（结构化降级、
   证据抽取降级这两种来源不会逐条标记）只说前半句。

### 3. 样式

```css
/* 降级标记：跟 .judge-missing 同一档（字号、间距一致），
   颜色再压暗一点，别抢「缺失」的戏，也不另造一套视觉语言 */
.judge-fallback {
  margin-top: 4px;
  font-size: 13px;
  color: #B45309;
}
```

## 为什么这么放

- **位置**：放在 `.judge-reason` / `.judge-missing` 同一块区域，
  即判定理由与缺失项之下、引用的简历原文之上。理由是这一块就是「这条判定的解释」，
  降级标记属于对这条判定的补充说明；不塞进 `j.reason` 文字里，避免污染 PRD 文案
  （`reason` 是模型给出的判定理由，降级是另一回事）。也没有放到 `judge-head` 里，
  那一行是标签行，塞进去会挤掉状态/权重/分数这些更重要的信息。
- **样式**：完全复用 `.judge-missing` 的排版档位（`margin-top: 4px` +
  `font-size: 13px`），只把颜色从 `#F59E0B` 压到 `#B45309`（同一色系更深一档），
  弱一点、不抢戏，也没新造一套视觉语言（不加背景、不加边框 —— 那是
  `.judge-conflict` 的做法）。

## 真机验证

**未验。**

本仓库的前端测试是 jsdom，不加载 SFC 的 `<style>`，`getComputedStyle` 断言会假绿；
且报告页没有组件测试。所以本任务没有写假绿的样式断言。

真机验证留给 Task 11：起后端 + 浏览器，造一份带兜底条目的报告（模型桩在判定阶段
返回失败），在真浏览器里确认两点：

1. 那条判定下面出现了「降级：模型判定失败，本条按规则匹配得出」；
2. 顶部告警文案按「有无被标记的条目」分别显示
   （有 → 保留「已标注受影响的条目」；无 → 只剩前半句）。

## 自审发现

- 只改了 `frontend/src/views/analysis/Report.vue` 一个文件，没有碰 `analysis.ts`
  （`search_trace` 类型已是 `Record<string, any> | null`，`?.fallback_error` 可直接用）。
- 没有动 `.judge-reason` 的 `white-space: pre-line`。
- 没有渲染整个 `search_trace`，只读 `fallback_error` 一个键，
  `model_reasoning_raw` / `accepted_detail[].why` 不会出现在页面上。
- 没有新增别的文案，只动了那一条告警 + 新增的这个标记。
- 类型与测试：`npx vitest run` → 6 个文件 35 个用例全过；
  `npx vue-tsc --noEmit` → 无输出（0 错误）。

---

## 更正（Task 9 评审修复轮追加，2026-12-01）

**上面「真机验证」一节里那句「且报告页没有组件测试」是错的。**
原文保留在 §真机验证（第 89–90 行），这里追加更正，不删原文 ——
留痕要能看出改过。

**事实**：`frontend/tests/views/analysis/Report.spec.ts` **存在**，
而且**已经测了降级告警**（`describe('报告页异常态')` 里那条
「降级时应说明部分结论基于规则匹配」）。Task 9.5 写下那句话时，
这个文件已经在了 —— 是当时没查就写下的。

**更正后的结论不变的部分**：jsdom 确实不加载 SFC 的 `<style>`，
所以「`.judge-reason` 的 `white-space: pre-line`」那条样式断言
在 jsdom 里测不出来，**仍然留给 Task 11 的真机验收**。

**更正后的结论有变的部分**：报告页**有**组件测试，所以
「降级标记」与「顶部告警那半句」这两个**行为**是可以（也已经）用
组件测试钉住的 —— Task 9 评审修复轮在 `Report.spec.ts` 里补了 5 条：

| 用例 | 盯的是 |
| --- | --- |
| 主判定兜底的条目应标出降级 | `fallback_error` → 出现「降级：…」 |
| 采样轮兜底的条目也应标出降级 | `sampling_fallback_error` → 出现「降级：…」 |
| 没有被标记的条目时不应出现降级标记 | 两个键都没有 → **不**出现 |
| 有被标记的条目时顶部告警应说明已标注 | → 含「已标注受影响的条目」 |
| 没有被标记的条目时顶部告警不该说已标注 | → **不含**那半句 |

**另一处顺带的更正**（同轮）：本报告末尾「自审发现」里写的
「只读 `fallback_error` 一个键」也已过时 ——
Task 9 评审修复轮后是**两个键**（`fallback_error` 与
`sampling_fallback_error`），**依然不是整个 `search_trace`**
（`model_reasoning_raw` / `accepted_detail[].why` 仍不会出现在页面上）。
