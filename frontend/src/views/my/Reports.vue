<template>
  <div class="reports-page">
    <n-card title="我的报告" :bordered="false">
      <template #header-extra>
        <n-button size="small" @click="router.push('/analysis')">去评分</n-button>
      </template>

      <n-spin v-if="loading" />
      <n-empty v-else-if="!items.length" description="还没有评分报告" />
      <n-list v-else hoverable>
        <n-list-item v-for="r in items" :key="r.report_id" @click="goDetail(r)">
          <n-thing>
            <template #header>
              <div class="row-head">
                <span class="row-title">{{ r.job_name || '未命名岗位' }}</span>
                <n-tag v-if="r.company_name" size="small" round>{{ r.company_name }}</n-tag>
                <n-tag v-if="r.degraded" size="small" type="warning" round>降级</n-tag>
              </div>
            </template>
            <template #description>
              <div class="row-desc">
                <span v-if="r.score !== null && r.score !== undefined" class="row-score">
                  {{ Math.round(r.score) }} 分
                </span>
                <span v-else class="row-score-none">不出分</span>
                <span v-if="r.band" class="row-band">{{ r.band }}</span>
                <span class="row-time">{{ formatDate(r.created_at) }}</span>
              </div>
            </template>
          </n-thing>
        </n-list-item>
      </n-list>
    </n-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import api from '@/api/client'
import { getReports, ReportListResponse, ReportSummaryItem } from '@/api/analysis'

const router = useRouter()
const message = useMessage()

const loading = ref(true)
const items = ref<ReportSummaryItem[]>([])

onMounted(load)

async function load() {
  loading.value = true
  try {
    const data: ReportListResponse = await getReports()
    items.value = data.items || []
  } catch (e: any) {
    message.error(e?.detail || '加载报告失败')
  } finally {
    loading.value = false
  }
}

function goDetail(r: ReportSummaryItem) {
  router.push(`/report/${r.job_id}`)
}

function formatDate(dateStr?: string | null): string {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return '-'
  return d.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit'
  })
}
</script>

<style scoped>
.reports-page {
  max-width: 900px;
  margin: 0 auto;
  width: 100%;
  min-width: 0;
}

.row-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.row-title {
  font-weight: 500;
}

.row-desc {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: #64748B;
}

.row-score {
  font-weight: 600;
  color: #1E293B;
}

.row-score-none {
  color: #94A3B8;
}

.row-band {
  color: #3B82F6;
}

.row-time {
  margin-left: auto;
}
</style>
