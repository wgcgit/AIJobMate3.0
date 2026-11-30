import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/client', () => ({
  default: {
    post: vi.fn(),
    get: vi.fn()
  }
}))

describe('useAuthStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  describe('login', () => {
    it('应该正确登录并保存token', async () => {
      const authStore = useAuthStore()
      const mockResponse = {
        access_token: 'fake-jwt-token',
        user_id: 1,
        username: 'testuser',
        role: 'user'
      }

      const api = await import('@/api/client')
      ;(api.default.post as ReturnType<typeof vi.fn>).mockResolvedValue(mockResponse)

      const result = await authStore.login('testuser', 'password123')

      expect(result).toEqual(mockResponse)
      expect(authStore.token).toBe('fake-jwt-token')
      expect(authStore.user).toEqual({
        id: 1,
        username: 'testuser',
        role: 'user'
      })
      expect(localStorage.setItem).toHaveBeenCalledWith('token', 'fake-jwt-token')
    })

    it('登录失败应该抛出错误', async () => {
      const authStore = useAuthStore()
      const api = await import('@/api/client')
      ;(api.default.post as ReturnType<typeof vi.fn>).mockRejectedValue({
        status: 401,
        detail: '用户名或密码错误'
      })

      await expect(authStore.login('wrong', 'wrong')).rejects.toThrow()
    })
  })

  describe('getMe', () => {
    it('应该获取用户信息', async () => {
      const authStore = useAuthStore()
      authStore.token = 'valid-token'

      const mockUser = { id: 1, username: 'test', role: 'user' }
      const api = await import('@/api/client')
      ;(api.default.get as ReturnType<typeof vi.fn>).mockResolvedValue(mockUser)

      const result = await authStore.getMe()

      expect(result).toEqual(mockUser)
      expect(authStore.user).toEqual(mockUser)
    })

    it('没有token时应该返回null', async () => {
      const authStore = useAuthStore()
      authStore.token = ''

      const result = await authStore.getMe()

      expect(result).toBeNull()
    })
  })

  describe('logout', () => {
    it('应该清除用户状态和token', () => {
      const authStore = useAuthStore()
      authStore.token = 'some-token'
      authStore.user = { id: 1, username: 'test', role: 'user' }

      authStore.logout()

      expect(authStore.token).toBe('')
      expect(authStore.user).toBeNull()
      expect(localStorage.removeItem).toHaveBeenCalledWith('token')
    })
  })
})
