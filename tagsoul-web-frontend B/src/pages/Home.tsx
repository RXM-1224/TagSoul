import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Artist, Product } from '../types/api.ts'
import { getArtists, getProducts } from '../api/client.ts'
import { Price } from '../components/Price.tsx'
import { Container, ErrorState, Loading, ProductImage } from '../components/ui.tsx'

const STEPS = [
  { title: '从一件小事说起', body: '外套起了球，桌上堆着没拆的快递。不用给风格起名字，说场景就够了' },
  { title: '它替你收拢', body: '把预算、颜色、材质理清楚，再从不多的几件里挑出合适的' },
  { title: '最后用眼睛确认', body: '看照片，看作者，看边角有没有磨好。喜欢就留下，不喜欢就换个方向' },
]

// 首页这一排只放底色干净的六件：冷白底、主体居中，横着看才是一组。
// 数据里换掉某件时，退回"在售 + 有价"的原规则。
const FEATURED_IDS = ['a03-r10', 'a03-r11', 'a03-r12', 'a03-r13', 'a03-r9', 'a03-r15']

export default function Home() {
  const [products, setProducts] = useState<Product[]>([])
  const [artists, setArtists] = useState<Artist[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let alive = true
    Promise.all([getProducts(), getArtists()])
      .then(([productList, artistList]) => {
        if (!alive) return
        setProducts(productList)
        setArtists(artistList)
      })
      .catch((reason: unknown) => {
        if (!alive) return
        setError(reason instanceof Error ? reason.message : '暂时没有取到作品')
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [reloadKey])

  const artistById = useMemo(() => new Map(artists.map((artist) => [artist.artist_id, artist.name])), [artists])
  const strip = useMemo(() => {
    const byId = new Map(products.map((product) => [product.product_id, product]))
    const featured = FEATURED_IDS.map((id) => byId.get(id)).filter(
      (product): product is Product => Boolean(product) && product!.availability === 'available',
    )
    if (featured.length === FEATURED_IDS.length) return featured
    return products
      .filter((product) => product.availability === 'available' && product.price_fen !== null)
      .slice(0, 6)
  }, [products])

  return (
    <div>
      {/* 首屏：让 logo 用气泡说话 + 浮雕水印 */}
      <section className="relative overflow-hidden border-b border-line">
        <img
          src="/brand/tagsoul-mark.png"
          alt=""
          aria-hidden="true"
          className="carved-mark pointer-events-none absolute -right-24 top-[-40px] w-[560px] md:-right-10 md:top-[-70px] md:w-[900px]"
        />
        <Container className="relative grid gap-12 py-16 md:grid-cols-12 md:gap-8 md:py-28">
          <div className="md:col-span-8">
            <p className="mono text-[11px] tracking-[0.2em] text-muted" data-reveal>
              TAGSOUL — 手作与日常的选物
            </p>

            <h1
              className="mt-8 max-w-[12em] font-serif text-[32px] leading-[1.12] tracking-[-0.01em] sm:text-[44px] md:text-[48px] lg:text-[64px] xl:text-[72px]"
              data-reveal
              style={{ transitionDelay: '60ms' }}
            >
              <span className="mask-line">
                <span>说不清的喜欢，</span>
              </span>
              <span className="mask-line">
                <span>交给小鬼</span>
              </span>
            </h1>

            <div className="mt-8 flex items-start gap-3 sm:gap-4" data-reveal style={{ transitionDelay: '120ms' }}>
              <img
                src="/brand/tagsoul-mark.png"
                alt="小鬼"
                className="brand-mark h-12 w-auto shrink-0 sm:h-16"
              />
              <div className="speech-bubble min-w-0 max-w-[32rem] flex-1 px-4 py-3.5 sm:px-6 sm:py-5">
                <p className="mono text-[11px] tracking-[0.16em] text-muted">小鬼 / GHOST</p>
                <p className="mt-2 font-serif text-[14px] leading-7 text-ink-soft sm:text-[15px]">
                  我是小鬼，心标的灵感向导
                </p>
                <p className="font-serif text-[14px] leading-7 text-ink-soft sm:text-[15px]">
                  说个预算和场合，我挑几件，不想说，直接逛也行
                </p>
              </div>
            </div>

            <p
              className="mt-3 max-w-[34em] font-serif text-[13px] leading-7 text-muted"
              data-reveal
              style={{ transitionDelay: '140ms' }}
            >
              喜欢常藏在一件起球的外套、一个没拆的快递里。你说一句，我收成几件
            </p>

            <div className="mt-12 flex flex-wrap items-center gap-8" data-reveal style={{ transitionDelay: '220ms' }}>
              <Link
                to="/advisor"
                className="group inline-flex items-baseline gap-3 border-b border-ink pb-1 text-[13px] tracking-[0.06em]"
              >
                让小鬼帮我挑
                <span className="text-accent transition-transform duration-500 group-hover:translate-x-1">↗</span>
              </Link>
              <Link to="/catalog" className="text-[13px] text-muted transition-colors hover:text-ink">
                先逛作品
              </Link>
            </div>
            <p className="mono mt-6 text-[11px] leading-6 tracking-[0.12em] text-muted">
              说一句预算和场合，我挑几件，不合适就换个方向
            </p>
          </div>

          <aside className="md:col-span-4 md:border-l md:border-line md:pl-8">
            {[
              { k: 'OBJECTS', v: String(products.length).padStart(3, '0'), note: '在售手作' },
              { k: 'MAKERS', v: String(artists.length).padStart(3, '0'), note: '独立作者' },
              { k: 'SHIPPING', v: '待定', note: '下单后确认' },
              { k: 'EST.', v: '2026', note: '上海' },
            ].map((row, index) => (
              <div
                key={row.k}
                className="flex items-end justify-between border-b border-line py-5 first:pt-0"
                data-reveal
                style={{ transitionDelay: `${120 + index * 70}ms` }}
              >
                <div>
                  <p className="mono text-[11px] tracking-[0.18em] text-muted">{row.k}</p>
                  <p className="mt-1 text-[11px] text-muted">{row.note}</p>
                </div>
                <p className="mono text-[24px] leading-none">{row.v}</p>
              </div>
            ))}
          </aside>
        </Container>
      </section>

      {/* 作品：大间距，不用卡片边框 */}
      <section className="border-b border-line">
        <Container className="py-14 md:py-20">
          <div className="flex items-baseline justify-between" data-reveal>
            <p className="mono text-[11px] tracking-[0.2em] text-muted">SELECTED / 001 — 006</p>
            <Link to="/catalog" className="text-[12px] text-muted transition-colors hover:text-ink">
              全部作品 →
            </Link>
          </div>

          {loading ? <Loading /> : null}
          {error ? (
            <ErrorState
              message={error}
              onRetry={() => {
                setLoading(true)
                setError(null)
                setReloadKey((k) => k + 1)
              }}
            />
          ) : null}

          {!loading && !error ? (
            <div className="mt-12 grid grid-cols-2 gap-x-8 gap-y-12 md:mt-16 md:grid-cols-3 md:gap-x-12 md:gap-y-16">
              {strip.map((product, index) => (
                <Link
                  key={product.product_id}
                  to={`/product/${product.product_id}`}
                  className="group block"
                  data-reveal
                  style={{ transitionDelay: `${(index % 3) * 80}ms` }}
                >
                  <div className="overflow-hidden bg-paper-deep">
                    <ProductImage
                      src={product.image_url}
                      alt={product.title}
                      className="aspect-[4/5] w-full transition-transform duration-[1400ms] ease-out group-hover:scale-[1.03]"
                    />
                  </div>
                  <div className="mt-5 flex items-baseline justify-between gap-4 border-t border-line pt-3">
                    <h3 className="truncate text-[16px] transition-colors group-hover:text-accent">{product.title}</h3>
                    <Price fen={product.price_fen} className="shrink-0 text-[13px] text-muted" />
                  </div>
                  <p className="mt-1 text-[12px] text-muted">{artistById.get(product.artist_id)}</p>
                </Link>
              ))}
            </div>
          ) : null}
        </Container>
      </section>

      {/* 主张：大留白里放一句 */}
      <section className="border-b border-line">
        <Container className="py-20 md:py-36">
          <p className="mono text-[11px] tracking-[0.2em] text-accent" data-reveal>
            / 02
          </p>
          <h2
            className="mt-8 max-w-[12em] text-[34px] leading-[1.14] tracking-[-0.01em] md:text-[64px] md:leading-[1.06]"
            data-reveal
            style={{ transitionDelay: '80ms' }}
          >
            <span className="mask-line">
              <span>好看之外，</span>
            </span>
            <span className="mask-line">
              <span>我们更在意来处</span>
            </span>
          </h2>
          <div className="mt-12 grid gap-8 md:grid-cols-12" data-reveal style={{ transitionDelay: '160ms' }}>
            <p className="max-w-[26em] text-[14px] leading-8 text-ink-soft md:col-span-6">
              这里的东西大多只有一件。做得慢，量也小。谁做的、用什么做的、在哪儿做的，都写在页面里
            </p>
            <p className="max-w-[26em] text-[14px] leading-8 text-muted md:col-span-6">
              流行太快，我们追不上，也不想追。能做的只是把东西放到合适的人手里，所以你看到的每一件，都可以先问一句「为什么是它」
            </p>
          </div>
        </Container>
      </section>

      {/* 三步：编号行，不用卡片 */}
      <section className="border-b border-line">
        <Container className="pb-10 pt-16 md:pb-16 md:pt-24">
          {STEPS.map((step, index) => (
            <div
              key={step.title}
              className="grid gap-4 border-t border-line py-8 md:grid-cols-12 md:gap-8 md:py-10"
              data-reveal
              style={{ transitionDelay: `${index * 80}ms` }}
            >
              <p className="mono text-[11px] tracking-[0.18em] text-muted md:col-span-2">0{index + 1}</p>
              <h3 className="text-[20px] leading-snug md:col-span-4 md:text-[24px]">{step.title}</h3>
              <p className="text-[14px] leading-7 text-muted md:col-span-6">{step.body}</p>
            </div>
          ))}
        </Container>
      </section>

      {/* 作者索引 */}
      <section className="border-b border-line">
        <Container className="py-16 md:py-20">
          <div className="flex items-baseline justify-between" data-reveal>
            <p className="mono text-[11px] tracking-[0.2em] text-muted">MAKERS / 012</p>
            <p className="text-[12px] text-muted">按姓名排列</p>
          </div>

          <div className="mt-8 grid gap-x-12 md:grid-cols-2">
            {artists.map((artist, index) => (
              <Link
                key={artist.artist_id}
                to={`/artist/${artist.artist_id}`}
                className="group flex items-baseline gap-4 border-t border-line py-4 transition-colors hover:text-accent"
                data-reveal
                style={{ transitionDelay: `${(index % 6) * 40}ms` }}
              >
                <span className="mono text-[11px] text-muted">{String(index + 1).padStart(2, '0')}</span>
                <span className="text-[15px]">{artist.name}</span>
                <span className="ml-auto text-[12px] text-muted opacity-0 transition-opacity group-hover:opacity-100">
                  ↗
                </span>
              </Link>
            ))}
          </div>
        </Container>
      </section>

      {/* 收尾 */}
      <section>
        <Container className="flex flex-col items-start justify-between gap-10 py-20 md:flex-row md:items-end md:py-28">
          <h2
            className="max-w-[11em] text-[38px] leading-[1.06] tracking-[-0.01em] md:text-[72px] md:leading-[1]"
            data-reveal
          >
            <span className="mask-line">
              <span>跟它说两句，</span>
            </span>
            <span className="mask-line">
              <span>它会记得</span>
            </span>
          </h2>
          <div className="flex flex-wrap items-center gap-8" data-reveal style={{ transitionDelay: '120ms' }}>
            <Link
              to="/advisor"
              className="group inline-flex items-baseline gap-3 border-b border-ink pb-1 text-[13px] tracking-[0.06em]"
            >
              开始对话
              <span className="text-accent transition-transform duration-500 group-hover:translate-x-1">↗</span>
            </Link>
            <Link to="/catalog" className="text-[13px] text-muted transition-colors hover:text-ink">
              先看作品
            </Link>
          </div>
        </Container>
      </section>
    </div>
  )
}
