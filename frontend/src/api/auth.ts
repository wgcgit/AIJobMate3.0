import api from './client'

export interface User {
  id: number
  username: string
  role: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user_id: number
  username: string
  role: string
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  return api.post('/v1/auth/login/json', { username, password })
}

export async function getMe(): Promise<User> {
  return api.get('/v1/auth/me')
}
