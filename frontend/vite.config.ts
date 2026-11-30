import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src')
    }
  },
  server: {
    port: Number(process.env.VITE_DEV_PORT || 3000),
    proxy: {
      '/api': {
        // 目标地址走环境变量，不写死 localhost。
        // 写死的话，换台机器、换个端口就静默连不上 ——
        // 跟 V2.0 偏差 #4（SSE 端点写死 localhost）同一类毛病，这次不重犯。
        target: process.env.VITE_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})
