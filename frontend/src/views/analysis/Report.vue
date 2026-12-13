<template>
  <div class="report-page">
    <!-- 加载中 -->
    <n-skeleton v-if="loading" :repeat="4" />

    <n-result v-else-if="errorMsg" status="error" title="加载失败">
      <template #footer>
        <p class="err">{{ errorMsg }}</p>
        <n-button @click="load">重试</n-button>
      </template>
    </n-result>

    <template v-else-if="report">
      <!-- 不可投置顶（仅门槛「不通过」触发） -->
      <n-alert v-if="gateBlocked" type="error" :bordered="false" class="block-alert">
        <template #default>
          <strong>不可投</strong>
          <span class="alert-detail">{{ blockedDetail }}</span>
        </template>
      </n-alert>

      <!-- 门槛「未提及」提示：不置顶不可投，档位照常 -->
      <n-alert v-else-if="gateUnknown > 0" type="warning" :bordered="false" class="block-alert">
        {{ gateUnknown }} 项硬性条件在简历中未提及，无法确认
      </n-alert>

      <!-- 降级 -->
      <n-alert v-if="report.degraded" type="default" :bordered="false" class="block-alert">
        {{ degradedNote }}
      </n-alert>

      <!-- ============ 区块一：结论条 ============ -->
      <n-card :bordered="false" class="block">
        <div class="conclusion">
          <div class="score-block">
            <div class="score-value">
              <template v-if="report.coverage_insufficient || report.score === null">
                <span class="score-none">不出分</span>
              </template>
              <template v-else>
                {{ scoreText }}
                <span v-if="report.score_range" class="score-range">
                  （{{ Math.round(report.score_range[0]) }}—{{ Math.round(report.score_range[1]) }}）
                </span>
              </template>
            </div>
            <div class="score-meta">
              <n-tag v-if="bandText" size="small" :type="bandType" round>{{ bandText }}</n-tag>
              <span class="meta-item">证据覆盖 {{ coveragePercent }}%</span>
            </div>
          </div>

          <div class="conclusion-text">
            <p v-if="report.gate_conclusion" class="gate-line">{{ report.gate_conclusion }}</p>
            <p v-if="stabilityNote" class="stability-line">{{ stabilityNote }}</p>
            <p v-if="report.coverage_insufficient" class="warn-line">
              证据覆盖不足（{{ coveragePercent }}%），本次只给证据矩阵，不出分数与档位。
            </p>
          </div>
        </div>
      </n-card>

      <!-- ============ 区块二：门槛清单 ============ -->
      <n-card v-if="report.gate_items.length" title="硬性条件" :bordered="false" class="block">
        <template #header-extra>
          <n-space size="small">
            <n-tag size="small" type="success" round>通过 {{ gateSummary['通过'] || 0 }}</n-tag>
            <n-tag size="small" type="error" round>不通过 {{ gateSummary['不通过'] || 0 }}</n-tag>
            <n-tag size="small" type="warning" round>未提及 {{ gateSummary['未提及'] || 0 }}</n-tag>
          </n-space>
        </template>

        <n-list>
          <n-list-item v-for="g in report.gate_items" :key="g.req_code" class="gate-item">
            <n-thing>
              <template #header>
                <div class="gate-header">
                  <n-tag size="small" :type="gateTagType(g.state)" round>{{ gateLabel(g.state) }}</n-tag>
                  <span class="gate-text">{{ g.text }}</span>
                  <n-tag v-if="g.bypassable === true" size="small" round>可绕过</n-tag>
                </div>
              </template>
              <template #description>
                <span class="gate-reason">{{ g.reason }}</span>
                <div v-if="g.conflict_quote" class="conflict-quote">
                  「{{ g.conflict_quote }}」
                </div>
                <!-- 检索范围：PRD §报告「可展开查看检索范围」——
                     门槛项同样要看得到它检索了什么。 -->
                <search-trace-panel :trace="g.search_trace" />
              </template>
            </n-thing>
          </n-list-item>
        </n-list>
      </n-card>

      <!-- ============ 区块三：证据矩阵 ============ -->
      <n-card title="证据矩阵" :bordered="false" class="block">
        <template #header-extra>
          <n-space size="small" align="center">
            <n-input
              v-model:value="filterText"
              size="small"
              placeholder="搜索要求"
              clearable
              style="width: 180px"
            />
            <n-select
              v-model:value="filterState"
              size="small"
              :options="stateOptions"
              style="width: 130px"
            />
          </n-space>
        </template>

        <n-empty v-if="filteredJudgements.length === 0" description="没有匹配的要求项" />

        <div v-for="j in filteredJudgements" :key="j.req_code" class="judge-row">
          <div class="judge-head">
            <n-tag size="small" :type="stateTagType(j.state)" round>{{ j.state }}</n-tag>
            <span class="judge-text">{{ j.text }}</span>
            <n-tag size="small" round>{{ levelLabel(j.level) }}</n-tag>
            <span class="judge-weight">权重 {{ (j.weight * 100).toFixed(0) }}%</span>
            <n-tag v-if="j.score" size="small" :type="scoreTagType(j.score)" round>{{ j.score }} 分</n-tag>
          </div>

          <p v-if="j.reason" class="judge-reason">{{ j.reason }}</p>
          <p v-if="j.missing" class="judge-missing">缺失：{{ j.missing }}</p>

          <!-- 命中口径：命中数是怎么来的（「命中 0 项」有检索为空与模型全否
               两种完全不同的成因）。**只读 hits_basis 这一个键** ——
               search_trace 里还有模型原文（model_reasoning_raw）与
               accepted_detail[].why，不许整个渲染出来。
               位置就在已有的理由区下面，不新开区域。 -->
          <p v-if="hitsBasisText(j)" class="judge-basis">
            命中口径：{{ hitsBasisText(j) }}
          </p>

          <!-- 降级标记：search_trace 只在兜底判定的条目上有 fallback_error
               或 sampling_fallback_error，正常判定出来的条目 search_trace
               是 null 或没有这两个键。
               **只读这两个键** —— search_trace 里还有模型原文
               （model_reasoning_raw）与 accepted_detail[].why，不许整个渲染出来。 -->
          <p v-if="fallbackText(j)" class="judge-fallback">
            降级：{{ fallbackText(j) }}
          </p>

          <!-- 检索范围：PRD §报告「可展开查看检索范围」——
               「简历中未找到相关描述，可展开查看检索范围」这句话
               说的就是这块面板。**只渲染白名单字段**。 -->
          <search-trace-panel :trace="j.search_trace" />

          <!-- JD 内部矛盾：两条都保留，但要让用户看见它们打架 -->
          <p v-if="j.conflict" class="judge-conflict">
            JD 里这条和别的条目要求打架，已保留并标出
          </p>

          <!-- 引用的简历原文 -->
          <div v-if="j.cited_evidence.length" class="quotes">
            <div
              v-for="ev in j.cited_evidence"
              :key="ev.ev_code"
              class="quote"
              :class="{ 'quote-focus': focusedQuote === ev.ev_code }"
              @click="focusQuote(ev.ev_code)"
            >
              <div class="quote-head">
                <n-tag size="tiny" round>{{ ev.role || '参与' }}</n-tag>
                <span v-if="ev.source" class="quote-source">{{ ev.source }}</span>
                <span v-if="ev.time_range?.start_year" class="quote-time">
                  {{ ev.time_range.start_year }}–{{ ev.time_range.end_year || '至今' }}
                </span>
                <span v-if="ev.result_quant" class="quote-quant">{{ ev.result_quant }}</span>
              </div>
              <blockquote class="quote-body">{{ ev.raw_quote }}</blockquote>
            </div>
          </div>
          <p v-else class="no-quote">未找到对应原文</p>

          <!-- 权重调整 -->
          <div class="weight-row">
            <n-slider
              v-if="adjustable(j)"
              :value="coefficientOf(j.req_code)"
              :min="0.5"
              :max="1.5"
              :step="0.5"
              :marks="{ 0.5: '0.5', 1: '1.0', 1.5: '1.5' }"
              :disabled="adjusting === j.req_code"
              class="slider"
              @update:value="(v: number) => onAdjust(j, v)"
            />
            <span v-else class="locked">
              <n-icon size="14"><LockClosedOutline /></n-icon>
              {{ lockReason(j) }}
            </span>
          </div>

          <!-- 反馈 -->
          <div class="feedback-row">
            <n-button size="tiny" quaternary @click="openFeedback(j)">
              <n-icon size="13"><ChatboxOutline /></n-icon>
              有异议
            </n-button>
            <span v-if="feedbackSent.has(j.req_code)" class="feedback-done">已收到反馈</span>
          </div>
        </div>
      </n-card>

      <!-- ============ 区块四：亮点 ============ -->
      <n-card v-if="report.highlights.length" title="亮点" :bordered="false" class="block">
        <p class="block-hint">这几条是你简历里最有力的部分，改简历时别删。</p>
        <div v-for="h in report.highlights" :key="h.req_code" class="highlight">
          <n-tag size="small" type="success" round>{{ h.score }} 分</n-tag>
          <div class="highlight-body">
            <div class="highlight-text">{{ h.text }}</div>
            <blockquote v-if="h.quote" class="quote-body">「{{ h.quote }}」</blockquote>
          </div>
        </div>
      </n-card>

      <!-- ============ 区块五：能力差距与补料建议（V3.2） ============ -->
      <!--
        位置在亮点之后 —— PRD 要求先亮点压焦虑，再谈差距；
        未解析段落之前。items 为空 ⇒ 整块不渲染（与亮点同款 v-if）。
        ⚠️ ask 是后端模板生成的补料反问（条件句），**前端原样展示，不改写**；
        这一块只指出「要补哪类信息」，不给简历改写文案。
      -->
      <n-card v-if="report.gaps?.items.length" title="能力差距与补料建议" :bordered="false" class="block">
        <p class="block-hint">
          这几条是判定认为还差信息的地方，按轻重缓急排序 —— 前三条最该先补。
          每条给一个补料反问：条件成立就补上对应信息，不成立就忽略。
        </p>
        <div v-for="gap in topGaps" :key="gap.req_code" class="gap-item gap-top">
          <div class="gap-head">
            <n-tag size="small" :type="gapCategoryTagType(gap.category)" round>{{ gap.category }}</n-tag>
            <n-tag size="small" :type="gapSeverityTagType(gap.severity)" round>{{ gap.severity }}</n-tag>
            <span class="gap-text">{{ gap.text }}</span>
          </div>
          <blockquote class="quote-body gap-ask">{{ gap.ask }}</blockquote>
          <div class="gap-hint">
            <template v-if="gapEvCodes(gap.evidence_hint).length">
              <span>相关引用：</span>
              <span
                v-for="code in gapEvCodes(gap.evidence_hint)"
                :key="code"
                class="gap-ev"
                :class="{ 'gap-ev-focus': focusedQuote === code }"
                @click="focusQuote(code)"
              >{{ code }}</span>
            </template>
            <span v-else-if="gapEndYear(gap.evidence_hint) !== null" class="gap-time">
              证据截至 {{ gapEndYear(gap.evidence_hint) }} 年
            </span>
          </div>
        </div>

        <n-collapse
          v-if="(report.gaps.hidden_count || 0) > 0"
          class="gaps-collapse"
          :default-expanded-names="[]"
          accordion
        >
          <n-collapse-item :title="`其余 ${report.gaps.hidden_count} 条差距`" name="more-gaps">
            <div v-for="gap in restGaps" :key="gap.req_code" class="gap-item">
              <div class="gap-head">
                <n-tag size="small" :type="gapCategoryTagType(gap.category)" round>{{ gap.category }}</n-tag>
                <n-tag size="small" :type="gapSeverityTagType(gap.severity)" round>{{ gap.severity }}</n-tag>
                <span class="gap-text">{{ gap.text }}</span>
              </div>
              <blockquote class="quote-body gap-ask">{{ gap.ask }}</blockquote>
              <div class="gap-hint">
                <template v-if="gapEvCodes(gap.evidence_hint).length">
                  <span>相关引用：</span>
                  <span
                    v-for="code in gapEvCodes(gap.evidence_hint)"
                    :key="code"
                    class="gap-ev"
                    :class="{ 'gap-ev-focus': focusedQuote === code }"
                    @click="focusQuote(code)"
                  >{{ code }}</span>
                </template>
                <span v-else-if="gapEndYear(gap.evidence_hint) !== null" class="gap-time">
                  证据截至 {{ gapEndYear(gap.evidence_hint) }} 年
                </span>
              </div>
            </div>
          </n-collapse-item>
        </n-collapse>
      </n-card>

      <!-- 未解析段落 -->
      <n-card v-if="report.unparsed_note" title="未解析的段落" :bordered="false" class="block">
        <n-alert type="warning" :bordered="false">{{ report.unparsed_note }}</n-alert>
      </n-card>

      <!-- ============ 过程记录（拦截与降级） ============ -->
      <!--
        ⚠️ **这一段以前根本不存在** ✓ ✓ ——
        「引用回查失败被剔除」这类事只发生在服务端内存里 ✓ ✗
        → 用户与排查者都**查不到** ✓ ✗ → PRD §上线门槛第 3 条
        「**拦截日志可查**」不成立 ✓ ✗。
        ⚠️ **默认折叠** ✓ ✓ —— 这些是排查信息，不是主结论 ✓ ✓
        → 但**必须在** ✓ ✓ —— 藏起来就等于没有 ✓ ✓。
      -->
      <n-card v-if="report.notes && report.notes.length" title="过程记录" :bordered="false" class="block">
        <p class="block-hint">
          评分过程中系统自己发现并处理过的问题。引用对不上原文的证据会被剔除，
          模型某一步失败时会退回规则匹配 —— 这里逐条列出来。
        </p>
        <n-collapse class="notes-collapse" :default-expanded-names="[]" accordion>
          <n-collapse-item :title="`本次共 ${report.notes.length} 条`" name="notes">
            <ul class="note-list">
              <li v-for="(n, i) in report.notes" :key="i" class="note-item">{{ n }}</li>
            </ul>
          </n-collapse-item>
        </n-collapse>
      </n-card>
    </template>

    <!-- 反馈弹窗 -->
    <n-modal v-model:show="showFeedback" preset="card" title="提交异议" style="width: 480px">
      <n-form>
        <n-form-item label="类型">
          <n-select v-model:value="feedbackType" :options="feedbackTypes" />
        </n-form-item>
        <n-form-item label="说明">
          <n-input
            v-model:value="feedbackNote"
            type="textarea"
            :rows="4"
            placeholder="哪一条判定与事实不符？"
          />
        </n-form-item>
      </n-form>
      <template #action>
        <n-space justify="end">
          <n-button @click="showFeedback = false">取消</n-button>
          <n-button type="primary" :loading="submittingFeedback" @click="sendFeedback">提交</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useMessage } from 'naive-ui'
import { ChatboxOutline, LockClosedOutline } from '@vicons/ionicons5'
import {
  adjustWeight,
  getReport,
  submitFeedback,
  FeedbackResponse,
  JudgementItem,
  ReportResponse
} from '@/api/analysis'
import SearchTracePanel from '@/components/SearchTracePanel.vue'

const route = useRoute()
const message = useMessage()

const jobId = computed(() => Number(route.params.id))

const report = ref<ReportResponse | null>(null)
const loading = ref(true)
const errorMsg = ref('')

const filterText = ref('')
const filterState = ref<string | null>(null)

const adjusting = ref('')
const coefficients = ref<Record<string, number>>({})

const showFeedback = ref(false)
const feedbackTarget = ref<JudgementItem | null>(null)
const feedbackType = ref('judgement_wrong')
const feedbackNote = ref('')
const submittingFeedback = ref(false)
const feedbackSent = ref<Set<string>>(new Set())

const focusedQuote = ref('')

const stateOptions = [
  { label: '全部状态', value: null },
  { label: '满足', value: '满足' },
  { label: '部分满足', value: '部分满足' },
  { label: '简历未证明', value: '简历未证明' }
]

const feedbackTypes = [
  { label: '判定不准确', value: 'judgement_wrong' },
  { label: '引用原文有误', value: 'evidence_wrong' },
  { label: '权重不合理', value: 'weight_wrong' },
  { label: '其他', value: 'other' }
]

onMounted(load)

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    report.value = await getReport(jobId.value)
  } catch (e: any) {
    errorMsg.value = e?.detail || '加载报告失败'
  } finally {
    loading.value = false
  }
}

// ---------------------------------------------------------------- 结论条

const coveragePercent = computed(() => {
  const c = report.value?.coverage ?? 0
  return Math.round(c * 100)
})

// 分数保留一位小数。
//
// 后端给的是浮点原值（53.84684041413781），直接渲染出来像机器吐的 ——
// 报告是给人看的，精度到小数点后一位已经够了，再多是噪声。
const scoreText = computed(() => {
  const s = report.value?.score
  if (s === null || s === undefined) return ''
  return Number(s).toFixed(1)
})

const gateSummary = computed(() => report.value?.gate_summary || {})

const gateBlocked = computed(() => (gateSummary.value['不通过'] || 0) > 0)

const gateUnknown = computed(() => gateSummary.value['未提及'] || 0)

const blockedDetail = computed(() => {
  const items = (report.value?.gate_items || []).filter(g => g.state === '不通过')
  if (!items.length) return ''
  return items.map(g => g.text).join('；')
})

/** 档位：低稳定时给区间，锚定集未达标时不显示 */
const bandText = computed(() => {
  const r = report.value
  if (!r) return ''
  if (!r.band_enabled) return ''
  const range = r.stability?.band_range
  if (r.stability?.low && range && range.length === 2) {
    return `${range[0]}—${range[1]}（低稳定）`
  }
  return r.band || ''
})

const bandType = computed(() => {
  const t = bandText.value
  if (t.includes('优秀')) return 'success'
  if (t.includes('良好')) return 'info'
  return 'warning'
})

const stabilityNote = computed(() => {
  const r = report.value
  if (!r?.stability) return ''
  if (r.stability.low) return r.stability.note
  return ''
})

// ---------------------------------------------------------------- 降级

// 降级标记的文案 —— **只读两个键**，不许把整个 search_trace 渲染出来
// （里面有模型原文 model_reasoning_raw，可能含禁词）。
//
// 两个键对应两种降级（PRD §失败处理表第 338 行「标注受影响的条目」）：
// - fallback_error：主判定失败，整条退回规则匹配；
// - sampling_fallback_error：采样轮有结论退回规则匹配（分数可能来自规则匹配那轮）。
function fallbackText(j: any): string {
  const t = j?.search_trace
  if (!t) return ''
  return t.fallback_error || t.sampling_fallback_error || ''
}

// 命中口径的文案 —— **只读 hits_basis 这一个键**，不许把整个 search_trace
// 渲染出来（里面有模型原文 model_reasoning_raw，可能含禁词）。
//
// 它回答的是「命中数是怎么来的」：模型采纳了几条证据、算成几项命中，
// 还是「检索到了但一条都没采纳」。没有它，用户只看到档位，
// 看不到档位是怎么来的。
function hitsBasisText(j: any): string {
  const t = j?.search_trace
  if (!t) return ''
  return t.hits_basis || ''
}

// 降级告警的文案。
//
// degraded 的四个来源里，结构化失败、证据抽取失败、逐项判定失败都是
// 模型调用失败，只有第四个是调用超预算 —— 原来只写「超预算」不准确。
// 「已标注受影响的条目」这半句只有在确实存在逐条降级标记时才能说：
// 结构化降级、证据抽取降级不会逐条标记。
const degradedNote = computed(() => {
  const head = '本次部分结论基于规则匹配（模型调用失败或超预算）'
  const items = report.value?.judgements || []
  const hasMarked = items.some(j => !!fallbackText(j))
  return hasMarked ? `${head}，已标注受影响的条目。` : `${head}。`
})

// ---------------------------------------------------------------- 门槛

function gateTagType(state: string): 'success' | 'error' | 'warning' {
  if (state === '通过') return 'success'
  if (state === '不通过') return 'error'
  return 'warning'
}

/** PRD 文案规范：通过=已满足；不通过=冲突；未提及=未找到描述 */
function gateLabel(state: string): string {
  if (state === '通过') return '已满足'
  if (state === '不通过') return '不通过'
  return '未提及'
}

// ---------------------------------------------------------------- 矩阵

const filteredJudgements = computed(() => {
  const items = report.value?.judgements || []
  const text = filterText.value.trim()
  return items.filter(j => {
    if (filterState.value && j.state !== filterState.value) return false
    if (text && !j.text.includes(text)) return false
    return true
  })
})

function stateTagType(state: string): 'success' | 'warning' | 'default' {
  if (state === '满足') return 'success'
  if (state === '部分满足') return 'warning'
  return 'default'
}

function scoreTagType(score: number): 'success' | 'info' | 'warning' | 'default' {
  if (score >= 5) return 'success'
  if (score >= 3) return 'info'
  return 'warning'
}

function levelLabel(level: string): string {
  const map: Record<string, string> = {
    must: '必须',
    core: '核心',
    nice: '加分',
    plus: '优先'
  }
  return map[level] || level
}

function focusQuote(evCode: string) {
  focusedQuote.value = focusedQuote.value === evCode ? '' : evCode
}

// ---------------------------------------------------------------- 能力差距（V3.2）

// 差距块是纯展示：分类、分级、排序都由后端 gap_analysis 算好（规格 §3/§4），
// 前端只负责选色。类别 tag 五类各有其色；严重度 tag 沿 P1（红）→ P4（灰）
// 递减 —— P1 要一眼看出最急。
const topGaps = computed(() => (report.value?.gaps?.items || []).slice(0, 3))

const restGaps = computed(() => (report.value?.gaps?.items || []).slice(3))

function gapCategoryTagType(category: string): 'error' | 'warning' | 'info' | 'default' {
  if (category === '核心栈缺证') return 'error'
  if (category === '时效过期' || category === '年限门槛未达') return 'warning'
  if (category === '角色旁观') return 'info'
  return 'default' // 缺量化（提升项 —— 灰色，定位是「提升」不是「缺陷」）
}

function gapSeverityTagType(severity: string): 'error' | 'warning' | 'info' | 'default' {
  if (severity === 'P1') return 'error'
  if (severity === 'P2') return 'warning'
  if (severity === 'P3') return 'info'
  return 'default' // P4
}

// evidence_hint 是「ev_code 列表或 end_year」二选一（规格 §5）：
// 列表 → 渲染可点引用，点击复用证据矩阵的聚焦逻辑（focusQuote）；
// 数字 → 渲染「证据截至 xx 年」（时效类）。
function gapEvCodes(hint: string[] | number): string[] {
  return Array.isArray(hint) ? hint : []
}

function gapEndYear(hint: string[] | number): number | null {
  return typeof hint === 'number' ? hint : null
}

// ---------------------------------------------------------------- 权重调整

/**
 * must 项与门槛项不可调（PRD §权重第 3 条）。
 *
 * 这里判的是 `level === 'must'` 或 `gate_state` 有值 ——
 * 门槛项在报告里 gate_state 一定非空（不是 null）。
 */
function adjustable(j: JudgementItem): boolean {
  if (j.level === 'must') return false
  if (j.gate_state) return false
  return true
}

function lockReason(j: JudgementItem): string {
  if (j.level === 'must') return '必须项不可调权重'
  if (j.gate_state) return '硬性条件不可调权重'
  return '不可调'
}

function coefficientOf(reqCode: string): number {
  return coefficients.value[reqCode] ?? 1
}

async function onAdjust(j: JudgementItem, coefficient: number) {
  if (!adjustable(j)) return
  adjusting.value = j.req_code
  try {
    const res = await adjustWeight(jobId.value, {
      req_code: j.req_code,
      coefficient
    })
    coefficients.value = { ...coefficients.value, [j.req_code]: coefficient }
    if (report.value) {
      report.value.score = res.score
      report.value.coverage = res.coverage
      // 权重变了，逐项权重也要跟着更新
      for (const item of report.value.judgements) {
        const w = res.requirement_weights[item.req_code]
        if (typeof w === 'number') item.weight = w
      }
    }
    message.success('权重已调整，分数已重算')
  } catch (e: any) {
    message.error(e?.detail || '调整失败')
  } finally {
    adjusting.value = ''
  }
}

// ---------------------------------------------------------------- 反馈

function openFeedback(j: JudgementItem) {
  feedbackTarget.value = j
  feedbackType.value = 'judgement_wrong'
  feedbackNote.value = ''
  showFeedback.value = true
}

async function sendFeedback() {
  if (!feedbackTarget.value) return
  submittingFeedback.value = true
  try {
    const judgementId = feedbackTarget.value.judgement_id
    if (judgementId === null || judgementId === undefined) {
      message.error('未找到该条判定，无法提交反馈')
      return
    }
    const res: FeedbackResponse = await submitFeedback({
      judgement_id: judgementId,
      type: feedbackType.value,
      user_note: feedbackNote.value || null
    })
    feedbackSent.value = new Set([...feedbackSent.value, feedbackTarget.value.req_code])
    showFeedback.value = false
    message.success(res.score_unchanged ? '反馈已收到，评分不受影响' : '反馈已收到')
  } catch (e: any) {
    message.error(e?.detail || '反馈提交失败')
  } finally {
    submittingFeedback.value = false
  }
}
</script>

<style scoped>
.report-page {
  max-width: 1000px;
  margin: 0 auto;
  width: 100%;
  min-width: 0;
}

.block {
  border-radius: 12px;
  margin-bottom: 16px;
  box-shadow: 0 1px 3px rgba(0,0,0,0.06);
}

.block-alert {
  margin-bottom: 16px;
  border-radius: 8px;
}

.alert-detail {
  margin-left: 8px;
  font-weight: normal;
}

/* 结论条 */
.conclusion {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
}

.score-value {
  font-size: 44px;
  font-weight: 700;
  color: #1E293B;
  line-height: 1.1;
}

.score-none {
  font-size: 28px;
  color: #94A3B8;
}

.score-range {
  font-size: 16px;
  font-weight: 500;
  color: #64748B;
  margin-left: 6px;
}

.score-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
}

.meta-item {
  font-size: 13px;
  color: #64748B;
}

.conclusion-text {
  flex: 1;
  min-width: 260px;
  text-align: right;
}

.gate-line,
.stability-line,
.warn-line {
  font-size: 13px;
  color: #64748B;
  margin-top: 4px;
}

.warn-line {
  color: #F59E0B;
}

.block-hint {
  font-size: 13px;
  color: #64748B;
  margin-bottom: 12px;
}

/* 过程记录（拦截与降级） */
.note-list {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  color: #475569;
  line-height: 1.7;
}

.note-item {
  margin: 0;
}

/* 门槛 */
.gate-item {
  padding: 10px 0;
}

.gate-header {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.gate-text {
  font-weight: 500;
}

.gate-reason {
  font-size: 13px;
  color: #64748B;
}

.conflict-quote {
  margin-top: 6px;
  padding: 8px 12px;
  background: #FEF2F2;
  border-left: 3px solid #EF4444;
  border-radius: 4px;
  font-size: 13px;
  color: #991B1B;
}

/* 矩阵 */
.judge-row {
  padding: 16px 0;
  border-bottom: 1px solid #F1F5F9;
}

.judge-row:last-child {
  border-bottom: none;
}

.judge-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.judge-text {
  font-weight: 500;
  color: #1E293B;
}

.judge-weight {
  font-size: 12px;
  color: #94A3B8;
}

.judge-reason {
  margin-top: 8px;
  font-size: 13px;
  color: #475569;
  white-space: pre-line;
}

.judge-missing {
  margin-top: 4px;
  font-size: 13px;
  color: #F59E0B;
}

/* 降级标记：跟 .judge-missing 同一档（字号、间距一致），
   颜色再压暗一点，别抢「缺失」的戏，也不另造一套视觉语言 */
.judge-fallback {
  margin-top: 4px;
  font-size: 13px;
  color: #B45309;
}

/* 命中口径：解释命中数是怎么来的 —— 跟降级标记同一档，
   灰色一点（它是解释，不是提示） */
.judge-basis {
  margin-top: 4px;
  font-size: 13px;
  color: #64748B;
}

/* 矛盾提示 —— 用警示色，但不用「不可投」那套红，
   矛盾是 JD 的问题，不是用户简历的问题 */
.judge-conflict {
  margin-top: 4px;
  font-size: 13px;
  color: #B45309;
  background: #FFFBEB;
  border-left: 3px solid #F59E0B;
  padding: 4px 10px;
  border-radius: 0 4px 4px 0;
}

.quotes {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.quote {
  padding: 10px 12px;
  background: #F8FAFC;
  border-left: 3px solid #CBD5E1;
  border-radius: 4px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}

.quote:hover,
.quote-focus {
  border-left-color: #3B82F6;
  background: #EFF6FF;
}

.quote-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.quote-source,
.quote-time,
.quote-quant {
  font-size: 11px;
  color: #94A3B8;
}

.quote-quant {
  color: #10B981;
}

.quote-body {
  margin: 0;
  padding-left: 10px;
  border-left: 2px solid #E2E8F0;
  color: #475569;
  font-size: 13px;
  line-height: 1.6;
}

.no-quote {
  margin-top: 8px;
  font-size: 13px;
  color: #94A3B8;
}

/* 权重 */
.weight-row {
  margin-top: 12px;
  min-height: 34px;
  display: flex;
  align-items: center;
}

.slider {
  max-width: 320px;
  width: 100%;
}

.locked {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: #94A3B8;
}

/* 反馈 */
.feedback-row {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 10px;
}

.feedback-done {
  font-size: 12px;
  color: #10B981;
}

/* 亮点 */
.highlight {
  display: flex;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid #F1F5F9;
}

.highlight:last-child {
  border-bottom: none;
}

.highlight-body {
  flex: 1;
  min-width: 0;
}

.highlight-text {
  font-weight: 500;
  margin-bottom: 6px;
}

/* 能力差距（V3.2）—— 沿用 block/quote/tag 视觉语言：
   行距与亮点一致，反问句套 quote-body，引用小片 hover 高亮与 .quote 同款 */
.gap-item {
  padding: 12px 0;
  border-bottom: 1px solid #F1F5F9;
}

.gap-item:last-child {
  border-bottom: none;
}

.gap-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.gap-text {
  font-weight: 500;
  color: #1E293B;
}

.gap-ask {
  margin-top: 8px;
}

.gap-hint {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #94A3B8;
}

.gap-ev {
  cursor: pointer;
  padding: 1px 8px;
  background: #F8FAFC;
  border: 1px solid #E2E8F0;
  border-radius: 10px;
  font-size: 11px;
  color: #475569;
  transition: border-color 0.15s, background 0.15s;
}

.gap-ev:hover,
.gap-ev-focus {
  border-color: #3B82F6;
  background: #EFF6FF;
  color: #2563EB;
}

.gap-time {
  font-size: 12px;
  color: #94A3B8;
}

/* 折叠面板与上一条的边框衔接：面板里的行不再画底边线 */
.gaps-collapse .gap-item {
  border-bottom: none;
  padding: 8px 0;
}

.err {
  color: #EF4444;
  margin-bottom: 12px;
}
</style>
