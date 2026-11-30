import axios, { AxiosInstance, AxiosRequestConfig } from 'axios'

/**
 * 全局 axios 实例。
 *
 * 拦截器把响应拆包成 `response.data` —— 这样调用方拿到的就是后端的响应体，
 * 不用每次都写 `(await api.get(...)).data`。
 *
 * **类型上要跟上**：拦截器改了返回值的形状，但 TypeScript 不知道，
 * `api.get()` 的静态类型还是 `AxiosResponse`。所以这里显式声明 `ApiClient`，
 * 让 `get<T>()` 直接返回 `Promise<T>`（T 由调用方指定或推断）。
 * 不声明的话，调用处会拿到 `AxiosResponse`，
 * 于是 `data.items` 报「不存在」，而运行时其实是对的 —— 这种错最难查。
 */
const instance: AxiosInstance = axios.create({
  baseURL: '/api',
  timeout: 30000
})

instance.interceptors.request.use(config => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

instance.interceptors.response.use(
  response => response.data,
  error => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      window.location.href = '/login'
    }
    return Promise.reject(error.response?.data || error)
  }
)

export interface ApiClient {
  get<T = any>(url: string, config?: AxiosRequestConfig): Promise<T>
  post<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<T>
  put<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<T>
  delete<T = any>(url: string, config?: AxiosRequestConfig): Promise<T>
}

const api = instance as unknown as ApiClient

export default api
