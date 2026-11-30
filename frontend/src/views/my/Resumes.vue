<template>
  <div class="resumes-page">
    <n-space justify="space-between" class="header">
      <h2>我的简历</h2>
      <n-button type="primary" @click="openModal()">新增</n-button>
    </n-space>

    <n-space vertical v-if="list.length === 0" justify="center" style="padding: 40px">
      <n-empty description="暂无数据" />
    </n-space>

    <table v-else border="1" class="resumes-table">
      <thead>
        <tr>
          <th>简历名称</th>
          <th>创建时间</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="resume in list" :key="resume.id">
          <td>{{ resume.name }}</td>
          <td>{{ resume.created_at?.slice(0, 10) }}</td>
          <td>
            <n-space>
              <n-button size="small" @click="openModal(resume)">编辑</n-button>
              <n-popconfirm
                positive-text="确认"
                negative-text="取消"
                @positive-click="handleDelete(resume.id)"
              >
                <template #trigger>
                  <n-button size="small" type="error">删除</n-button>
                </template>
                确认删除？
              </n-popconfirm>
            </n-space>
          </td>
        </tr>
      </tbody>
    </table>

    <n-modal v-model:show="showModal" preset="card" :title="editingId ? '编辑简历' : '新增简历'" style="width: 500px">
      <n-form :model="form" label-placement="top">
        <n-form-item label="简历名称">
          <n-input v-model:value="form.name" placeholder="请输入简历名称" />
        </n-form-item>
        <n-form-item label="简历内容">
          <n-input v-model:value="form.content" type="textarea" :rows="10" placeholder="请输入简历内容" />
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
  name: '',
  content: '',
  remark: ''
})

onMounted(async () => {
  await loadData()
})

async function loadData() {
  const data = await api.get('/v1/resumes')
  list.value = data
}

function openModal(resume?: any) {
  if (resume) {
    editingId.value = resume.id
    form.value = { ...resume }
  } else {
    editingId.value = null
    form.value = { name: '', content: '', remark: '' }
  }
  showModal.value = true
}

async function handleSave() {
  try {
    if (editingId.value) {
      await api.put(`/v1/resumes/${editingId.value}`, form.value)
      message.success('保存成功')
    } else {
      await api.post('/v1/resumes', form.value)
      message.success('保存成功')
    }
    showModal.value = false
    await loadData()
  } catch (e: any) {
    message.error(e.detail || '保存失败')
  }
}

async function handleDelete(id: number) {
  try {
    await api.delete(`/v1/resumes/${id}`)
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

.resumes-table {
  width: 100%;
  border-collapse: collapse;
  background: white;
}

.resumes-table th,
.resumes-table td {
  padding: 12px;
  text-align: left;
}

.resumes-table th {
  background: #f5f5f5;
}

.resumes-table tr:hover {
  background: #fafafa;
}
</style>
