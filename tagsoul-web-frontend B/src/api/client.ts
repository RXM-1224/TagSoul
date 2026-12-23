import type {
  AdvisorItem,
  AdvisorRequest,
  AdvisorResponse,
  Artist,
  ArtistDetail,
  Capabilities,
  Handoff,
  Product,
} from '../types/api.ts'
import { normalizeAdvisorOptions } from '../lib/advisor.ts'

// 同一份客户端同时服务 mock 与真后端：只换 BASE 或走 vite proxy。
const BASE = import.meta.env.VITE_API_BASE ?? ''

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type RawAdvisorResponse = Omit<AdvisorResponse, 'options'> & { options?: unknown }

function normalizeAdvisorResponse(data: unknown): AdvisorResponse {
  const raw = data as RawAdvisorResponse
  const items: AdvisorItem[] = Array.isArray(raw.items) ? raw.items : []
  return { ...raw, items, options: normalizeAdvisorOptions(raw.options, items) }
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    // A 的会话按访客 cookie 绑定，所有请求都要带上同一个 cookie
    credentials: 'include',
    headers: { accept: 'application/json' },
    ...init,
  })
  const text = await response.text()
  const data: unknown = text ? JSON.parse(text) : null
  if (!response.ok) {
    const detail =
      data && typeof data === 'object' && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : `请求失败（HTTP ${response.status}）`
    throw new ApiError(detail, response.status)
  }
  return data as T
}

export function getHealth(): Promise<{ status: string; catalog_version: string }> {
  return fetchJson('/api/health')
}

export function getCapabilities(): Promise<Capabilities> {
  return fetchJson<Capabilities>('/api/advisor/capabilities')
}

/** 后端就绪检查：Ollama 是否真的可用。503 表示服务在跑但模型没接上。 */
export interface Readyz {
  ok: boolean
  checks?: {
    catalog?: boolean
    sessions?: boolean
    ollama_model?: boolean
  }
}

export async function getReadyz(): Promise<Readyz> {
  const response = await fetch(`${BASE}/readyz`, { credentials: 'include' })
  const data = (await response.json().catch(() => null)) as { checks?: Readyz['checks'] } | null
  return { ok: response.ok, checks: data?.checks }
}

export function getProducts(params?: Record<string, string>): Promise<Product[]> {
  const query = params ? `?${new URLSearchParams(params).toString()}` : ''
  return fetchJson<Product[]>(`/api/products${query}`)
}

export function getProduct(id: string): Promise<Product> {
  return fetchJson<Product>(`/api/products/${encodeURIComponent(id)}`)
}

export function getArtists(): Promise<Artist[]> {
  return fetchJson<Artist[]>('/api/artists')
}

export function getArtist(id: string): Promise<ArtistDetail> {
  return fetchJson<ArtistDetail>(`/api/artists/${encodeURIComponent(id)}`)
}

// 按契约用 multipart：payload 走 JSON 字段，图片可选且默认不保存。
export async function advisorTurn(
  payload: AdvisorRequest,
  image?: File | null,
  options?: { signal?: AbortSignal },
): Promise<AdvisorResponse> {
  const form = new FormData()
  form.append('payload', JSON.stringify(payload))
  if (image) form.append('image', image, image.name)

  const fallbackTimeout =
    typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function'
      ? AbortSignal.timeout(90_000)
      : undefined

  let response: Response
  try {
    response = await fetch(`${BASE}/api/advisor/turn`, {
      method: 'POST',
      body: form,
      credentials: 'include',
      signal: options?.signal ?? fallbackTimeout,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('顾问响应超时，可以重试刚才那一句。', 408)
    }
    throw error
  }
  const text = await response.text()
  const data: unknown = text ? JSON.parse(text) : null

  if (response.status === 409) {
    const detail =
      data && typeof data === 'object' && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : '选择已更新，请看最新一组。'
    throw new ApiError(detail, 409)
  }

  // 契约允许用 4xx 返回 retryable_error 形状，页面需要照常渲染。
  if (data && typeof data === 'object' && 'status' in data && 'reply' in data) {
    return normalizeAdvisorResponse(data)
  }
  if (!response.ok) {
    const detail =
      data && typeof data === 'object' && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : `请求失败（HTTP ${response.status}）`
    throw new ApiError(detail, response.status)
  }
  return normalizeAdvisorResponse(data)
}

export async function getAdvisorSession(sessionId: string): Promise<AdvisorResponse | null> {
  const response = await fetch(`${BASE}/api/advisor/session/${encodeURIComponent(sessionId)}`, {
    credentials: 'include',
  })
  if (response.status === 404) return null
  const text = await response.text()
  const data: unknown = text ? JSON.parse(text) : null
  if (!response.ok) throw new ApiError(`会话恢复失败（HTTP ${response.status}）`, response.status)
  return normalizeAdvisorResponse(data)
}

/* ---------- 店员入口（A 的 0.5.2 接口） ---------- */

export async function getHandoffs(token: string): Promise<Handoff[]> {
  const data = await fetchJson<{ handoffs?: Handoff[] } | Handoff[]>('/api/staff/handoffs?status=pending', {
    headers: { accept: 'application/json', 'X-TagSoul-Staff-Token': token },
  })
  return Array.isArray(data) ? data : (data.handoffs ?? [])
}

export function replyHandoff(token: string, handoffId: string, message: string, alias?: string): Promise<Handoff> {
  return fetchJson<Handoff>(`/api/staff/handoffs/${encodeURIComponent(handoffId)}/reply`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json',
      'X-TagSoul-Staff-Token': token,
    },
    body: JSON.stringify(alias ? { message, staff_alias: alias } : { message }),
  })
}
