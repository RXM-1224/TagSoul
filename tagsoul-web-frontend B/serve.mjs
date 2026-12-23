#!/usr/bin/env node
/**
 * TagSoul 前端交付包 · 零依赖静态服务器。
 *
 * 作用：
 *   - 把 dist/ 里的前端页面发到本机端口；
 *   - 把 /api 请求转给 A 的后端（默认 http://127.0.0.1:8000）；
 *   - /images 优先用包内文件，没有就转给后端；
 *   - 支持 /product/:id、/advisor 等前端路由（回退到 index.html）。
 *
 * 用法：
 *   node serve.mjs
 *   TAGSOUL_BACKEND=http://127.0.0.1:8000 PORT=4173 node serve.mjs
 *   HOST=0.0.0.0 node serve.mjs        # 手机同局域网访问
 */
import http from 'node:http'
import https from 'node:https'
import { createReadStream, existsSync, statSync } from 'node:fs'
import { extname, join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = fileURLToPath(new URL('.', import.meta.url))
const ROOT = resolve(HERE, 'dist')
const PORT = Number(process.env.PORT ?? 4173)
const HOST = process.env.HOST ?? '127.0.0.1'
const BACKEND = (process.env.TAGSOUL_BACKEND ?? 'http://127.0.0.1:8000').replace(/\/+$/, '')

let backendUrl
try {
  backendUrl = new URL(BACKEND)
} catch {
  console.error(`TAGSOUL_BACKEND 不是合法地址：${BACKEND}`)
  process.exit(1)
}

const client = backendUrl.protocol === 'https:' ? https : http

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
}

function safePath(pathname) {
  let decoded
  try {
    decoded = decodeURIComponent(pathname.split('?')[0])
  } catch {
    return null
  }
  const file = resolve(ROOT, '.' + decoded)
  if (file !== ROOT && !file.startsWith(ROOT + sep)) return null
  return file
}

function isFile(file) {
  try {
    return statSync(file).isFile()
  } catch {
    return false
  }
}

function serveStatic(req, res, pathname) {
  let file = safePath(pathname)
  if (!file) return false
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
  if (!isFile(file)) return false

  const type = MIME[extname(file).toLowerCase()] ?? 'application/octet-stream'
  res.writeHead(200, {
    'content-type': type,
    'content-length': statSync(file).size,
    'cache-control': 'no-cache',
  })
  if (req.method === 'HEAD') {
    res.end()
  } else {
    createReadStream(file).pipe(res)
  }
  return true
}

function proxy(req, res) {
  let target
  try {
    target = new URL(req.url ?? '/', BACKEND)
  } catch {
    res.writeHead(400, { 'content-type': 'text/plain; charset=utf-8' })
    res.end('请求地址不合法')
    return
  }

  const headers = { ...req.headers, host: backendUrl.host }
  const proxyReq = client.request(
    target,
    {
      method: req.method,
      headers,
      timeout: 180_000,
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode ?? 502, proxyRes.headers)
      proxyRes.pipe(res)
    },
  )

  proxyReq.on('timeout', () => proxyReq.destroy(new Error('后端响应超时')))
  proxyReq.on('error', (error) => {
    if (!res.headersSent) {
      res.writeHead(502, { 'content-type': 'application/json; charset=utf-8' })
      res.end(
        JSON.stringify({
          detail: `连不上后端 ${BACKEND}（${error.message}）。先确认 uvicorn 已在跑。`,
        }),
      )
    } else {
      res.destroy()
    }
  })
  req.on('aborted', () => proxyReq.destroy())
  req.pipe(proxyReq)
}

const server = http.createServer((req, res) => {
  const pathname = (req.url ?? '/').split('?')[0]

  if (pathname === '/api' || pathname.startsWith('/api/')) {
    proxy(req, res)
    return
  }

  // 验收信息需要 /readyz；它不在 /api 前缀下，单独转发。
  if (pathname === '/readyz' || pathname === '/healthz') {
    proxy(req, res)
    return
  }

  if (pathname.startsWith('/images/')) {
    if (serveStatic(req, res, pathname)) return
    proxy(req, res)
    return
  }

  if (serveStatic(req, res, pathname)) return

  // 前端路由（/product/xxx、/artist/xxx、/advisor…）回退到 index.html。
  if ((req.method === 'GET' || req.method === 'HEAD') && !extname(pathname)) {
    const index = join(ROOT, 'index.html')
    if (isFile(index)) {
      res.writeHead(200, { 'content-type': MIME['.html'], 'cache-control': 'no-cache' })
      if (req.method === 'HEAD') res.end()
      else createReadStream(index).pipe(res)
      return
    }
  }

  res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' })
  res.end('404')
})

server.listen(PORT, HOST, () => {
  console.log(`TagSoul 前端已启动：http://${HOST === '0.0.0.0' ? '127.0.0.1' : HOST}:${PORT}`)
  console.log(`API / 图片后端：${BACKEND}`)
  console.log('按 Ctrl+C 停止。')
})
