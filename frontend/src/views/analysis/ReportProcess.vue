<template>
  <div class="process-page">
    <n-card :bordered="false" class="process-card">
      <template #header>
        <div class="card-header">
          <span>正在评分</span>
          <n-tag v-if="status" size="small" :type="statusType" round>{{ status }}</n-tag>
        </div>
      </template>

      <!-- 结论条：成功 -->
      <div v-if="state === 'done'" class="state-done">
        <n-result status="success" title="评分完成">
          <template #footer>
            <n-button type="primary" @click="goReport">查看报告</n-button>
          </template>
        </n-result>
      </div>

      <!-- 结论条：失败 -->
      <div v-else-if="state === 'error'" class="state-error">
        <n-result status="error" title="评分失败">
          <template #footer>
            <p class="error-detail">{{ errorMessage }}</p>
            <p v-if="errorCode" class="error-code">错误码：{{ errorCode }}</p>
            <n-space justify="center">
              <n-button @click="router.back()">返回</n-button>
              <n-button type="primary" :loading="retrying" @click="retry">重试</n-button>
            </n-space>
          </template>
        </n-result>
      </div>

      <!-- 进度中 -->
      <div v-else class="state-running">
        <n-progress type="line" :percentage="percent" :indicator-text="percentText" />
        <p class="stage-text">{{ stageText }}</p>

        <!-- 阶段时间线 -->
        <n-steps :current="currentStep" size="small" class="steps">
          <n-step title="解析" description="读取输入" />
          <n-step title="结构化" description="拆解 JD 要求" />
          <n-step title="对齐" description="挂靠标准标签" />
          <n-step title="抽取" description="提取简历证据" />
          <n-step title="判定" description="逐项核对" />
          <n-step title="采样" description="稳定性验证" />
          <n-step title="汇总" description="生成结论" />
        </n-steps>

        <!-- 逐条日志 -->
        <div v-if="logs.length" class="log-panel">
          <div class="log-title">处理日志</div>
          <div v-for="(log, i) in logs" :key="i" class="log-entry">{{ log }}</div>
        </div>

        <n-alert v-if="fellBack" type="warning" :bordered="false" class="mt">
          SSE 连接不可用，已改用轮询，进度可能不是实时的。
        </n-alert>
      </div>
    </n-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getProgress, retryAnalysis, ProgressResponse } from '@/api/analysis'

const route = useRoute()
const router = useRouter()

const jobId = computed(() => Number(route.params.id))
const idempotentKey = computed(() => String(route.query.key || ''))

const state = ref<'running' | 'done' | 'error'>('running')
const status = ref('')
const stage = ref('')
const message = ref('')
const completed = ref(0)
const total = ref(0)
const errorMessage = ref('')
const errorCode = ref('')
const retrying = ref(false)
const fellBack = ref(false)
const logs = ref<string[]>([])

let es: EventSource | null = null
let pollTimer: number | null = null
let lastLog = ''

// 阶段顺序，与后端上报的 stage 对应
const STAGE_ORDER = ['parsing', 'structuring', 'judging', 'evidence', 'stability', 'aggregating']

const stageText = computed(() => message.value || stage.value || '准备中...')

const percent = computed(() => {
  if (total.value > 0) {
    return Math.min(100, Math.round((completed.value / total.value) * 100))
  }
  // 没有总量时按阶段给个粗略进度 —— 只是让用户看到有在动
  const idx = STAGE_ORDER.indexOf(stage.value)
  if (idx < 0) return 5
  return Math.min(95, Math.round(((idx + 1) / STAGE_ORDER.length) * 100))
})

const percentText = computed(() => {
  if (total.value > 0) return `${completed.value}/${total.value}`
  return ''
})

const currentStep = computed(() => {
  const idx = STAGE_ORDER.indexOf(stage.value)
  return idx < 0 ? 0 : idx
})

const statusType = computed(() => {
  if (state.value === 'done') return 'success'
  if (state.value === 'error') return 'error'
  return 'info'
})

onMounted(() => {
  if (!idempotentKey.value) {
    errorMessage.value = '缺少任务标识，无法跟踪进度'
    state.value = 'error'
    return
  }
  startStream()
})

onUnmounted(() => {
  teardown()
})

function teardown() {
  if (es) {
    es.close()
    es = null
  }
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function pushLog(text: string) {
  if (!text || text === lastLog) return
  lastLog = text
  logs.value.push(text)
}

function applyProgress(payload: any) {
  if (payload.stage) stage.value = payload.stage
  if (payload.message) {
    message.value = payload.message
    pushLog(payload.message)
  }
  if (typeof payload.completed === 'number') completed.value = payload.completed
  if (typeof payload.total === 'number') total.value = payload.total
  if (payload.status) status.value = payload.status
}

function startStream() {
  const token = localStorage.getItem('token') || ''
  // SSE 走 query 传 token —— EventSource 不能自定义请求头
  const url = `/api/v1/analysis/stream?idempotent_key=${encodeURIComponent(idempotentKey.value)}&token=${encodeURIComponent(token)}`

  try {
    es = new EventSource(url)
  } catch (e) {
    startPolling()
    return
  }

  es.onmessage = (ev) => {
    let payload: any
    try {
      payload = JSON.parse(ev.data)
    } catch {
      return
    }
    handleEvent(payload)
  }

  es.onerror = () => {
    // EventSource 出错时会自动重连，但任务可能已经结束。
    // 这里主动收尾并切轮询兜底。
    teardown()
    startPolling()
  }
}

function handleEvent(payload: any) {
  const type = payload?.type
  if (type === 'progress') {
    applyProgress(payload)
  } else if (type === 'done') {
    status.value = payload.status || '完成'
    state.value = 'done'
    teardown()
  } else if (type === 'error') {
    errorMessage.value = payload.message || '评分失败'
    errorCode.value = payload.code || ''
    status.value = '失败'
    state.value = 'error'
    teardown()
  }
}

function startPolling() {
  if (pollTimer !== null) return
  fellBack.value = true
  pollTimer = window.setInterval(async () => {
    try {
      const p: ProgressResponse = await getProgress(idempotentKey.value)
      applyProgress(p)
      if (p.status === '完成' || p.status === '降级完成') {
        state.value = 'done'
        teardown()
      } else if (p.status === '失败') {
        errorMessage.value = p.error || '评分失败'
        errorCode.value = p.error_code || ''
        state.value = 'error'
        teardown()
      }
    } catch (e) {
      // 轮询失败也可能是任务已结束 —— 再试一次，不行就报错
      errorMessage.value = '无法获取进度'
      state.value = 'error'
      teardown()
    }
  }, 2000)
}

function goReport() {
  router.push(`/report/${jobId.value}`)
}

/**
 * 重试 ✓ ✓
 *
 * PRD §性能：「超时按失败处理并**允许重试**」✓ ✓
 * ⇒ 重试**不需要重新发一遍 JD 与简历** ✓ ✓ —— 服务端从任务上下文里取原文重跑 ✓ ✓。
 *
 * ⚠️ **服务端重启过就重试不了** ✓ ✗（任务在内存里 ✓ ✗）
 * ⇒ 那时后端回 404 ⇒ 这里如实告诉用户「返回重新提交」✓ ✓，
 * 不假装重试成功 ✓ ✓。
 */
async function retry() {
  if (retrying.value) return
  retrying.value = true
  try {
    await retryAnalysis(idempotentKey.value)
    // 重置成「在跑」—— 服务端已经把任务重置并重新起跑 ✓ ✓
    state.value = 'running'
    status.value = '排队中'
    errorMessage.value = ''
    errorCode.value = ''
    completed.value = 0
    total.value = 0
    stage.value = ''
    message.value = ''
    logs.value = []
    retrying.value = false
    teardown()
    startStream()
  } catch (e: any) {
    errorMessage.value = e?.detail || '重试失败，请返回重新提交'
    retrying.value = false
  }
}
</script>

<style scoped>
.process-page {
  max-width: 760px;
  margin: 40px auto;
}

.process-card {
  border-radius: 12px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.stage-text {
  margin-top: 12px;
  color: #64748B;
  font-size: 14px;
  text-align: center;
}

.steps {
  margin-top: 32px;
}

.log-panel {
  margin-top: 24px;
  padding: 12px 16px;
  background: #F8FAFC;
  border: 1px solid #E2E8F0;
  border-radius: 8px;
  max-height: 220px;
  overflow-y: auto;
}

.log-title {
  font-size: 12px;
  color: #64748B;
  margin-bottom: 8px;
}

.log-entry {
  font-size: 13px;
  color: #475569;
  padding: 2px 0;
}

.error-detail {
  color: #EF4444;
  margin-bottom: 16px;
}

.error-code {
  color: #94A3B8;
  font-size: 12px;
  margin-bottom: 16px;
}

.mt {
  margin-top: 16px;
}
</style>
