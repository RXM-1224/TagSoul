import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Artist, Product } from '../types/api.ts'
import { categoryLabel } from '../types/api.ts'
import { getArtist, getProducts } from '../api/client.ts'
import { formatPrice } from '../lib/format.ts'
import { Container, ErrorState, Loading, ProductImage } from '../components/ui.tsx'

type PayMethod = 'wechat' | 'alipay' | 'card'

const PAY_METHODS: { id: PayMethod; label: string; note: string }[] = [
  { id: 'wechat', label: '微信支付', note: '扫码后确认' },
  { id: 'alipay', label: '支付宝', note: '跳转后确认' },
  { id: 'card', label: '银行卡', note: '支持储蓄卡 / 信用卡' },
]

interface FormState {
  name: string
  phone: string
  region: string
  address: string
  note: string
}

const EMPTY_FORM: FormState = { name: '', phone: '', region: '', address: '', note: '' }

export default function Checkout() {
  const [searchParams] = useSearchParams()
  const productId = searchParams.get('product') ?? ''

  const [product, setProduct] = useState<Product | null>(null)
  const [artist, setArtist] = useState<Artist | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [method, setMethod] = useState<PayMethod>('wechat')
  const [touched, setTouched] = useState(false)
  const [paid, setPaid] = useState<{ orderId: string } | null>(null)

  useEffect(() => {
    if (!productId) return
    let alive = true
    getProducts()
      .then(async (all) => {
        const found = all.find((item) => item.product_id === productId)
        if (!found) throw new Error('这件好像已经不在店里了')
        const detail = await getArtist(found.artist_id)
        if (!alive) return
        setProduct(found)
        setArtist(detail)
      })
      .catch((reason: unknown) => {
        if (alive) setError(reason instanceof Error ? reason.message : '暂时取不到这件作品')
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [productId])

  const errors = {
    name: form.name.trim().length < 2 ? '请填写收件人' : '',
    phone: /^1\d{10}$/.test(form.phone.trim()) ? '' : '请填写 11 位手机号',
    region: form.region.trim().length < 2 ? '请填写省市区' : '',
    address: form.address.trim().length < 5 ? '请填写详细地址' : '',
  }
  const hasError = Object.values(errors).some(Boolean)

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setTouched(true)
    if (hasError || !product || product.price_fen === null) return
    const orderId = `TS-${Date.now().toString(36).toUpperCase().slice(-6)}`
    setPaid({ orderId })
  }

  if (!productId) {
    return (
      <Container>
        <ErrorState message="没有指定要购买的作品" />
      </Container>
    )
  }

  if (loading) {
    return (
      <Container>
        <Loading label="正在核对库存…" />
      </Container>
    )
  }

  if (error || !product) {
    return (
      <Container>
        <ErrorState message={error ?? '暂时取不到这件作品'} />
      </Container>
    )
  }

  if (paid) {
    return (
      <Container className="py-16 md:py-24">
        <div className="mx-auto max-w-[30em] text-center">
          <div className="mx-auto flex h-20 w-20 items-center justify-center rounded-full border border-accent text-[22px] text-accent">✦</div>
          <p className="mono mt-8 text-[11px] tracking-[0.2em] text-muted">ORDER CONFIRMED</p>
          <h1 className="mt-4 text-[30px] leading-[1.2] md:text-[42px]">已经替你留好了</h1>
          <p className="mt-4 text-[13px] leading-8 text-muted">
            订单号 <span className="num text-ink-soft">{paid.orderId}</span>。二十四小时内会有人跟你确认成色和寄送，
              留意下手机
          </p>

          <div className="mt-8 border-t border-line pt-5 text-left">
            <div className="flex items-center justify-between text-[12px]">
              <span className="text-muted">作品</span>
              <span>{product.title}</span>
            </div>
            <div className="mt-2 flex items-center justify-between text-[12px]">
              <span className="text-muted">金额</span>
              <span className="num">{formatPrice(product.price_fen)}</span>
            </div>
            <div className="mt-2 flex items-center justify-between text-[12px]">
              <span className="text-muted">收件</span>
              <span>
                {form.name} · {form.phone}
              </span>
            </div>
          </div>

          <p className="mt-6 text-[11px] leading-6 text-muted">
            演示版本：这里不产生真实扣款，也不会真的发货。
          </p>

          <div className="mt-8 flex items-center justify-center gap-3">
            <Link to="/catalog" className="btn-ghost">
              继续逛逛
            </Link>
            <Link to="/advisor" className="btn-ink">
              告诉小鬼你买了什么
            </Link>
          </div>
        </div>
      </Container>
    )
  }

  const buyable = product.availability === 'available' && product.price_fen !== null

  return (
    <Container className="pt-12 md:pt-16">
      <p className="mono text-[11px] tracking-[0.2em] text-muted">CHECKOUT</p>
      <h1 className="mt-6 text-[34px] leading-[1.1] tracking-[-0.01em] md:text-[48px]">确认这一件</h1>
      <p className="mt-3 max-w-[32em] text-[14px] leading-7 text-muted">
              这里只登记，不扣款。留个联系方式，我们会先跟你确认成色，再寄
      </p>

      <div className="mt-12 grid gap-10 md:grid-cols-12 md:gap-12">
        {/* 订单摘要 */}
        <aside className="md:col-span-5 md:sticky md:top-24 md:self-start">
          <div className="border-t border-line pt-5">
            <div className="flex gap-4">
              <div className="h-28 w-24 shrink-0 overflow-hidden rounded-lg bg-paper-deep">
                <ProductImage src={product.image_url} alt={product.title} className="h-full w-full" />
              </div>
              <div className="min-w-0">
                <p className="text-[14px] leading-6">{product.title}</p>
                <p className="mt-1 text-[11px] tracking-[0.1em] text-muted">
                  {artist?.name ?? '—'} · {categoryLabel(product.category)}
                </p>
                <p className="num mt-2 text-[13px]">{formatPrice(product.price_fen)}</p>
              </div>
            </div>

            <div className="mt-5 space-y-2 border-t border-dashed border-line pt-4 text-[12px]">
              <Row label="数量" value="1 件" />
              <Row label="运费" value="待确认" />
              <Row label="合计" value={formatPrice(product.price_fen)} strong />
            </div>
          </div>

          <p className="mt-4 text-[11px] leading-6 text-muted">
              手作多为单件，成色与尺寸以实物为准。若已售出，我们会全额退回
          </p>
        </aside>

        {/* 表单 */}
        <form onSubmit={submit} className="space-y-8 md:col-span-7">
          <section>
            <p className="label">收件信息</p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="收件人" error={touched ? errors.name : ''}>
                <input
                  className="field"
                  value={form.name}
                  onChange={(event) => setForm({ ...form, name: event.target.value })}
                  placeholder="怎么称呼你"
                />
              </Field>
              <Field label="手机号" error={touched ? errors.phone : ''}>
                <input
                  className="field"
                  inputMode="numeric"
                  value={form.phone}
                  onChange={(event) => setForm({ ...form, phone: event.target.value.replace(/\D/g, '').slice(0, 11) })}
                  placeholder="用于确认与寄送"
                />
              </Field>
              <Field label="省 / 市 / 区" error={touched ? errors.region : ''}>
                <input
                  className="field"
                  value={form.region}
                  onChange={(event) => setForm({ ...form, region: event.target.value })}
                  placeholder="例如 广东 深圳 南山区"
                />
              </Field>
              <Field label="详细地址" error={touched ? errors.address : ''}>
                <input
                  className="field"
                  value={form.address}
                  onChange={(event) => setForm({ ...form, address: event.target.value })}
                  placeholder="街道、门牌号"
                />
              </Field>
            </div>
            <Field label="留言" className="mt-3">
              <textarea
                className="field min-h-[88px] resize-none"
                value={form.note}
                onChange={(event) => setForm({ ...form, note: event.target.value })}
                placeholder="想说的话、送礼备注，或者希望我们注意的细节"
              />
            </Field>
          </section>

          <section>
            <p className="label">支付方式</p>
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              {PAY_METHODS.map((item) => {
                const active = method === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setMethod(item.id)}
                    className={`border px-4 py-3 text-left transition-colors ${
                      active ? 'border-accent bg-paper-deep' : 'border-line hover:border-ink/60'
                    }`}
                  >
                    <span className="flex items-center gap-2 text-[12px]">
                      <span
                        className={`h-2 w-2 rounded-full ${active ? 'bg-accent' : 'bg-line'}`}
                        aria-hidden="true"
                      />
                      {item.label}
                    </span>
                    <span className="mt-1 block text-[11px] text-muted">{item.note}</span>
                  </button>
                )
              })}
            </div>
          </section>

          <div className="border-t border-dashed border-line pt-5">
            <div className="flex items-baseline justify-between">
              <span className="text-[12px] text-muted">应付</span>
              <span className="num text-[22px]">{formatPrice(product.price_fen)}</span>
            </div>

            <button type="submit" disabled={!buyable} className="btn-ink mt-4 w-full disabled:opacity-40">
              {buyable ? '确认支付' : '这件暂时不可购买'}
            </button>

            <p className="mt-3 text-center text-[11px] leading-6 text-muted">
              点击即表示同意我们的寄送与退换说明。演示环境不会真实扣款。
            </p>
          </div>
        </form>
      </div>
    </Container>
  )
}

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex items-baseline justify-between">
      <span className="text-muted">{label}</span>
      <span className={strong ? 'num text-[13px] text-ink' : 'num text-ink-soft'}>{value}</span>
    </div>
  )
}

function Field({
  label,
  error,
  children,
  className = '',
}: {
  label: string
  error?: string
  children: ReactNode
  className?: string
}) {
  return (
    <label className={`block ${className}`}>
      <span className="text-[11px] tracking-[0.12em] text-muted">{label}</span>
      <div className="mt-1.5">{children}</div>
      {error ? <span className="mt-1 block text-[11px] text-seal">{error}</span> : null}
    </label>
  )
}
