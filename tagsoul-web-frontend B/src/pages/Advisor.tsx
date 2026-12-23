import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type {
  AdvisorAction,
  AdvisorItem,
  AdvisorOption,
  AdvisorResponse,
  AdvisorStatus,
  Product,
  Scene,
} from '../types/api.ts'
import { categoryLabel } from '../types/api.ts'
import { ApiError, advisorTurn, getAdvisorSession, getCapabilities, getProducts } from '../api/client.ts'
import { money } from '../lib/format.ts'
import { newId } from '../lib/id.ts'
import { Price } from '../components/Price.tsx'
import { Container, ProductImage } from '../components/ui.tsx'

const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']

interface ChatMessage {
  id: string
  role: 'advisor' | 'user' | 'staff'
  text: string
  items?: AdvisorItem[]
  options?: AdvisorOption[]
  status?: AdvisorStatus
}

interface SendExtra {
  message?: string
  product_id?: string
  mode?: Scene
}

interface SendOptions {
  requestId?: string
  appendUser?: boolean
  withImage?: boolean
  draft?: string
}

interface RetryState {
  requestId: string
  action: AdvisorAction
  extra?: SendExtra
  image: File | null
  draft: string
}

function soften(text: string): string {
  return text
    .replace(/已切换到穿搭场景，?/g, '好，我们看今天要穿的。')
    .replace(/已切换到房间场景，?/g, '好，我们看房间这一角。')
    .replace(/穿搭场景/g, '今天的穿搭')
    .replace(/房间场景/g, '房间这一角')
    .replace(/场景/g, '方向')
}

function greeting(): ChatMessage {
  return {
    id: 'greeting',
    role: 'advisor',
    text: '先从哪儿开始？房间的一角，还是今天穿什么',
    options: [
      { action: 'switch_mode', label: '布置房间', mode: 'room' },
      { action: 'switch_mode', label: '搭配穿着', mode: 'outfit' },
    ],
  }
}

const QUICK_PROMPTS = ['自然一点的银色耳钉，120 元以内', '想给餐边一角添点颜色，180 元以内']

function restoredMessages(restored: AdvisorResponse): ChatMessage[] {
  if (restored.history?.length) {
    return restored.history.map((entry) => ({
      id: newId(),
      role: entry.role,
      text: entry.text,
      items: entry.items,
      options: entry.options,
      status: entry.status,
    }))
  }
  return [
    {
      id: 'restored',
      role: 'advisor',
      text: restored.reply,
      items: restored.items,
      options: restored.options,
      status: restored.status,
    },
  ]
}

/** 小鬼的头像：直接用品牌标记，让它像一个人，而不是一段系统文案。 */
function GhostAvatar() {
  return (
    <span className="ghost-avatar" aria-hidden="true">
      <img src="/brand/tagsoul-avatar.png" alt="" />
    </span>
  )
}

export default function Advisor() {
  const [searchParams] = useSearchParams()
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [session, setSession] = useState<AdvisorResponse | null>(null)
  const [catalog, setCatalog] = useState<Record<string, Product>>({})
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [image, setImage] = useState<File | null>(null)
  const [consent, setConsent] = useState(false)
  const [restoring, setRestoring] = useState(true)
  const [imageSupport, setImageSupport] = useState<boolean | null>(null)
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [retry, setRetry] = useState<RetryState | null>(null)

  const deploymentId = import.meta.env.VITE_DEPLOYMENT_ID ?? (typeof window === 'undefined' ? 'local' : window.location.host)
  const sessionKey = `tagsoul.session:${deploymentId}`
  const sessionIdRef = useRef<string | null>(localStorage.getItem(sessionKey))
  const bottomRef = useRef<HTMLDivElement | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)
  const stickRef = useRef(true)
  const requestSeq = useRef(0)
  const sendingRef = useRef(false)
  const bootedRef = useRef(false)
  const previewUrlRef = useRef<string | null>(null)

  const setImageFile = useCallback((file: File | null) => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current)
      previewUrlRef.current = null
    }
    if (file) {
      previewUrlRef.current = URL.createObjectURL(file)
      setImagePreview(previewUrlRef.current)
    } else {
      setImagePreview(null)
    }
    setImage(file)
    if (!file) setConsent(false)
  }, [])

  useEffect(() => {
    getProducts()
      .then((list) => setCatalog(Object.fromEntries(list.map((product) => [product.product_id, product]))))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    let alive = true
    getCapabilities()
      .then((caps) => {
        if (!alive) return
        const supported = Boolean(caps.image_support)
        setImageSupport(supported)
        if (!supported) setImageFile(null)
      })
      .catch(() => {
        if (alive) setImageSupport(false)
      })
    return () => {
      alive = false
    }
  }, [setImageFile])

  useEffect(
    () => () => {
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current)
    },
    [],
  )

  useEffect(() => {
    let alive = true
    const stored = sessionIdRef.current
    if (!stored) {
      setMessages([greeting()])
      setRestoring(false)
      return
    }
    getAdvisorSession(stored)
      .then((restored) => {
        if (!alive) return
        if (restored) {
          setSession(restored)
          setMessages(restoredMessages(restored))
        } else {
          localStorage.removeItem(sessionKey)
          sessionIdRef.current = null
          setMessages([greeting()])
          setNotice('上一段对话在这台后端上找不到了，已经为你开了一段新的。')
        }
      })
      .catch(() => {
        if (alive) setMessages([greeting()])
      })
      .finally(() => {
        if (alive) setRestoring(false)
      })
    return () => {
      alive = false
    }
  }, [sessionKey])

  useEffect(() => {
    if (stickRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [messages, sending])

  const onChatScroll = () => {
    const element = listRef.current
    if (!element) return
    stickRef.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80
  }

  const send = useCallback(
    async (action: AdvisorAction, extra?: SendExtra, options: SendOptions = {}) => {
      if (sendingRef.current) return
      sendingRef.current = true
      setSending(true)
      setError(null)
      setNotice(null)
      setRetry(null)

      const requestId = options.requestId ?? newId()
      const sequence = ++requestSeq.current
      const appendUser = options.appendUser ?? Boolean(extra?.message)
      const attachImage = Boolean(options.withImage && image && consent)

      if (appendUser && extra?.message) {
        stickRef.current = true
        setMessages((prev) => [...prev, { id: newId(), role: 'user', text: extra.message ?? '' }])
      }

      try {
        const response = await advisorTurn(
          {
            session_id: sessionIdRef.current,
            request_id: requestId,
            action,
            ...extra,
          },
          attachImage ? image : null,
        )
        if (sequence !== requestSeq.current) return

        sessionIdRef.current = response.session_id
        localStorage.setItem(sessionKey, response.session_id)
        setSession(response)
        setMessages((prev) => [
          ...prev,
          {
            id: newId(),
            role: 'advisor',
            text: response.reply,
            items: response.items,
            options: response.options,
            status: response.status,
          },
        ])
        if (attachImage) {
          setImageFile(null)
        }
        if (options.draft !== undefined) setInput('')
      } catch (reason) {
        if (sequence !== requestSeq.current) return

        if (reason instanceof ApiError && reason.status === 409) {
          const stored = sessionIdRef.current
          if (stored) {
            const restored = await getAdvisorSession(stored).catch(() => null)
            if (restored) {
              setSession(restored)
              setMessages(restoredMessages(restored))
            }
          }
          setNotice('选择已更新，请看最新一组。')
          return
        }

        setError(reason instanceof Error ? reason.message : '顾问暂时没有响应')
        setRetry({
          requestId,
          action,
          extra,
          image: attachImage ? image : null,
          draft: options.draft ?? '',
        })
        if (options.draft) setInput(options.draft)
      } finally {
        if (sequence === requestSeq.current) {
          sendingRef.current = false
          setSending(false)
        }
      }
    },
    [consent, image, sessionKey, setImageFile],
  )

  useEffect(() => {
    if (restoring || bootedRef.current) return
    bootedRef.current = true
    const mode = searchParams.get('mode')
    if ((mode === 'room' || mode === 'outfit') && !sessionIdRef.current) {
      void send('switch_mode', { mode })
    }
  }, [restoring, searchParams, send])

  useEffect(() => {
    if (session?.status !== 'waiting_human') return
    const sessionId = session.session_id
    let cancelled = false
    const timer = window.setInterval(() => {
      getAdvisorSession(sessionId)
        .then((next) => {
          if (cancelled || !next || next.status === 'waiting_human') return
          setSession(next)
          setMessages((prev) => [
            ...prev,
            {
              id: newId(),
              role: 'staff',
              text: next.reply,
              items: next.items,
              options: next.options,
              status: next.status,
            },
          ])
          window.clearInterval(timer)
        })
        .catch(() => undefined)
    }, 3000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [session?.status, session?.session_id])

  const handleOption = (option: AdvisorOption) => {
    if (option.action === 'message') {
      void send('message', { message: option.label, product_id: option.product_id })
      return
    }
    setImageFile(null)
    void send(option.action, { product_id: option.product_id, mode: option.mode })
  }

  const retryLast = () => {
    if (!retry) return
    const current = retry
    setRetry(null)
    void send(current.action, current.extra, {
      requestId: current.requestId,
      appendUser: false,
      withImage: Boolean(current.image),
      draft: current.draft,
    })
  }

  const doSend = () => {
    const text = input.trim()
    if (!text && !image) return
    if (image && imageSupport !== true) {
      setError('图片暂不可用，先用文字描述。')
      return
    }
    if (image && !consent) {
      setError('上传图片前需要先勾选同意处理。')
      return
    }
    setInput('')
    void send('message', { message: text || '（请看这张图）' }, { withImage: Boolean(image), draft: text })
  }

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    doSend()
  }

  const pickImage = (file: File | null) => {
    if (!file) return
    if (imageSupport !== true) {
      setError('图片暂不可用，先用文字描述。')
      return
    }
    if (!IMAGE_TYPES.includes(file.type)) {
      setError('只支持 JPEG、PNG、WebP 图片。')
      return
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError('图片超过 5MB，请压缩后再上传。')
      return
    }
    setError(null)
    setImageFile(file)
  }

  const profile = session?.profile
  const profileRows = profile
    ? [
        { label: '预算', value: profile.budget_max_fen ? money(profile.budget_max_fen) : '' },
        { label: '颜色', value: (profile.colors ?? []).join('、') },
        { label: '风格', value: (profile.styles ?? []).join('、') },
        { label: '材质', value: (profile.materials ?? []).join('、') },
        { label: '形态', value: (profile.shapes ?? []).join('、') },
        { label: '质感', value: (profile.finishes ?? []).join('、') },
        { label: '宽度', value: profile.max_width_cm ? `≤ ${profile.max_width_cm} cm` : '' },
        { label: '品类', value: (profile.categories ?? []).map(categoryLabel).join('、') },
      ].filter((row) => row.value)
    : []
  const plan = session?.plan
  const selectedProducts = (plan?.selected_ids ?? [])
    .map((id) => catalog[id])
    .filter((product): product is Product => Boolean(product))
  const selectedPriced = selectedProducts.filter((product) => product.price_fen !== null)
  const selectedTotal = selectedPriced.reduce((sum, product) => sum + (product.price_fen ?? 0), 0)
  const selectedUnpriced = selectedProducts.length - selectedPriced.length
  const lastOptionsId = messages.length > 0 ? messages[messages.length - 1].id : ''
  const waiting = session?.status === 'waiting_human'

  return (
    <Container className="py-10 md:py-14">
      <div className="flex flex-wrap items-baseline justify-between gap-4 border-b border-line pb-6">
        <div>
          <p className="label">问问小鬼</p>
          <h1 className="mt-3 text-[26px] leading-tight md:text-[32px]">
            和小鬼聊聊
          </h1>
        </div>
        <div className="flex items-center gap-2 text-[11px] tracking-[0.14em] text-muted">
          {waiting ? (
            <>
              <span className="h-1 w-1 animate-pulse rounded-full bg-accent" />
              店员这就来
            </>
          ) : (
            <>
              <span className="h-1 w-1 rounded-full bg-sage" />
              在线
            </>
          )}
        </div>
      </div>

      <div className="grid gap-12 pt-8 lg:grid-cols-[1fr_280px] lg:gap-16">
        <section className="flex flex-col">
          <div ref={listRef} onScroll={onChatScroll} className="max-h-[58dvh] space-y-6 overflow-y-auto pr-1">
            {notice ? <p className="text-[12px] leading-6 text-muted">{notice}</p> : null}
            {restoring ? <p className="label">正在恢复上次的对话…</p> : null}

            {messages.map((message) => (
              <div key={message.id}>
                {message.role === 'user' ? (
                  <div className="msg-in flex justify-end">
                    <div className="bubble bubble-user max-w-[86%] px-4 py-3 md:px-5">
                      <p className="whitespace-pre-line text-[14px] leading-7">{message.text}</p>
                    </div>
                  </div>
                ) : message.role === 'staff' ? (
                  <div className="border-l border-accent pl-5">
                    <p className="label">Staff / 店员回复</p>
                    <p className="mt-2 text-[15px] leading-8">{message.text}</p>
                  </div>
                ) : (
                  <div className="msg-in flex items-start gap-3 md:gap-4">
                    <GhostAvatar />
                    <div className="min-w-0 max-w-[32em]">
                      <p className="mb-2 flex items-baseline gap-2 text-[11px] tracking-[0.12em] text-muted">
                        <span className="text-ink-soft">小鬼</span>
                        <span className="text-[10px] tracking-[0.18em] text-muted/60">GHOST</span>
                      </p>
                      <div className="bubble w-fit max-w-full px-4 py-3 md:px-5 md:py-4">
                        <p className="whitespace-pre-line text-[15px] leading-7 md:text-[16px]">
                          {soften(message.text)}
                        </p>
                      </div>
                    {message.status === 'retryable_error' ? (
                      <p className="mt-2 text-[11px] tracking-[0.14em] text-accent">这句没走通，可以重试</p>
                    ) : null}

                    {message.items && message.items.length > 0 ? (
                      <div className="mt-6 divide-y divide-line border-t border-line">
                        {message.items.map((item) => {
                          const selected = plan?.selected_ids.includes(item.product_id) ?? false
                          return (
                            <div key={item.product_id} className="group flex gap-5 py-4">
                              <Link to={`/product/${item.product_id}`} className="h-[104px] w-20 shrink-0 overflow-hidden bg-paper-deep">
                                <ProductImage
                                  src={item.image_url}
                                  alt={item.title}
                                  className="h-full w-full transition-transform duration-700 group-hover:scale-[1.04]"
                                />
                              </Link>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-baseline justify-between gap-3">
                                  <p className="text-[11px] tracking-[0.14em] text-muted">
                                    {item.kind === 'explore' ? 'Explore / 也可以试试' : 'Recommendation / 推荐'}
                                  </p>
                                  <Price fen={item.price_fen} className="text-[13px]" />
                                </div>
                                <Link
                                  to={`/product/${item.product_id}`}
                                  className="mt-1.5 block font-serif text-[16px] leading-6 transition-colors group-hover:text-accent"
                                >
                                  {item.title}
                                </Link>
                                <p className="mt-1 text-[11px] tracking-[0.12em] text-muted">
                                  {item.artist_name}
                                  {item.availability !== 'available' ? ' · 库存待确认' : ''}
                                </p>
                                <p className="mt-2 line-clamp-2 text-[12px] leading-6 text-muted">{item.reason}</p>
                                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] tracking-[0.1em]">
                                  <button
                                    type="button"
                                    disabled={sending || selected}
                                    onClick={() => void send('select', { product_id: item.product_id })}
                                    className="border-b border-line pb-0.5 text-muted transition-colors hover:border-ink hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                                  >
                                    {selected ? '已在方案' : '加入方案'}
                                  </button>
                                  <Link
                                    to={`/artist/${item.artist_id}`}
                                    className="text-muted transition-colors hover:text-ink"
                                  >
                                    看看作者 →
                                  </Link>
                                </div>
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    ) : null}

                    {message.options && message.options.length > 0 ? (
                      <div className="mt-5 flex flex-wrap gap-x-6 gap-y-3">
                        {message.options.map((option, index) => {
                          const active = message.id === lastOptionsId && !sending
                          const scene = option.action === 'switch_mode'
                          return (
                            <button
                              key={`${option.action}-${option.product_id ?? option.mode ?? index}`}
                              type="button"
                              onClick={() => handleOption(option)}
                              disabled={!active}
                              className={`${scene ? 'min-w-[150px] rounded-xl px-4 py-3 text-left' : 'rounded-full px-3.5 py-1.5'} border text-[12px] transition-colors ${
                                active
                                  ? 'border-line text-muted hover:border-ink hover:text-ink'
                                  : 'cursor-not-allowed border-line/50 text-muted/40'
                              }`}
                            >
                              {option.label}
                              {option.mode ? (
                                <span className="mt-1 block text-[11px] tracking-[0.08em] text-muted/70">
                                  {option.mode === 'room' ? 'ROOM / 摆件 · 花器 · 挂画' : 'OUTFIT / 耳饰 · 项链 · 戒指'}
                                </span>
                              ) : null}
                            </button>
                          )
                        })}
                      </div>
                    ) : null}
                    </div>
                  </div>
                )}
              </div>
            ))}

            {sending ? (
              <div className="msg-in flex items-start gap-3 md:gap-4">
                <GhostAvatar />
                <div className="bubble px-4 py-3">
                  <span className="typing" aria-label="小鬼正在输入">
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>

          {messages.length <= 3 && !sending ? (
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 border-t border-line pt-5">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => setInput(prompt)}
                  className="text-left text-[12px] text-muted transition-colors hover:text-ink"
                >
                  {prompt}
                </button>
              ))}
            </div>
          ) : null}

          <form onSubmit={submit} className="mt-6 border-t border-line pt-5">
            {error ? (
              <p className="mb-3 text-[12px] text-accent">
                {error}
                {retry ? (
                  <button type="button" onClick={retryLast} className="ml-3 underline underline-offset-4 hover:no-underline">
                    重试
                  </button>
                ) : null}
              </p>
            ) : null}

            {image ? (
              <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-line bg-card p-2 text-[11px] tracking-[0.1em] text-muted">
                {imagePreview ? (
                  <img src={imagePreview} alt="" className="h-12 w-12 shrink-0 rounded-md object-cover" />
                ) : null}
                <span className="max-w-[180px] truncate">{image.name}</span>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(event) => setConsent(event.target.checked)}
                    className="h-3 w-3 accent-ink"
                  />
                  同意处理这张图（默认不保存原图）
                </label>
                <button type="button" onClick={() => setImageFile(null)} className="underline-offset-4 hover:underline">
                  移除
                </button>
              </div>
            ) : null}

            <div className="flex items-end gap-3 rounded-[14px] border border-line bg-card p-3 focus-within:border-ink focus-within:ring-2 focus-within:ring-accent/15">
              {imageSupport === true ? (
                <label className="flex min-h-[44px] cursor-pointer items-center gap-1.5 pb-3 text-[11px] tracking-[0.1em] text-muted transition-colors hover:text-ink">
                  <span aria-hidden="true">↑</span>
                  上传照片
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="hidden"
                    onChange={(event) => {
                      pickImage(event.target.files?.[0] ?? null)
                      event.target.value = ''
                    }}
                  />
                </label>
              ) : null}
              <textarea
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    doSend()
                  }
                }}
                rows={1}
                placeholder="说说看，比如「自然一点的银色耳钉，120 元以内」"
                className="max-h-32 min-h-[44px] flex-1 resize-none bg-transparent py-3 text-[15px] leading-6 text-ink outline-none placeholder:text-muted md:text-[16px]"
              />
              <button
                type="submit"
                disabled={sending || (!input.trim() && !image)}
                className="btn-ink min-h-[44px] disabled:cursor-not-allowed disabled:opacity-30"
              >
                发送
              </button>
            </div>
            {!input.trim() && !image ? (
              <p className="mt-2 text-[11px] leading-5 text-muted">
                {imageSupport === false ? '图片功能暂未开启；先用文字描述。' : '写一句，或上传一张照片后发送。'}
              </p>
            ) : null}
          </form>
        </section>

        <aside className="space-y-10 self-start lg:border-l lg:border-line lg:pl-8">
          <section>
            <p className="label">它记住的</p>
            {profileRows.length > 0 ? (
              <dl className="mt-4 text-[12px]">
                {profileRows.map((row) => (
                  <div key={row.label} className="flex gap-4 border-b border-line py-2.5">
                    <dt className="w-8 shrink-0 tracking-[0.18em] text-muted">{row.label}</dt>
                    <dd className="leading-6 text-ink-soft">{row.value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="mt-4 text-[12px] leading-7 text-muted">
                还没说什么。说一句预算或喜欢的颜色，它就会记下来。
              </p>
            )}
          </section>

          <section>
            <p className="label">你的方案</p>
            {plan && plan.selected_ids.length > 0 ? (
              <div className="mt-4">
                <ul className="space-y-2 text-[12px]">
                  {plan.selected_ids.map((id) => (
                    <li key={id}>
                      <Link to={`/product/${id}`} className="block truncate text-ink-soft transition-colors hover:text-accent">
                        {catalog[id]?.title ?? id}
                      </Link>
                    </li>
                  ))}
                </ul>
                <div className="mt-4 space-y-1 border-t border-line pt-3 text-[11px] leading-5 tracking-[0.08em] text-muted">
                  <p>
                    已选 {plan.selected_ids.length} 件
                    {selectedUnpriced > 0 ? ` · ${selectedUnpriced} 件价格待确认` : ''}
                  </p>
                  <p>合计 {selectedPriced.length > 0 ? money(selectedTotal) : '—'}</p>
                  <p>剩余预算 {plan.remaining_budget_fen == null ? '未设' : money(plan.remaining_budget_fen)}</p>
                </div>
              </div>
            ) : (
              <p className="mt-4 text-[12px] leading-7 text-muted">方案还空着。看到合适的，点一下就能放进来。</p>
            )}
          </section>

          <section className="border-t border-line pt-5">
            <p className="label">说明</p>
            <p className="mt-3 text-[11px] leading-6 text-muted">
              价格和库存以店里为准。折扣、留货、到货时间这些它没有依据，会转给店员。
            </p>
          </section>
        </aside>
      </div>
    </Container>
  )
}
