<template>
  <div class="login-page">
    <div class="login-card">
      <h1 class="title">求职助手</h1>
      <p class="subtitle">Job Assistant V3.1</p>

      <n-form ref="formRef" :model="form" :rules="rules">
        <n-form-item path="username" label="用户名">
          <n-input v-model:value="form.username" placeholder="请输入用户名" @keydown.enter="handleLogin" />
        </n-form-item>
        <n-form-item path="password" label="密码">
          <n-input v-model:value="form.password" type="password" placeholder="请输入密码" @keydown.enter="handleLogin" />
        </n-form-item>
      </n-form>

      <n-button type="primary" block :loading="loading" @click="handleLogin">
        登录
      </n-button>

      <p v-if="errorMsg" class="error">{{ errorMsg }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const message = useMessage()
const authStore = useAuthStore()

const form = ref({
  username: '',
  password: ''
})

const rules = {
  username: { required: true, message: '请输入用户名', trigger: 'blur' },
  password: { required: true, message: '请输入密码', trigger: 'blur' }
}

const loading = ref(false)
const errorMsg = ref('')

async function handleLogin() {
  if (!form.value.username || !form.value.password) return

  loading.value = true
  errorMsg.value = ''

  try {
    await authStore.login(form.value.username, form.value.password)
    message.success('登录成功')
    router.push('/')
  } catch (e: any) {
    errorMsg.value = e.detail || '登录失败'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #F8FAFC 0%, #E2E8F0 100%);
}

.login-card {
  width: 360px;
  padding: 40px;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 4px 24px rgba(0,0,0,0.08);
}

.title {
  font-size: 24px;
  font-weight: 600;
  text-align: center;
  color: #1E293B;
  margin-bottom: 4px;
}

.subtitle {
  font-size: 14px;
  color: #64748B;
  text-align: center;
  margin-bottom: 32px;
}

.error {
  color: #EF4444;
  font-size: 14px;
  text-align: center;
  margin-top: 16px;
}
</style>
