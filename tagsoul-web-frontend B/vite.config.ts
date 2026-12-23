import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// 前后端融合：/api 与 /images 全部转给 A 的后端（默认本机 8000）。
// 换机器时设置环境变量 TAGSOUL_BACKEND，例如 http://10.22.114.9:8000。
const backend = process.env.TAGSOUL_BACKEND ?? 'http://127.0.0.1:8000'

const proxy = {
  '/api': backend,
  '/images': backend,
  '/readyz': backend,
  '/healthz': backend,
}

// 允许通过隧道域名访问（Cloudflare 临时隧道是随机子域，用后缀匹配）
const allowedHosts = ['.trycloudflare.com', '.ngrok-free.app', '.loca.lt', '.pinggy.link']

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    allowedHosts,
    proxy,
  },
  preview: {
    host: true,
    allowedHosts,
    proxy,
  },
})
