import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    host: '0.0.0.0',
    proxy: {
      // 本机默认 8000，CodeBanana 线上用 8004
      // 可通过 VITE_BACKEND_PORT 环境变量覆盖
      '/api': `http://localhost:${process.env.VITE_BACKEND_PORT || 8000}`,
      '/ws': {
        target: `ws://localhost:${process.env.VITE_BACKEND_PORT || 8000}`,
        ws: true,
      },
    }
  }
})
