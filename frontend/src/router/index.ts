import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue')
  },
  {
    path: '/',
    component: () => import('@/views/Layout.vue'),
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        redirect: '/analysis'
      },
      {
        path: '/analysis',
        name: 'Analysis',
        component: () => import('@/views/analysis/Index.vue')
      },
      {
        // 进度页：带 job_id 与 idempotent_key
        path: '/report/:id/process',
        name: 'ReportProcess',
        component: () => import('@/views/analysis/ReportProcess.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: '/report/:id',
        name: 'Report',
        component: () => import('@/views/analysis/Report.vue')
      },
      {
        path: '/my/jobs',
        name: 'MyJobs',
        component: () => import('@/views/my/Jobs.vue')
      },
      {
        path: '/my/resumes',
        name: 'MyResumes',
        component: () => import('@/views/my/Resumes.vue')
      },
      {
        path: '/my/reports',
        name: 'MyReports',
        component: () => import('@/views/my/Reports.vue')
      },
      {
        path: '/admin/tags',
        name: 'AdminTags',
        component: () => import('@/views/admin/Tags.vue'),
        meta: { requiresAdmin: true }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to, from, next) => {
  const authStore = useAuthStore()
  const token = localStorage.getItem('token')

  if (to.meta.requiresAuth && !token) {
    next('/login')
  } else if (to.meta.requiresAuth && !authStore.user && token) {
    // 有 token 但用户信息没加载 —— 从接口补回来
    await authStore.getMe()
    next()
  } else if (to.meta.requiresAdmin && authStore.user?.role !== 'admin') {
    next('/')
  } else if (to.path === '/login' && token) {
    next('/')
  } else {
    next()
  }
})

export default router
