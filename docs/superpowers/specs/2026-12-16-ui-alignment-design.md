# AIJobMate V3.1 · 九屏 UI 对齐设计稿（Stitch + 前端 + 后端补能力）

> 2026-12-16 主理人定稿范围：交付物 = **Stitch 线上 9 屏 + 前端代码一起改**；前端范围 = **外壳 + 九屏逐屏改到位**；后端 = **允许补新能力**；技术路线 = **CSS 变量 + scoped CSS 手工搬运**；置灰规格 = **纯视觉置灰，不加标记**。
> 本稿只管「界面与它依赖的数据」，**判定层（判据 / 打分 / 档位线 / 护栏 / 权重口径）一行不改**。
> 2026-12-16 主理人过目通过 + 四项拍板（三态文案保留「简历未证明」· 90 天保留真做最小版 · OCR 走 DashScope VL · 交付 Stitch 九屏 + 前端一起改）。

## 0. 一句话

把 Stitch 线上项目「AIJobMate3.0」的 9 屏，与当前项目的真实能力对齐：已实现的按设计稿布局重排并**回写线上**；未实现的在页面上**纯视觉置灰**（保留位置与文案，不加角标）；同时补齐后端缺口（文件解析、六个错误码、缓存与元信息透传）并改造前端外壳与九个业务页。

## 1. 现状基线（全部实测，不是推测）

### 1.1 Stitch 侧

| 项 | 实测值 |
|---|---|
| 项目 | `AIJobMate3.0` = `projects/11167994415489390987`，`projectType=DESIGN_V2`，`origin=WEB`（网页新建） |
| 屏幕 | 9 屏 S1–S9，1440×1024，DESKTOP，屏幕 ID `node_*`（见 `.stitch/work/screens/index.json`） |
| 设计令牌 | 内联 Tailwind config：`primary #1E4ED8` / `primary-container #EEF3FE` / `background #F6F7F9` / `border #E5E7EB` / `met #12805C` / `partial #B45309` / `unproven #9CA3AF` / `gate-fail #C0392B` / `highlight #FFF6C9`；字号阶梯 11/12/13/14/15/16/18/20/24/44px；圆角 4/8/10/12；间距 4/8/16/24/32 |
| 组件标注 | 每屏 HTML 带 `data-component-id` / `data-component-type` / `data-design-text-token`（如 `card-elevated`、`button-primary`、`badge-numeric`） |
| 写入通道 | **`update_screen`（HTML 回写）实测可用且内容保真**（本会话已做过一次同内容回写 + 回读比对）。`download_file` 返回的是 JSON 包装 `{"html": "..."}`，需解包 |
| 通道限制 | 本会话 stitch MCP 连接超时；已用 `64.233.189.133` 直连同一 MCP 端点（`stitch.googleapis.com/mcp`，JSON-RPC `tools/call`）绕开，工具清单 18 个。**生成类接口（`generate_screen_from_text` / `edit_screens` / `generate_variants`）未测**，本方案不依赖它们 |

### 1.2 当前项目侧（前端）

- Vue 3 + naive-ui + pinia，无 Tailwind；`src/styles/global.css` 已有 8 个 CSS 变量（`--primary #3B82F6` 等），与 Stitch 令牌**不同源**。
- 视图 9 个：`Login / Layout / analysis·Index / analysis·ReportProcess / analysis·Report / my·Jobs / my·Resumes / my·Reports / admin·Tags`。
- 侧栏只有 4 项、200px、可折叠；无面包屑、无任务状态字、无底部帮助与账号块、无页内 tab。

### 1.3 当前项目侧（后端）

| 能力 | 实测状态 |
|---|---|
| 错误码 | **只有 `E_TIMEOUT` 与 `E_INTERNAL`** 两个真码；`E_PARSE_FAILED / E_NOT_JD / E_OCR_LOW / E_SCHEMA_INVALID / E_RERUN_LIMIT` 全仓零命中（`E_SCHEMA_INVALID` 只作为降级路径的注释存在） |
| 文件上传 | **无任何 UploadFile 端点**；前端只接受 `.txt/.md` |
| 缓存与 24h 重跑 | 创建接口已生效：命中返回 `cached=true` + `rerun_remaining_seconds`；**列表接口不返回这两个字段** |
| 要求清单 | `GET /requirements/{job_id}` 已有（`level/weight/is_gate/adjustable/source_span/alpha_used`），**前端零调用、无页面无路由** |
| 报告字段 | `ReportResponse` 无岗位名/公司/生成日期/报告编号；`JudgementItem` 无 `source_span`；`unparsed_note` 字段存在但**从不赋值** |
| 档位 | `BAND_ENABLED` 默认 False ⇒ 生产**不产档位**；`STABILITY_SAMPLING_ENABLED` 默认 False ⇒ 生产**不出稳定性采样** |

### 1.4 设计稿 vs 代码（逐屏，用于定置灰清单）

| 屏 | 设计稿要素 | 代码现状 |
|---|---|---|
| S1 | 页内 tab、字数计数、100 字下限、拖拽上传 PDF/DOCX/图片、脱敏与 90 天声明、示例报告链接 | tab 无 · 计数有 · 下限有 · 上传无 · 声明无 · 示例无 |
| S2 | 要求清单表、层级 pill、权重数值与分布条、门槛置灰锁定、原文位置链接、4 步 stepper | **整屏不存在**（后端接口已在） |
| S3 | 4 步 stepper、逐项进度、刚刚完成列表、预计还需、运行态离开此页 | stepper 是 7 步 · 进度真实 · 列表无 · 预估无 · 离开页无 |
| S4 | 报告头部、区间刻度轨道、覆盖度进度条、门槛 3/3 + 看 JD 原文、一句话描述、档位 pill、矩阵计数 chips、导出 PDF、右侧读法栏 | 头部无 · 区间仅低稳定时有 · 覆盖有（无条）· 门槛三计数（无 3/3、无链接）· 描述无 · **档位默认不产** · chips 无 · 导出无 · 右栏无 |
| S5 | 三态、简历原文引用块、权重/得分双段、溯源抽屉、原文高亮、页码行号、检索轨迹聚合句、加载更多 | 三态有（叫「简历未证明」）· 引用块有 · 权重被渲染成百分比 · **抽屉无** · 高亮无 · 页码无 · 轨迹半（有 synonym_hits 无 synonyms_checked）· 加载更多无 |
| S6 | 四态并排一屏、未解析段落折叠、档位不出具 | 四态各自独立分支 · 折叠永不渲染 · **档位未被抑制** |
| S7 | 上下文条、radio chips 四型、提交前声明 | 上下文条无 · 类型四个与设计不同且是下拉 · 声明只在提交后 toast |
| S8 | 页内 tab 落历史、缓存命中标记、24h 剩余时间阻断态、覆盖度、异议入口、筛选 chips、加载更多 | 列表有 · 标记无 · 阻断态无 · 覆盖无 · 入口无 · chips 无 |
| S9 | 六个错误码的完整用户可见形态 | **前端零形态**；后端只有 2 个码 |

### 1.5 设计稿有、代码无（置灰候选全集）

S1 拖拽区/PDF-DOCX-图片/脱敏 90 天/示例报告/页内 tab · S2 整屏 · S3 4 步 stepper/刚刚完成/预计还需/运行态离开页 · S4 报告头部/导出 PDF/区间轨道/覆盖进度条/门槛 3-3 与看 JD 原文/一句话描述/档位/矩阵 chips/读法右栏 · S5 溯源抽屉/高亮/原文 tab/页码行号/轨迹聚合句/加载更多 · S6 四态并排/未解析折叠/档位不出具 · S7 上下文条/radio chips/前置声明 · S8 缓存标记/24h 阻断态/列表异议入口/覆盖度/chips/加载更多 · S9 六码形态 · 全局：十项导航、任务状态字、帮助与账号块、面包屑、220px 不可折叠侧栏。

### 1.6 代码有、设计稿无（要补进设计稿，不置灰）

能力差距与补料建议块（V3.2）· 过程记录（notes）· 命中口径 `hits_basis` · JD 内部矛盾标记 `conflict` · 报告页权重滑杆调整（0.5/1.0/1.5，must/门槛 403）· 「我的JD/我的简历」资产选择弹窗 · 本地草稿 · SSE 进度 + 轮询降级 · 词表治理后台页 · 门槛三态（通过/不通过/**未提及**，未提及不置顶不可投）。

## 2. 目标与非目标

**目标**
1. Stitch 九屏 = 当前产品真实形态的设计稿（能当开发依据，也能当对外演示稿）。
2. 前端九屏逐屏改造 + 外壳统一到 Stitch 设计语言。
3. 补后端缺口，让置灰项尽量少（只保留「真做不了」的）。
4. 未实现能力一律**置灰可见**，不隐藏、不假装有。

**非目标（硬边界）**
1. **不动判定层**：判据条文、权重口径、档位线、护栏阈值、抽证与挂靠规则，一行不改。签字页未签的下一刀（修法 A/B、E-2 等）不实装。
2. 不改留出集/锚定集样本与已记录读数，不重算冻结件。
3. 不碰盲标红线（`backend/exp/holdout/` 下产物不外发）。
4. 不删除任何功能入口：未实现的置灰，不删。
5. 不改后端接口的既有语义与前端既有文案契约（除非本设计明确列出）。

## 3. 阶段 0：设计系统落地（地基）

**3.1 令牌映射**：Stitch 令牌 → 前端 CSS 变量（写在 `src/styles/global.css` 的 `:root`，naive-ui 主题用 `NConfigProvider` 的 `themeOverrides` 指向同一批变量，保证两边同源）：

| Stitch | CSS 变量 | 值 |
|---|---|---|
| primary | `--aijm-primary` | `#1E4ED8` |
| primary-container | `--aijm-primary-container` | `#EEF3FE` |
| background | `--aijm-bg` | `#F6F7F9` |
| surface | `--aijm-surface` | `#FFFFFF` |
| surface-subtle | `--aijm-surface-subtle` | `#F3F4F6` |
| surface-selected | `--aijm-surface-selected` | `#F5F7FF` |
| border | `--aijm-border` | `#E5E7EB` |
| on-surface | `--aijm-text` | `#111827` |
| on-surface-body | `--aijm-text-body` | `#374151` |
| on-surface-secondary | `--aijm-text-secondary` | `#6B7280` |
| on-surface-disabled | `--aijm-disabled` | `#9CA3AF` |
| met / partial / unproven / gate-fail | `--aijm-met` / `--aijm-partial` / `--aijm-unproven` / `--aijm-gate-fail` | `#12805C` / `#B45309` / `#9CA3AF` / `#C0392B` |
| highlight | `--aijm-highlight` | `#FFF6C9` |

字号阶梯沿用 Stitch 的 11/12/13/14/15/16/18/20/24/44px；字体 `Inter, "PingFang SC", system-ui`；卡片 `radius 10px` + `border 1px #E5E7EB` + `shadow 0 1px 2px rgba(16,24,40,.06)`；内容区 `max-width 1080px` + `padding 32px`。

**3.2 置灰语义（唯一口径）**：全局一个类 `.is-disabled`，规则：
- 文字 `--aijm-disabled`，背景/边框降到 40% 不透明度，**去 hover 效果**；
- 交互控件 `pointer-events: none` + `aria-disabled="true"` + `cursor: not-allowed`；
- **不加角标、不加锁图标、不加「暂未上线」文案**（主理人 2026-12-16 拍板）；
- 文本链接类置灰用 `text-on-surface-disabled` + `no-underline`。

**3.3 组件类**：`.aijm-card`、`.aijm-card--flat`、`.aijm-section-title`、`.aijm-chip`（含 `.is-active`）、`.aijm-pill`（含 met/partial/unproven/gate-fail 四色）、`.aijm-btn-primary`、`.aijm-btn-ghost`、`.aijm-table`、`.aijm-stepper`、`.aijm-drawer`、`.aijm-modal`。所有类名进 `global.css`，各视图只写布局相关的 scoped CSS。

**3.4 全局外壳**（阶段 1 落地）：见 §5。

## 4. 置灰口径（总规则）

1. **判定标准**：设计稿有 + 代码无 ⇒ **置灰占位**（位置、文案、布局不变，只置灰）；代码有 + 设计稿无 ⇒ **补进设计稿**，不置灰。
2. **默认关的功能不算「没有」**：档位（`band_enabled=false`）、稳定性采样（生产关）⇒ 渲染条件化（按后端字段决定显不显示），**不置灰也不写死**。设计稿上要画出「档位不出具」这一态。
3. **接口已有、前端未接**的（如 `GET /requirements`、缓存命中标记）⇒ 属于「后端补能力」范围，接通后**不置灰**。
4. 置灰清单以 §6 每屏的「置灰项」小节为准，spec 与实现必须一一对齐。

## 5. 外壳规格（阶段 1）

| 部位 | 规格 |
|---|---|
| 侧栏 | 固定 220px、全高、白底、右 1px `#E5E7EB`、20px 内边距、独立滚动；**不可折叠**（去掉现有 200px 可折叠行为） |
| 品牌块 | `AIJobMate` 15px semibold + 灰色小标「求职助手 3.0」 |
| 导航分组 | 「面试修罗场」6 项 + 「我的」4 项，共 10 项全部渲染；组标题 11px 灰、字距 8% |
| 激活项 | 背景 `#EEF3FE`、文字 `#1E4ED8`、左缘 2px `#1E4ED8` 竖条；**任一屏只激活一项**，九屏里都是「职位匹配分析」 |
| 任务状态字 | 「职位匹配分析」项下第二行 10px 灰，只显示状态：结构化中 / 对齐中 / 已完成 / 暂无进行中的任务（**不放岗位名**） |
| 未实现导航项 | **纯视觉置灰**（`.is-disabled`）：多职位深度对比分析、简历优化、求职咨询、面试模拟题、模拟面试、基本信息、我的学习计划 |
| 已实现导航项 | 职位匹配分析（含页内 tab：新建匹配 / 历史记录）、我的JD、我的简历 |
| 顶栏 | 56px、白底、1px 下边框；左侧 12px 灰面包屑，右侧放本屏动作 |
| 底部块 | 1px 上分隔线 + 「帮助与反馈」+ 28px 头像 + 「账号」 |
| 页内 tab | S1/S8 用：「新建匹配 / 历史记录」，激活项 2px 主色下划线 |

## 6. 九屏逐屏规格

每屏给：布局要点（抄 Stitch 现状，不重画）/ 置灰项 / 后端依赖 / 验收点。

### S1 入口：新建匹配（阶段 4）
- 布局照现状：标题块 + 页内 tab + 左右两卡（JD 58% / 简历 42%）+ 全宽声明条 + 底部动作条。
- **置灰**：拖拽区与「PDF、DOCX、图片」（待阶段 4 后端解析上线则解除）、「查看一次示例报告」。
- **后端依赖**：文件上传端点 + 解析服务（§7.1）；脱敏与 90 天保留声明 ⇒ 后端保留策略（§7.4）。
- **验收**：JD 计数到 5,000 上限、<100 字拦截、简历走真实上传并显示「已识别 N 页 · 约 M 字」。

### S2 结构化确认（阶段 3，新增页面）
- 左侧要求表（要求项/层级/权重/原文位置/调整）+ 右侧 280px 权重分布卡 + 底部条。
- **不置灰**：后端接口已在，实现即可。
- 层级 pill：必须（浅红底深红字）/ 核心（浅蓝）/ 优先（浅灰）；门槛项的三段控件置灰 + 「锁定」文字（沿用 Stitch 现有画法）。
- 权重显示 **0.12 这样的小数**，不是百分比。
- **后端依赖**：`GET /requirements/{job_id}`；权重调整 `PATCH`（must/门槛 403）；`source_span` → 「JD 第 N 段」。
- **验收**：must 与门槛项不可调（403 + 置灰）；改权重只重算聚合，判定结果不变。

### S3 判定进行中（阶段 4）
- 保留真实进度（后端已按真实项数上报）与现有 7 阶段日志流。
- **改造**：把设计稿的 4 步 stepper（提交·结构化·对齐·报告）映射到真实 7 阶段（折叠为 4 段 + 段内明细）；新增「刚刚完成」逐条列表（数据从 SSE/轮询的已完成项取）。
- **置灰**：「预计还需 20 秒」（真实 ETA 未实现，且不可信）。
- **验收**：进度数字 = 真实项数；侧边栏不被挤掉；离开此页可用。

### S4 报告首屏（阶段 2）
- 布局照现状：结论带 40/60 两栏 + 门槛清单卡 + 证据矩阵卡 + 右侧「如何读这份报告」240px 卡。
- **新增/接通**：报告头部（岗位名 · 公司 · 生成日期 · 报告编号）、区间刻度轨道（区间仅 `score_range` 存在时显示）、覆盖度进度条、门槛清单 3/3 通过 + 「看 JD 原文」、一句话描述、矩阵计数 chips、读法右栏、导出 PDF。
- **条件渲染（不置灰）**：档位 pill ⇒ 仅 `band_enabled` 为真时显示，否则该位置显示「档位不出具」灰字；低稳定提示仅 `stability` 存在时显示。
- **置灰**：「导出 PDF」（本轮不做导出实现）。
- **后端依赖**：`ReportResponse` 增 `job_name/company_name/report_date/report_no`；`gate_items` 增 `source_span`；`summary` 增 `judged_count/total_count`。
- **验收**：首屏 30 秒可读（分数/覆盖/能不能投三件事都在首屏）。

### S5 证据矩阵与原文溯源（阶段 2）
- 三态 pill（满足 / 部分满足 / **简历未证明**）—— 主理人 2026-12-16 拍板**保留代码里的「简历未证明」**，前后端零改动；**Stitch 设计稿上的文案同步改成「简历未证明」**（设计稿不得与实现不一致）。
- 权重显示「权重 0.12 · 得分 4/5」双段（修掉现在渲染成百分比的问题）。
- **置灰**：溯源抽屉、原文高亮、页码行号、轨迹聚合句、「加载更多」（抽屉是最大的一块，本轮置灰）。
- **可接通**：现有 `SearchTracePanel` 的 `synonym_hits` 渲染；`synonyms_checked` 补进白名单渲染。
- **后端依赖**：`JudgementItem` 增 `source_span`（用于「看 JD 原文」）。

### S6 报告异常态四联（阶段 2）
- 把四个状态**并排成一屏 2×2**（设计稿形态），外壳只画一次。
- **修 bug**：门槛未通过时抑制档位 pill（现在不抑制）；未解析段落折叠要真赋值 `unparsed_note`（现在从不赋值 ⇒ 永远不渲染 ⇒ 置灰）；低稳定态只在 `stability` 存在时出现。
- **置灰**：未解析段落折叠（若阶段 2 不补赋值逻辑）。

### S7 单条反馈（阶段 2）
- 上下文条（引用要求原文 + 状态 pill）、异议类型改为 **radio chips 四型**（证据未被识别 / 判定偏松 / 判定偏严 / 其他），**提交前**就显示「反馈会进入人工复核队列。当前报告的分数与判定不会因此改变。」
- **后端依赖**：`POST /feedback` 已有；类型枚举与前端文案对齐（后端枚举值可保留，展示层映射）。
- **验收**：提交后分数不变（真机验）。

### S8 历史记录（阶段 5）
- 页内 tab 落在「历史记录」；列表行补 区间/覆盖度/状态标签/缓存命中标记/异议入口/筛选 chips/加载更多。
- **后端依赖**：列表接口补 `cached`、`rerun_remaining_seconds`、`coverage`、`score_range`、`status`。
- **置灰**：「加载更多」（分页未做）。

### S9 错误与拦截态六联（阶段 5）
- 六个错误码卡片（码/标题/解释/下一步动作），外壳只画一次。
- **后端依赖**：§7.2 六个码真实链路。
- 验收：每个码都能在真实路径上被触发并显示对应卡片（造测试数据，不靠手点）。

## 7. 后端补能力（阶段 4 为主，阶段 2/5 各带少量）

### 7.1 文件解析服务（新 `app/services/file_parse.py`）
- 支持：`.txt/.md`（直读）、`.pdf`（`pypdf` 抽文本层；无文本层 ⇒ 转图走 OCR）、`.docx`（`python-docx`）、`.png/.jpg`（OCR）。
- OCR 通道：**DashScope VL**（复用 `.env` 里已有的 `EMBEDDING_BASE_URL`/`EMBEDDING_API_KEY` 同一套阿里云凭据），单文件**最多 1 次** OCR 调用。
- 置信度低于阈值 ⇒ 返回 `E_OCR_LOW`；文件损坏/加密/无法解析 ⇒ `E_PARSE_FAILED`。
- **预算口径**：OCR 调用**不计入**判定链的 60 次模型调用预算（PRD §性能与成本 只覆盖判定链），但**计入墙钟**，且单文件只 1 次调用。
- 新增端点：`POST /analysis/upload`（multipart）→ 返回 `{text, pages, chars, warnings[]}`；前端上传后回填到既有「简历文本」字段。**不新增分析链路**，只新增输入侧。

### 7.2 六个错误码的真实链路

| 码 | 触发点 | 产生位置 | 前端形态 |
|---|---|---|---|
| `E_PARSE_FAILED` | 文件损坏/加密/非文本 | `file_parse` | S9 卡 1 + 上传区行内错误 |
| `E_NOT_JD` | JD 未识别到职责/任职要求段落 | 结构化前置校验（**当前无此校验，需新增**） | S9 卡 2 + 入口页警告（可继续） |
| `E_OCR_LOW` | OCR 置信度低 | `file_parse` | S9 卡 3 + 上传区行内错误 |
| `E_SCHEMA_INVALID` | 模型输出不合契约 ⇒ 规则化降级 | 已有降级路径（`structuring.py:347`），需**改为真产出该码并标记 degraded** | S9 卡 4（灰条「系统已自动降级」）+ 报告页降级条 |
| `E_TIMEOUT` | 关键节点超时 | 已有 | S9 卡 5（可重试） |
| `E_RERUN_LIMIT` | 24h 内重复评分 | 创建接口命中缓存时（现在是 `cached=true`） | S9 卡 6 + 入口页/历史页阻断态 |
- `E_INTERNAL` 保留为兜底码（PRD 表外），前端归入「未知错误」，**不进 S9 六联**。

### 7.3 透传型字段扩展（不碰判定逻辑）
- `ReportResponse` 增：`job_name`、`company_name`、`report_date`、`report_no`、`judged_count`、`total_count`。
- `JudgementItem` 增：`source_span`（req 级 + ev 级）。
- 列表接口增：`cached`、`rerun_remaining_seconds`、`coverage`、`score_range`、`status`。
- **报告编号规则**：`R-{job_id 或 4 位序列}`，实现时定死一种并写进 spec 附录。

### 7.4 数据保留与脱敏
- 「简历仅用于本次分析，正文按占位符脱敏，报告默认保留 90 天，可随时删除」是**可兑现的产品承诺** ⇒ 要么真做（保留期清理任务 + 删除入口），要么置灰。
- 本方案：**真做最小版** —— 报告快照落 `expires_at = created_at + 90 天`，后台定时任务清理过期报告；报告页给「删除这份报告」入口；脱敏在上传解析时做（手机号/邮箱/身份证占位符化）。
- 若阶段 4 排期不够 ⇒ 该声明**整体置灰**（不留半承诺）。

## 8. Stitch 回写流程（每阶段收尾即回写，最后统一复核）

1. 改完一屏 ⇒ 本地渲染核对：Playwright 打开该屏 HTML，1440×1024 截图，与 Stitch 原图逐处比对（设计语言不得漂移）。
2. 回写：`update_screen` + `htmlCodeBase64` + `updateMask=["html_code"]`。
3. 复核：`list_screens` 看更新时间、`get_screen` + `download_file` 回读比对 sha256。
4. **先备份**：动手前把 9 屏原始 HTML 存到 `.stitch/work/screens_backup/`（派生物，不入库）。
5. 回写后 Stitch 页面上 `screenshot` 字段为空是正常的（项目本来就是 HTML 实时渲染，`screenshot: {}`）。

## 9. 验收与回归

| 关卡 | 动作 |
|---|---|
| 每阶段末 | `pytest`（后端改动时）、`vitest run`（前端改动时）、`npx playwright test`（e2e 涉及页面结构时） |
| 视觉 | 真机（Edge + Playwright）跑本地前后端，逐屏截图与 Stitch 屏对照：布局、令牌、三态色、置灰态 |
| 置灰 | 每个置灰元素必须：无 hover、无点击、无 `aria-disabled=false`、文案与设计稿一致 |
| 回归 | 判定层读数**不变**：冻结的验收样本与已记录读数逐位比对（判定层不动的自证） |

## 10. 分期

| 阶段 | 产出 | 依赖 | 风险 |
|---|---|---|---|
| 0 地基 | 令牌 CSS 变量、`.is-disabled`、组件类、naive-ui 主题对齐 | — | 低 |
| 1 外壳 | 侧栏/顶栏/面包屑/任务状态字/页内 tab/底部块/导航置灰 | 0 | 中（e2e 依赖 DOM 结构） |
| 2 报告域 | S4/S5/S6/S7 重排 + 透传字段 + 报告页 bug 修 | 0,1 | 中高（Report.vue 1056 行） |
| 3 结构化确认 | S2 新页 + requirements/权重调整接通 | 0,1,2 | 中（403 与锁定态） |
| 4 流程域 | S1/S3 + 上传解析 + 六码链路 + 90 天保留与删除入口 + 脱敏 | 1,2 | 高（新依赖 + 外部 OCR） |
| 5 收口 | S8/S9 + 列表字段（缓存命中 / 24h 剩余 / 覆盖度 / 区间） | 2,4 | 中 |
| 6 回写与走查 | 九屏回写 Stitch + 真机对照 + 全量回归 | 全部 | 低 |

每阶段结束 ⇒ 更新本 spec 的「进度」小节 + 单独 commit（提交信息用文件传，避免反引号被当命令执行）。

## 11. 风险与对策

| 风险 | 对策 |
|---|---|
| 改前端时误改判定相关字段/文案 | 判定层只读清单：不动 `backend/app/services/{structuring,model_judging,aggregation,scoring,band_lines}.py` 的口径逻辑；后端改动只加**透传字段**与**输入侧解析** |
| 大规模模板重写打爆 e2e | e2e 以文本查询为主 ⇒ **保留全部既有文案**；改 DOM 前先跑基线并记录条数 |
| OCR 外部依赖与成本 | 只在「PDF 无文本层 / 图片」时调用；每文件 1 次；失败降级 `E_OCR_LOW`，不阻塞主链路 |
| Stitch 回写覆盖原稿 | 先备份 9 屏 HTML；每次回写后回读比对 |
| 90 天保留做一半 | §7.4 二选一，不留半承诺 |
| `E_NOT_JD` 是新增校验，可能误伤正常 JD | 阈值取宽（未识别到职责/任职要求段落且长度足够才拦），拦后**允许继续**（PRD 用例：确认后仍可继续） |

## 12. 待主理人拍板（不拍就按括号里的默认走）

1. ~~三态文案~~ **已拍板：保留「简历未证明」**（2026-12-16），设计稿屏上文案同步改。
2. 上传白名单与上限：`.txt/.md/.pdf/.docx/.png/.jpg`、单份 ≤10MB（默认照此）。
3. 报告编号规则（默认 `R-{4 位递增序列}`，落库自增）。
4. 90 天保留与删除入口：真做最小版（默认真做；排期不够则整条置灰）。
5. OCR 通道用 DashScope VL（默认；需确认阿里云 key 有 VL 调用权限与额度）。

## 13. 进度

| 日期 | 阶段 | 状态 |
|---|---|---|
| 2026-12-16 | 0–6 | 设计稿已写并提交（`c67ef86`）⇒ **主理人过目通过** ⇒ 转 writing-plans |
| 2026-12-16 | 拍板 | ① 三态文案 = **保留「简历未证明」**（设计稿同步改）② 90 天保留 = **真做最小版** ③ OCR 通道 = **DashScope VL** ④ 交付物 = Stitch 九屏 + 前端一起改 ⑤ 前端范围 = 外壳 + 九屏逐屏 ⑥ 后端允许补新能力 ⑦ 技术路线 = CSS 变量 + scoped CSS ⑧ 置灰 = **纯视觉置灰、无标记** |
