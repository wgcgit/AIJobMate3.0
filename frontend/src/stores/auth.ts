import { defineStore } from 'pinia'
import api from '@/api/client'
import { LoginResponse, User } from '@/api/auth'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as User | null,
    token: localStorage.getItem('token') || ''
  }),

  actions: {
    async login(username: string, password: string) {
      const data: LoginResponse = await api.post('/v1/auth/login/json', { username, password })
      this.token = data.access_token
      this.user = { id: data.user_id, username: data.username, role: data.role }
      localStorage.setItem('token', this.token)
      return data
    },

    async getMe() {
      if (!this.token) return null
      try {
        const data: User = await api.get('/v1/auth/me')
        this.user = data
        return data
      } catch {
        this.logout()
        return null
      }
    },

    logout() {
      this.user = null
      this.token = ''
      localStorage.removeItem('token')
    }
  }
})
