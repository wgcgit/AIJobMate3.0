<template>
  <n-layout has-sider class="layout">
    <!-- 左侧导航 -->
    <n-layout-sider
      bordered
      collapse-mode="width"
      :collapsed-width="64"
      :width="200"
      :collapsed="collapsed"
      :native-scrollbar="false"
      show-trigger
      @collapse="handleCollapse"
      @expand="handleExpand"
    >
      <div class="logo">{{ collapsed ? '求职' : '求职助手' }}</div>
      <n-menu
        v-model:value="activeKey"
        :collapsed="collapsed"
        :collapsed-width="64"
        :collapsed-icon-size="22"
        :options="menuOptions"
        @update:value="handleMenuSelect"
      />
    </n-layout-sider>

    <!-- 右侧内容 -->
    <n-layout>
      <!-- 顶部导航 -->
      <n-layout-header class="header">
        <div class="header-left">
          <span class="page-title">{{ pageTitle }}</span>
        </div>
        <div class="header-right">
          <n-dropdown :options="userOptions" @select="handleUserCommand">
            <n-button text>
              <n-icon><PersonOutline /></n-icon>
              {{ authStore.user?.username }}
            </n-button>
          </n-dropdown>
        </div>
      </n-layout-header>

      <!-- 内容区 -->
      <n-layout-content class="content">
        <router-view />
      </n-layout-content>
    </n-layout>
  </n-layout>
</template>

<script setup lang="ts">
import { ref, computed, h, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { NIcon } from 'naive-ui'
import { PersonOutline } from '@vicons/ionicons5'
import { useAuthStore } from '@/stores/auth'

function renderIcon(icon: any) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

// 窄屏自动收起侧边栏。
//
// 不收的话，手机上 200px 的侧栏会把内容区压到 150px 上下 ——
// 卡片标题被挤成 0 宽，一个字一行，整页没法看。
// 用户在窄屏上主动展开侧栏是允许的，所以这里只在视口变宽时自动展开，
// 不在视口变窄时强行盖住用户的选择。
const NARROW = 900
const userToggled = ref(false)
const autoCollapsed = ref(false)

const collapsed = computed(() => (autoCollapsed.value ? true : userToggled.value))

function syncViewport() {
  autoCollapsed.value = window.innerWidth < NARROW
}

onMounted(() => {
  syncViewport()
  window.addEventListener('resize', syncViewport)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncViewport)
})

function handleCollapse() {
  userToggled.value = true
}

function handleExpand() {
  userToggled.value = false
}

const activeKey = ref(route.name as string)

const pageTitle = computed(() => {
  const map: Record<string, string> = {
    'Analysis': '职位匹配分析',
    'Report': '匹配度报告',
    'ReportProcess': '评分进度',
    'MyJobs': '我的JD',
    'MyResumes': '我的简历',
    'MyReports': '我的报告',
    'AdminTags': '词表治理'
  }
  return map[route.name as string] || ''
})

const menuOptions = computed(() => {
  const isAdmin = authStore.user?.role === 'admin'

  return [
    {
      label: '面试修罗场',
      key: 'interview',
      type: 'group',
      children: [
        { label: '职位匹配分析', key: 'Analysis', icon: renderIcon('📊') }
      ]
    },
    {
      label: '我的',
      key: 'my',
      type: 'group',
      children: [
        { label: '我的JD', key: 'MyJobs' },
        { label: '我的简历', key: 'MyResumes' },
        { label: '我的报告', key: 'MyReports' }
      ]
    },
    ...(isAdmin ? [{
      label: '管理',
      key: 'admin',
      type: 'group' as const,
      children: [
        { label: '词表治理', key: 'AdminTags' }
      ]
    }] : [])
  ]
})

const userOptions = [
  { label: '退出登录', key: 'logout' }
]

function handleMenuSelect(key: string) {
  router.push({ name: key })
}

function handleUserCommand(key: string) {
  if (key === 'logout') {
    authStore.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
.layout {
  min-height: 100vh;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 600;
  color: #fff;
  background: #0F172A;
}

.header {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  background: #fff;
  border-bottom: 1px solid #E2E8F0;
}

.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #1E293B;
}

.content {
  padding: 24px;
  background: #F8FAFC;
  min-height: calc(100vh - 60px);
  /* 内容区必须能撑满 —— 不写这一条，
     窄屏上内容会被挤成 140px 宽，卡片标题一字一行 */
  min-width: 0;
}

/* 窄屏：侧栏已经收成图标条，内容区还要再让一点 */
@media (max-width: 900px) {
  .content {
    padding: 12px;
  }
  .header {
    padding: 0 12px;
  }
}
</style>
