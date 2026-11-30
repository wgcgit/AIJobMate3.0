<template>
  <div class="analysis-page">
    <n-alert type="info" :bordered="false" class="intro">
      <template #default>
        粘贴职位描述与简历，产出匹配度评分与四块报告。
        <span class="muted">同一份输入 24 小时内只计一次分，重跑直接返回既有结果。</span>
      </template>
    </n-alert>

    <div class="input-grid">
      <!-- JD录入 -->
      <n-card title="职位描述（JD）" class="input-card">
        <template #header-extra>
          <n-space>
            <n-button size="small" @click="showJobSelect = true">我的职位</n-button>
            <n-button size="small" @click="handleUpload('job')">上传</n-button>
            <n-button size="small" @click="clearJob">清空</n-button>
          </n-space>
        </template>

        <n-input
          v-model:value="jobContent"
          type="textarea"
          placeholder="请输入或粘贴职位描述..."
          :rows="12"
          :maxlength="5000"
          show-count
          @update:value="draftStore.setJobContent"
        />

        <n-alert v-if="jobContent.length > 0 && jobContent.trim().length < 100" type="warning" :bordered="false" class="mt">
          JD 少于 100 字，结构化可能不准，建议补充职责与要求段落。
        </n-alert>

        <!-- 我的JD选择弹窗 -->
        <n-modal v-model:show="showJobSelect" preset="card" title="选择职位" style="width: 600px">
          <n-list hoverable>
            <n-list-item v-for="job in jobList" :key="job.id" @click="handleSelectJob(job)">
              <n-thing :title="job.job_name || '未命名'" :description="job.company_name" />
            </n-list-item>
          </n-list>
          <template #action>
            <n-button @click="showJobSelect = false">关闭</n-button>
          </template>
        </n-modal>
      </n-card>

      <!-- 简历录入 -->
      <n-card title="个人简历" class="input-card">
        <template #header-extra>
          <n-space>
            <n-button size="small" @click="showResumeSelect = true">我的简历</n-button>
            <n-button size="small" @click="handleUpload('resume')">上传</n-button>
            <n-button size="small" @click="clearResume">清空</n-button>
          </n-space>
        </template>

        <n-input
          v-model:value="resumeContent"
          type="textarea"
          placeholder="请输入或粘贴简历内容..."
          :rows="12"
          :maxlength="20000"
          show-count
          @update:value="draftStore.setResumeContent"
        />

        <n-alert v-if="resumeContent.length > 0 && resumeContent.trim().length === 0" type="warning" :bordered="false" class="mt">
          简历内容为空。
        </n-alert>

        <!-- 我的简历选择弹窗 -->
        <n-modal v-model:show="showResumeSelect" preset="card" title="选择简历" style="width: 600px">
          <n-list hoverable>
            <n-list-item v-for="resume in resumeList" :key="resume.id" @click="handleSelectResume(resume)">
              <n-thing :title="resume.name || '未命名'" />
            </n-list-item>
          </n-list>
          <template #action>
            <n-button @click="showResumeSelect = false">关闭</n-button>
          </template>
        </n-modal>
      </n-card>
    </div>

    <div class="action-bar">
      <n-button
        type="primary"
        size="large"
        :disabled="!canAnalyze"
        :loading="submitting"
        @click="handleAnalyze"
      >
        开始评分
      </n-button>
      <span v-if="jobError || resumeError" class="validation">
        {{ jobError || resumeError }}
      </span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import { useDraftStore } from '@/stores/draft'
import api from '@/api/client'
import { createAnalysis, TaskCreatedResponse } from '@/api/analysis'

const router = useRouter()
const message = useMessage()
const draftStore = useDraftStore()

const jobContent = ref(draftStore.jobContent)
const resumeContent = ref(draftStore.resumeContent)
const showJobSelect = ref(false)
const showResumeSelect = ref(false)
const submitting = ref(false)

const jobList = ref<any[]>([])
const resumeList = ref<any[]>([])

// PRD 输入规格：JD 不少于 100 字、不超过 5000 字；简历不超过 2 万字
const jobError = computed(() => {
  const len = jobContent.value.trim().length
  if (len === 0) return ''
  if (len < 100) return 'JD 不少于 100 字'
  if (jobContent.value.length > 5000) return 'JD 不超过 5000 字'
  return ''
})

const resumeError = computed(() => {
  const len = resumeContent.value.trim().length
  if (len === 0) return ''
  if (resumeContent.value.length > 20000) return '简历不超过 20000 字'
  return ''
})

const canAnalyze = computed(() => {
  return jobContent.value.trim().length >= 100 &&
         resumeContent.value.trim().length > 0 &&
         jobContent.value.length <= 5000 &&
         resumeContent.value.length <= 20000
})

onMounted(async () => {
  try {
    jobList.value = await api.get('/v1/jobs')
    resumeList.value = await api.get('/v1/resumes')
  } catch (e) {
    console.error('加载职位/简历列表失败', e)
  }
})

function handleSelectJob(job: any) {
  jobContent.value = job.content || ''
  draftStore.setJobContent(jobContent.value)
  showJobSelect.value = false
}

function handleSelectResume(resume: any) {
  resumeContent.value = resume.content || ''
  draftStore.setResumeContent(resumeContent.value)
  showResumeSelect.value = false
}

function clearJob() {
  jobContent.value = ''
  draftStore.clearJobDraft()
}

function clearResume() {
  resumeContent.value = ''
  draftStore.clearResumeDraft()
}

function handleUpload(which: 'job' | 'resume') {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.txt,.md'
  input.onchange = async (e: any) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > 10 * 1024 * 1024) {
      message.error('文件不超过 10MB')
      return
    }
    const content = await file.text()
    if (which === 'job') {
      jobContent.value = content
      draftStore.setJobContent(content)
    } else {
      resumeContent.value = content
      draftStore.setResumeContent(content)
    }
  }
  input.click()
}

async function handleAnalyze() {
  if (!canAnalyze.value || submitting.value) return

  submitting.value = true
  try {
    const res: TaskCreatedResponse = await createAnalysis({
      jd_content: jobContent.value,
      resume_content: resumeContent.value
    })

    if (res.cached) {
      // 命中 24 小时重跑窗口 —— 直接看既有报告，不重新计费
      const remaining = res.rerun_remaining_seconds
      message.info(
        remaining
          ? `24 小时内已评过这份输入，直接展示既有结果（${formatRemaining(remaining)}后可重跑）`
          : '24 小时内已评过这份输入，直接展示既有结果'
      )
      router.push({ path: `/report/${res.job_id}` })
      return
    }

    router.push({
      path: `/report/${res.job_id}/process`,
      query: { key: res.idempotent_key }
    })
  } catch (e: any) {
    message.error(e?.detail || '提交失败，请重试')
  } finally {
    submitting.value = false
  }
}

function formatRemaining(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (h > 0) return `${h} 小时 ${m} 分`
  return `${m} 分钟`
}
</script>

<style scoped>
.analysis-page {
  max-width: 1400px;
  margin: 0 auto;
  /* 不写 width，块级元素在 flex 容器里会被压扁 */
  width: 100%;
  min-width: 0;
}

.intro {
  margin-bottom: 16px;
}

.muted {
  color: #64748B;
  margin-left: 8px;
}

.input-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

/* 窄屏：两栏并排会把输入框压得没法用 */
@media (max-width: 900px) {
  .input-grid {
    grid-template-columns: 1fr;
  }
}

.input-card {
  min-width: 0;
}

.mt {
  margin-top: 12px;
}

.action-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 20px;
}

.validation {
  color: #EF4444;
  font-size: 14px;
}

@media (max-width: 900px) {
  .input-grid {
    grid-template-columns: 1fr;
  }
}
</style>
