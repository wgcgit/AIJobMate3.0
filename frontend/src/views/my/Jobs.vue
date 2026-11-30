<template>
  <div class="jobs-page">
    <n-space justify="space-between" class="header">
      <h2>我的JD</h2>
      <n-button type="primary" @click="openModal()">新增</n-button>
    </n-space>

    <n-space vertical v-if="list.length === 0" justify="center" style="padding: 40px">
      <n-empty description="暂无数据" />
    </n-space>

    <table v-else border="1" class="jobs-table">
      <thead>
        <tr>
          <th>公司名称</th>
          <th>职位名称</th>
          <th>创建时间</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="job in list" :key="job.id">
          <td>{{ job.company_name }}</td>
          <td>{{ job.job_name }}</td>
          <td>{{ job.created_at?.slice(0, 10) }}</td>
          <td>
            <n-space>
              <n-button size="small" @click="openModal(job)">编辑</n-button>
              <n-popconfirm
                positive-text="确认"
                negative-text="取消"
                @positive-click="handleDelete(job.id)"
              >
                <template #trigger>
                  <n-button size="small" type="error">删除</n-button>
                </template>
                确认删除？关联的能力标签、匹配报告将被删除。
              </n-popconfirm>
            </n-space>
          </td>
        </tr>
      </tbody>
    </table>

    <n-modal v-model:show="showModal" preset="card" :title="editingId ? '编辑JD' : '新增JD'" style="width: 500px">
      <n-form :model="form" label-placement="top">
        <n-form-item label="公司名称">
          <n-input v-model:value="form.company_name" placeholder="请输入公司名称" />
        </n-form-item>
        <n-form-item label="职位名称">
          <n-input v-model:value="form.job_name" placeholder="请输入职位名称" />
        </n-form-item>
        <n-form-item label="JD内容">
          <n-input v-model:value="form.content" type="textarea" :rows="8" placeholder="请输入JD内容" />
        </n-form-item>
        <n-form-item label="备注">
          <n-input v-model:value="form.remark" type="textarea" placeholder="选填" />
        </n-form-item>
      </n-form>
      <template #action>
        <n-space justify="end">
          <n-button @click="showModal = false">取消</n-button>
          <n-button type="primary" @click="handleSave">保存</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import api from '@/api/client'

const message = useMessage()

const list = ref<any[]>([])
const showModal = ref(false)
const editingId = ref<number | null>(null)
const form = ref({
  company_name: '',
  job_name: '',
  content: '',
  remark: ''
})

onMounted(async () => {
  await loadData()
})

async function loadData() {
  const data = await api.get('/v1/jobs')
  list.value = data
}

function openModal(job?: any) {
  if (job) {
    editingId.value = job.id
    form.value = { ...job }
  } else {
    editingId.value = null
    form.value = { company_name: '', job_name: '', content: '', remark: '' }
  }
  showModal.value = true
}

async function handleSave() {
  try {
    if (editingId.value) {
      await api.put(`/v1/jobs/${editingId.value}`, form.value)
      message.success('更新成功')
    } else {
      await api.post('/v1/jobs', form.value)
      message.success('创建成功')
    }
    showModal.value = false
    await loadData()
  } catch (e: any) {
    message.error(e.detail || '操作失败')
  }
}

async function handleDelete(id: number) {
  try {
    await api.delete(`/v1/jobs/${id}`)
    message.success('删除成功')
    await loadData()
  } catch (e) {
    message.error('删除失败')
  }
}
</script>

<style scoped>
.header {
  margin-bottom: 16px;
}

.jobs-table {
  width: 100%;
  border-collapse: collapse;
  background: white;
}

.jobs-table th,
.jobs-table td {
  padding: 12px;
  text-align: left;
}

.jobs-table th {
  background: #f5f5f5;
}

.jobs-table tr:hover {
  background: #fafafa;
}
</style>
