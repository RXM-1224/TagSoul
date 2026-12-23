import { useCallback, useEffect, useState } from 'react'
import type { Capabilities, Handoff } from '../types/api.ts'
import type { Readyz } from '../api/client.ts'
import { getCapabilities, getHandoffs, getReadyz, replyHandoff } from '../api/client.ts'
import { Container } from '../components/ui.tsx'

const TOKEN_KEY = 'tagsoul.staff-token'

const TOPIC_LABELS: Record<string, string> = {
  discount_hold: '折扣 / 留货',
  delivery: '配送时间',
  returns: '退换',
  inventory: '库存',
  price: '价格',
}

export default function Staff() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? '')
  const [handoffs, setHandoffs] = useState<Handoff[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [reply, setReply] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async (currentToken: string) => {
    try {
      const list = await getHandoffs(currentToken)
      setHandoffs(list)
      sessionStorage.setItem(TOKEN_KEY, currentToken)
      setActiveId((prev) => prev ?? list[0]?.handoff_id ?? null)
    } catch (reason) {
      setHandoffs([])
      setError(reason instanceof Error ? reason.message : '加载失败')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (!token) return
    // 放到下一个任务里再拉取，避免在 effect 中同步触发一轮渲染。
    const timer = window.setTimeout(() => {
      void load(token)
    }, 0)
    return () => window.clearTimeout(timer)
  }, [token, load])

  const active = handoffs.find((handoff) => handoff.handoff_id === activeId) ?? handoffs[0] ?? null
  const answered = Boolean(active?.staff_message)

  const submitReply = async () => {
    if (!active || !reply.trim()) return
    setBusy(true)
    setError(null)
    try {
      await replyHandoff(token, active.handoff_id, reply.trim())
      setReply('')
      await load(token)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '回复失败')
    } finally {
      setBusy(false)
    }
  }

  if (!token || (error && handoffs.length === 0)) {
    return (
      <Container className="min-h-[60dvh] py-16 md:py-24">
        <div className="max-w-md">
          <p className="label">Staff / 店员入口</p>
          <h1 className="mt-5 text-[30px] leading-tight md:text-[38px]">待处理咨询</h1>
          <p className="mt-5 text-[13px] leading-7 text-muted">
            受保护的店员页面：查看需要人工确认的会话，并在原会话里回复顾客。
          </p>

          <form
            className="mt-10"
            onSubmit={(event) => {
              event.preventDefault()
              if (!token) return
              setBusy(true)
              setError(null)
              void load(token)
            }}
          >
            <label className="label" htmlFor="staff-token">
              Access Token
            </label>
            <input
              id="staff-token"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder="输入店员口令"
              className="mt-3 w-full border-b border-line bg-transparent py-3 text-[13px] outline-none focus:border-ink"
            />
            {error ? <p className="mt-3 text-[12px] text-accent">{error}</p> : null}
            <button type="submit" disabled={!token || busy} className="btn-ink mt-6 disabled:opacity-30">
              {busy ? '验证中…' : '进入'}
            </button>
          </form>

          <p className="mt-8 text-[11px] leading-6 text-muted">
            口令由后端 <code className="bg-paper-deep px-1.5 py-0.5">TAGSOUL_STAFF_TOKEN</code> 决定；
            开发默认值见后端启动说明，不要写进网页包或报告。
          </p>
        </div>
      </Container>
    )
  }

  return (
    <Container className="py-10 md:py-14">
      <div className="flex flex-wrap items-end justify-between gap-6 border-b border-line pb-6">
        <div>
          <p className="label">Staff / 店员入口</p>
          <h1 className="mt-4 text-[28px] leading-tight md:text-[36px]">待处理咨询</h1>
          <p className="mt-3 text-[12px] leading-6 text-muted">
            回复会直接出现在顾客的同一个对话里，并留下时间记录。
          </p>
        </div>
        <div className="flex items-center gap-5 text-[11px] tracking-[0.14em] text-muted">
          <span>{busy ? '同步中…' : `${handoffs.length} PENDING`}</span>
          <button
            type="button"
            onClick={() => {
              setBusy(true)
              setError(null)
              void load(token)
            }}
            className="border-b border-line pb-0.5 transition-colors hover:border-ink hover:text-ink"
          >
            刷新
          </button>
          <button
            type="button"
            onClick={() => {
              sessionStorage.removeItem(TOKEN_KEY)
              setToken('')
              setHandoffs([])
            }}
            className="transition-colors hover:text-ink"
          >
            退出
          </button>
        </div>
      </div>

      {error ? <p className="mt-4 text-[12px] text-accent">{error}</p> : null}

      {handoffs.length === 0 && !busy ? (
        <p className="border-b border-line py-24 text-[13px] text-muted">
          现在没有待处理的咨询。顾客在顾问页提到价格、到货或退换时，会出现在这里。
        </p>
      ) : null}

      <div className="grid gap-10 pt-8 lg:grid-cols-[300px_1fr] lg:gap-14">
        <ul>
          {handoffs.map((handoff) => {
            const isActive = active?.handoff_id === handoff.handoff_id
            return (
              <li key={handoff.handoff_id} className="border-b border-line">
                <button
                  type="button"
                  onClick={() => setActiveId(handoff.handoff_id)}
                  className={`w-full py-5 text-left transition-colors ${isActive ? '' : 'opacity-70 hover:opacity-100'}`}
                >
                  <div className="flex items-center justify-between text-[11px] tracking-[0.14em] text-muted">
                    <span className="num">{handoff.handoff_id.slice(-6).toUpperCase()}</span>
                    <span>{new Date(handoff.created_at).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}</span>
                  </div>
                  <p className={`mt-2 line-clamp-2 text-[14px] leading-6 ${isActive ? 'text-ink' : 'text-ink-soft'}`}>
                    {handoff.question}
                  </p>
                  <p className="mt-2 text-[11px] tracking-[0.12em] text-muted">
                    {handoff.staff_message ? '已回复' : '待回复'}
                    {handoff.topics.length > 0 ? ` · ${handoff.topics.map((topic) => TOPIC_LABELS[topic] ?? topic).join('、')}` : ''}
                  </p>
                </button>
              </li>
            )
          })}
        </ul>

        {active ? (
          <section className="border-t border-line pt-6 lg:border-l lg:border-t-0 lg:pl-10 lg:pt-0">
            <div className="flex items-baseline justify-between border-b border-line pb-4">
              <p className="label">Request / 顾客诉求</p>
              <p className="num text-[11px] tracking-[0.14em] text-muted">{active.handoff_id.toUpperCase()}</p>
            </div>
            <p className="mt-5 text-[14px] leading-8">{active.question}</p>
            <p className="mt-2 text-[11px] tracking-[0.12em] text-muted">
              {active.mode === 'room' ? '房间' : '穿搭'} · {active.group ?? 'constrained_ai'} ·{' '}
              {new Date(active.created_at).toLocaleString('zh-CN')}
            </p>

            <div className="mt-8 grid gap-8 sm:grid-cols-2">
              <div>
                <p className="label">Verified / 已核实</p>
                <ul className="mt-3 space-y-1.5 text-[12px] leading-6 text-muted">
                  {active.verified_facts.length === 0 ? <li>无</li> : null}
                  {active.verified_facts.map((fact) => (
                    <li key={fact.fact}>
                      {fact.fact}：{String(fact.value)}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="label">Pending / 待确认</p>
                <ul className="mt-3 space-y-1.5 text-[12px] leading-6 text-muted">
                  {active.pending_items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="mt-10">
              <p className="label">Thread / 会话记录</p>
              {!answered ? (
                <p className="mt-3 border-t border-line pt-4 text-[12px] text-muted">还没有回复。</p>
              ) : (
                <div className="mt-3 border-t border-line pt-4">
                  <div className="flex items-center justify-between text-[11px] tracking-[0.14em] text-muted">
                    <span>{active.staff_alias ?? '店员'}</span>
                    <span>{active.answered_at ? new Date(active.answered_at).toLocaleString('zh-CN') : ''}</span>
                  </div>
                  <p className="mt-2 text-[13px] leading-7 text-ink-soft">{active.staff_message}</p>
                </div>
              )}
            </div>

            {!answered ? (
              <div className="mt-8">
                <textarea
                  value={reply}
                  onChange={(event) => setReply(event.target.value)}
                  rows={3}
                  placeholder="回复顾客，例如：这款没有折扣，现货 2 件，今天下单周五前可以到。"
                  className="w-full resize-none border-b border-line bg-transparent py-3 text-[13px] leading-7 text-ink outline-none placeholder:text-muted focus:border-accent"
                />
                <button
                  type="button"
                  onClick={() => void submitReply()}
                  disabled={busy || !reply.trim()}
                  className="btn-ink mt-5 disabled:opacity-30"
                >
                  发送回复
                </button>
              </div>
            ) : null}
          </section>
        ) : null}
      </div>

      <RuntimePanel />
    </Container>
  )
}

function RuntimePanel() {
  const [caps, setCaps] = useState<Capabilities | null>(null)
  const [ready, setReady] = useState<Readyz | null>(null)

  useEffect(() => {
    let alive = true
    Promise.all([getCapabilities().catch(() => null), getReadyz().catch(() => null)]).then(([nextCaps, nextReady]) => {
      if (!alive) return
      setCaps(nextCaps)
      setReady(nextReady)
    })
    return () => {
      alive = false
    }
  }, [])

  const modelReady = ready?.checks?.ollama_model === true

  return (
    <section className="mt-16 border-t border-line pt-6">
      <p className="label">Runtime / 验收信息</p>
      <p className="mt-3 max-w-[40em] text-[11px] leading-6 text-muted">
        只放在店员页，消费者页面不显示模型内部状态。
      </p>
      <dl className="mt-4 grid gap-x-10 gap-y-2 text-[11px] sm:grid-cols-2">
        {[
          { label: 'APP', value: caps?.app_version ?? '—' },
          { label: 'CATALOG', value: caps?.catalog_version ?? '—' },
          { label: 'MODEL', value: caps?.model ?? '—' },
          { label: 'RANKER', value: caps?.ranker ?? '—' },
          { label: 'IMAGE', value: caps?.image_support ? 'ON' : 'OFF' },
          { label: 'OLLAMA', value: ready ? (modelReady ? 'READY' : 'OFFLINE / RULES') : '—' },
        ].map((row) => (
          <div key={row.label} className="flex items-baseline justify-between border-b border-line py-2">
            <dt className="mono tracking-[0.16em] text-muted">{row.label}</dt>
            <dd className="text-ink-soft">{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
