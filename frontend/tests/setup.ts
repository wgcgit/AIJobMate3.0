import { config } from '@vue/test-utils'
import { vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

// 创建并设置 pinia
const pinia = createPinia()
setActivePinia(pinia)

// 全局mock
global.fetch = vi.fn()

// Vue Test Utils 配置
config.global.config.warnHandler = () => {}

// Mock localStorage
const localStorageMock = {
  getItem: vi.fn((key: string) => {
    if (key === 'token') return 'fake-token'
    return null
  }),
  setItem: vi.fn(),
  removeItem: vi.fn(),
  clear: vi.fn()
}
Object.defineProperty(global, 'localStorage', { value: localStorageMock })

// Mock window.location
Object.defineProperty(window, 'location', {
  value: {
    href: '',
    pathname: '/',
    search: '',
    hash: '',
    hostname: 'localhost',
    port: '5173'
  },
  writable: true
})

// 导出 pinia 供测试使用
export { pinia }
