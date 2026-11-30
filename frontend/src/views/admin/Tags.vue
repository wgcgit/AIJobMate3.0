<template>
  <div class="vocab-page">
    <n-tabs v-model:value="tab" type="line">
      <!-- 标准标签浏览 -->
      <n-tab-pane name="tags" tab="标准标签">
        <n-card :bordered="false">
          <!--
            ⚠️ **`#header` 必须有** ✓ ✓ —— naive-ui 的 `header-extra` **只**在
            「卡片有 header」的时候才渲染 ✓ ✓
            → 只写 `#header-extra` **不写** `#header` ✓ ✗
            → 下面这个筛选条**从来没出现过** ✓ ✗（从上线起就是这样 ✓ ✗）
            → **搜索框、岗位族筛选、查询按钮全是死的** ✓ ✗
            → e2e 跑词表治理的写操作时**撞见的** ✓ ✓
          -->
          <template #header>
            <span>标准标签</span>
          </template>
          <template #header-extra>
            <n-space size="small" align="center">
              <n-select
                v-model:value="family"
                size="small"
                clearable
                placeholder="全部岗位族"
                :options="familyOptions"
                style="width: 160px"
                @update:value="loadTags"
              />
              <n-input
                v-model:value="keyword"
                size="small"
                placeholder="搜索标签名"
                clearable
                style="width: 180px"
                @keyup.enter="loadTags"
              />
              <n-button size="small" @click="loadTags">查询</n-button>
            </n-space>
          </template>

          <n-spin v-if="loading" />
          <n-empty v-else-if="!tags.length" description="没有匹配的标签" />
          <n-list v-else hoverable>
            <n-list-item v-for="t in tags" :key="t.id">
              <n-thing>
                <template #header>
                  <div class="tag-head">
                    <span class="tag-name">{{ t.standard_name }}</span>
                    <n-tag size="tiny" round>{{ t.family_id }}</n-tag>
                    <n-tag v-if="!t.enable" size="tiny" type="warning" round>已停用</n-tag>
                  </div>
                </template>
                <template #description>
                  <div v-if="t.tag_desc" class="tag-desc">{{ t.tag_desc }}</div>
                  <div v-if="t.required_signals.length" class="signals">
                    <span class="signal-label">证据信号</span>
                    <n-tag v-for="s in t.required_signals" :key="s" size="tiny" round>{{ s }}</n-tag>
                  </div>
                  <div v-if="t.negative_signals.length" class="signals">
                    <span class="signal-label negative">否定信号</span>
                    <n-tag v-for="s in t.negative_signals" :key="s" size="tiny" type="error" round>{{ s }}</n-tag>
                  </div>
                  <div v-if="t.synonyms.length" class="signals">
                    <span class="signal-label">同义词</span>
                    <span class="syn-list">{{ t.synonyms.join('、') }}</span>
                  </div>
                </template>
              </n-thing>
            </n-list-item>
          </n-list>

          <n-pagination
            v-if="total > pageSize"
            v-model:page="page"
            :page-size="pageSize"
            :item-count="total"
            @update:page="loadTags"
            style="margin-top: 16px; justify-content: flex-end"
          />
        </n-card>
      </n-tab-pane>

      <!-- 候选池审核 -->
      <n-tab-pane name="candidates" tab="候选池">
        <n-card :bordered="false">
          <n-alert type="info" :bordered="false" class="mb">
            抽取阶段挂不上标准标签的能力词会进这里。通过 = 合并成某个标准标签的同义词；
            驳回 = 标记为不使用（不删除，保留可追溯性）。
          </n-alert>

          <n-spin v-if="loadingCandidates" />
          <n-empty v-else-if="!candidates.length" description="候选池是空的" />
          <n-table v-else :data="candidates" :bordered="false" striped>
            <thead>
              <tr>
                <th>候选词</th>
                <th>来源</th>
                <th>时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in candidates" :key="c.id">
                <td>
                  <div class="cand-name">{{ c.tag_name }}</div>
                  <div v-if="c.tag_desc" class="tag-desc">{{ c.tag_desc }}</div>
                </td>
                <td>{{ c.source_type }}</td>
                <td>{{ c.created_at?.slice(0, 10) }}</td>
                <td>
                  <n-space size="small">
                    <n-button size="tiny" type="primary" @click="openApprove(c)">通过</n-button>
                    <n-button size="tiny" type="error" @click="reject(c)">驳回</n-button>
                  </n-space>
                </td>
              </tr>
            </tbody>
          </n-table>
        </n-card>
      </n-tab-pane>
    </n-tabs>

    <!-- 合并到标准标签 -->
    <n-modal v-model:show="showApprove" preset="card" title="合并到标准标签" style="width: 520px">
      <p class="modal-hint">
        把「{{ approveTarget?.tag_name }}」作为同义词并入所选标准标签。
        标签名本身不改 —— 改了历史快照就对不上了。
      </p>
      <n-select
        v-model:value="approveTagId"
        :options="tagOptions"
        filterable
        placeholder="选择标准标签"
      />
      <template #action>
        <n-space justify="end">
          <n-button @click="showApprove = false">取消</n-button>
          <n-button type="primary" :disabled="!approveTagId" @click="approve">确认合并</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import api from '@/api/client'

interface TagItem {
  id: number
  standard_name: string
  family_id: string
  level1_category?: string | null
  level2_domain?: string | null
  tag_desc?: string | null
  required_signals: string[]
  negative_signals: string[]
  synonyms: string[]
  enable: boolean
}

interface TagListResponse {
  items: TagItem[]
  total: number
  families: string[]
}

interface CandidateItem {
  id: number
  tag_name: string
  tag_desc?: string | null
  category?: string | null
  source_type?: string | null
  status?: string | null
  created_at?: string | null
}

interface CandidateListResponse {
  items: CandidateItem[]
}

const message = useMessage()

const tab = ref('tags')

const tags = ref<TagItem[]>([])
const families = ref<string[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 50
const family = ref<string | null>(null)
const keyword = ref('')
const loading = ref(false)

const candidates = ref<CandidateItem[]>([])
const loadingCandidates = ref(false)

const showApprove = ref(false)
const approveTarget = ref<CandidateItem | null>(null)
const approveTagId = ref<number | null>(null)

const familyOptions = computed(() =>
  families.value.map(f => ({ label: f, value: f }))
)

const tagOptions = computed(() =>
  tags.value.map(t => ({ label: `${t.standard_name}（${t.family_id}）`, value: t.id }))
)

onMounted(async () => {
  await loadTags()
  await loadCandidates()
})

async function loadTags() {
  loading.value = true
  try {
    const data: TagListResponse = await api.get('/v1/vocabulary/tags', {
      params: {
        family_id: family.value || undefined,
        keyword: keyword.value || undefined,
        limit: pageSize,
        offset: (page.value - 1) * pageSize
      }
    })
    tags.value = data.items || []
    total.value = data.total || 0
    if (!families.value.length) families.value = data.families || []
  } catch (e: any) {
    message.error(e?.detail || '加载标签失败')
  } finally {
    loading.value = false
  }
}

async function loadCandidates() {
  loadingCandidates.value = true
  try {
    const data: CandidateListResponse = await api.get('/v1/vocabulary/candidates', {
      params: { status: 'pending' }
    })
    candidates.value = data.items || []
  } catch (e: any) {
    message.error(e?.detail || '加载候选池失败')
  } finally {
    loadingCandidates.value = false
  }
}

function openApprove(c: CandidateItem) {
  approveTarget.value = c
  approveTagId.value = null
  showApprove.value = true
}

async function approve() {
  if (!approveTarget.value || !approveTagId.value) return
  try {
    await api.post(`/v1/vocabulary/candidates/${approveTarget.value.id}/approve`, null, {
      params: { target_tag_id: approveTagId.value }
    })
    message.success('已合并')
    showApprove.value = false
    await loadCandidates()
    await loadTags()
  } catch (e: any) {
    message.error(e?.detail || '合并失败')
  }
}

async function reject(c: CandidateItem) {
  try {
    await api.post(`/v1/vocabulary/candidates/${c.id}/reject`)
    message.success('已驳回')
    await loadCandidates()
  } catch (e: any) {
    message.error(e?.detail || '驳回失败')
  }
}
</script>

<style scoped>
.vocab-page {
  max-width: 1000px;
  margin: 0 auto;
  width: 100%;
  min-width: 0;
}

.mb {
  margin-bottom: 16px;
}

.tag-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tag-name {
  font-weight: 500;
}

.tag-desc {
  font-size: 13px;
  color: #64748B;
  margin: 4px 0;
}

.signals {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 6px;
}

.signal-label {
  font-size: 11px;
  color: #94A3B8;
}

.signal-label.negative {
  color: #F87171;
}

.syn-list {
  font-size: 12px;
  color: #64748B;
}

.cand-name {
  font-weight: 500;
}

.modal-hint {
  font-size: 13px;
  color: #64748B;
  margin-bottom: 12px;
}
</style>
