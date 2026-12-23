#!/usr/bin/env node
/**
 * TagSoul 联调预检：在打开网页前，先确认 A 的 0.5.4 后端真的是真模型。
 *
 * 用法：
 *   node check-backend.mjs
 *   node check-backend.mjs http://127.0.0.1:8000
 *
 * 会检查：版本 / 目录 / /readyz / 商品数 / 一轮顾问回复 / 首张作品图。
 * 全部通过才返回 0；任何一项 FAIL 返回 1。结果同时写入 handoff-check.json。
 */
import { writeFileSync } from 'node:fs'

const base = (process.argv[2] ?? process.env.TAGSOUL_BACKEND ?? 'http://127.0.0.1:8000').replace(/\/+$/, '')
const expectedVersion = process.env.EXPECTED_APP_VERSION ?? '0.5.4'
const TIMEOUT = 25_000
const results = []
const log = (line) => console.log(line)

function record(ok, name, detail = '') {
  results.push({ ok, name, detail })
  log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  ${detail}` : ''}`)
}

function pass(name, detail = '') {
  record(true, name, detail)
}

function fail(name, detail = '') {
  record(false, name, detail)
}

async function fetchJson(path, init = {}) {
  const response = await fetch(`${base}${path}`, {
    ...init,
    signal: AbortSignal.timeout(TIMEOUT),
  })
  const text = await response.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  return { response, data }
}

function isTemplateReply(reply) {
  return typeof reply === 'string' && /《[^》]+》符合你确认的/.test(reply)
}

async function main() {
  log(`TagSoul 联调预检：${base}`)
  log('')

  let caps = null
  let ready = null
  let readyStatus = null
  let products = null
  let turn = null

  try {
    const capabilities = await fetchJson('/api/advisor/capabilities')
    caps = capabilities.data
    if (!capabilities.response.ok) {
      fail('能力接口', `HTTP ${capabilities.response.status}`)
    } else {
      log(
        `      app=${caps?.app_version ?? '?'}  catalog=${caps?.catalog_version ?? '?'}  ` +
          `model=${caps?.model ?? '?'}  ranker=${caps?.ranker ?? '?'}`,
      )
      const capabilitiesType = capabilities.response.headers.get('content-type') ?? ''
      if (capabilitiesType.includes('application/json')) pass('能力接口返回 JSON')
      else fail('能力接口返回 JSON', capabilitiesType || '缺少 Content-Type')

      if (caps?.app_version === expectedVersion) pass(`应用版本 ${expectedVersion}`)
      else fail(
        '应用版本',
        `是 ${caps?.app_version ?? '未知'}，需要 ${expectedVersion}；不要接旧版本入口`,
      )

      if (caps?.catalog_version === 'tagsoul-handoff-60-v5') pass('目录版本 tagsoul-handoff-60-v5')
      else fail('目录版本', `是 ${caps?.catalog_version ?? '未知'}，需要 tagsoul-handoff-60-v5`)
    }
  } catch (error) {
    fail('能力接口', `连不上 ${base}：${error.message}`)
  }

  try {
    const readiness = await fetchJson('/readyz')
    ready = readiness.data
    readyStatus = readiness.response.status
    const readyType = readiness.response.headers.get('content-type') ?? ''
    const ollama = ready?.checks?.ollama_model === true
    const readyState = ready?.status === 'ready'
    if (readiness.response.ok && readyType.includes('application/json') && ollama && readyState) {
      pass('模型就绪', '/readyz 200 JSON，status=ready，ollama_model=true')
    } else {
      fail(
        '模型就绪',
        `/readyz ${readyStatus}，content-type=${readyType || '?'}，status=${ready?.status ?? '?'}，ollama_model=${ready?.checks?.ollama_model ?? '?'}；现在打开网页会是规则文案`,
      )
    }
  } catch (error) {
    fail('模型就绪', `/readyz 请求失败：${error.message}`)
  }

  try {
    const list = await fetchJson('/api/products')
    products = list.data
    if (Array.isArray(products) && products.length === 60) pass('目录商品数 60')
    else fail('目录商品数', `是 ${Array.isArray(products) ? products.length : '非数组'}，需要 60`)
  } catch (error) {
    fail('目录商品数', `请求失败：${error.message}`)
  }

  try {
    const form = new FormData()
    form.append(
      'payload',
      JSON.stringify({
        session_id: null,
        request_id: `handoff-check-${Date.now()}`,
        action: 'message',
        message: '想要自然风的银色耳钉，120元以内',
        mode: 'outfit',
      }),
    )
    const answer = await fetchJson('/api/advisor/turn', { method: 'POST', body: form })
    turn = answer.data

    if (turn?.status === 'ok' && Array.isArray(turn.items) && turn.items.length > 0) {
      pass('顾问一轮', `${turn.items.length} 件，status=ok`)
    } else {
      fail('顾问一轮', `status=${turn?.status ?? '?'}，items=${Array.isArray(turn?.items) ? turn.items.length : '?'}`)
    }

    if (typeof turn?.reply === 'string' && turn.reply.trim()) {
      log(`      reply: ${turn.reply}`)
      if (isTemplateReply(turn.reply)) fail('回复来源', '是规则模板句（《…》符合你确认的…），不是模型')
      else pass('回复来源', '不是规则模板句')
    } else {
      fail('回复来源', '没有 reply 文本')
    }

    const image = turn?.items?.[0]?.image_url
    if (image) {
      const imageResponse = await fetch(`${base}${image}`, {
        method: 'HEAD',
        signal: AbortSignal.timeout(TIMEOUT),
      })
      if (imageResponse.ok) pass('作品图', `${image} → ${imageResponse.status}`)
      else fail('作品图', `${image} → ${imageResponse.status}`)
    } else {
      fail('作品图', '响应里没有 image_url')
    }
  } catch (error) {
    fail('顾问一轮', `请求失败：${error.message}`)
  }

  const report = {
    base,
    checkedAt: new Date().toISOString(),
    capabilities: caps,
    readyz: { status: readyStatus, body: ready },
    productCount: Array.isArray(products) ? products.length : null,
    turn: turn
      ? {
          status: turn.status,
          reply: turn.reply,
          itemCount: Array.isArray(turn.items) ? turn.items.length : null,
        }
      : null,
    results,
  }
  writeFileSync('handoff-check.json', JSON.stringify(report, null, 2))

  const failed = results.filter((result) => !result.ok)
  log('')
  if (failed.length > 0) {
    log(`结论：FAIL（${failed.length} 项未通过）——先别打开网页，按上面的提示修。`)
    process.exitCode = 1
  } else {
    log('结论：PASS —— 后端是真模型，可以打开网页了。')
    process.exitCode = 0
  }
  log('详细结果已写入 handoff-check.json。')
}

main().catch((error) => {
  console.error(`预检脚本自身出错：${error.stack ?? error.message}`)
  process.exitCode = 1
})
