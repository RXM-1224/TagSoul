import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Artist, Product } from '../types/api.ts'
import { categoryLabel } from '../types/api.ts'
import { getArtists, getProducts } from '../api/client.ts'
import { ProductCard } from '../components/ProductCard.tsx'
import { Container, EmptyState, ErrorState, Loading } from '../components/ui.tsx'

type AvailabilityFilter = 'all' | 'available' | 'sold_out' | 'unknown'

interface Filters {
  category: string
  color: string
  material: string
  style: string
  availability: AvailabilityFilter
  maxPriceYuan: 'all' | '100' | '200' | '500'
}

const INITIAL: Filters = {
  category: 'all',
  color: 'all',
  material: 'all',
  style: 'all',
  availability: 'all',
  maxPriceYuan: 'all',
}

function unique(values: string[]): string[] {
  return Array.from(new Set(values)).sort((a, b) => a.localeCompare(b, 'zh-CN'))
}

function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`border px-3 py-1.5 text-[11px] tracking-[0.1em] transition-colors ${
        active ? 'border-ink bg-ink text-paper' : 'border-line text-muted hover:border-ink hover:text-ink'
      }`}
    >
      {children}
    </button>
  )
}

export default function Catalog() {
  const [searchParams] = useSearchParams()
  const [products, setProducts] = useState<Product[]>([])
  const [artists, setArtists] = useState<Artist[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [filters, setFilters] = useState<Filters>(INITIAL)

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

  // 从详情页「看同类」过来时带上品类（放到下一个任务里，避免 effect 内同步渲染）
  useEffect(() => {
    const category = searchParams.get('category')
    if (!category) return
    const timer = window.setTimeout(() => {
      setFilters((prev) => (prev.category === category ? prev : { ...prev, category }))
    }, 0)
    return () => window.clearTimeout(timer)
  }, [searchParams])

  const artistById = useMemo(() => new Map(artists.map((artist) => [artist.artist_id, artist.name])), [artists])
  const categories = unique(products.map((product) => product.category))
  const colors = unique(products.flatMap((product) => product.colors))
  const materials = unique(products.flatMap((product) => product.materials))
  const styles = unique(products.flatMap((product) => product.styles))

  const filtered = products.filter((product) => {
    if (filters.category !== 'all' && product.category !== filters.category) return false
    if (filters.color !== 'all' && !product.colors.includes(filters.color)) return false
    if (filters.material !== 'all' && !product.materials.includes(filters.material)) return false
    if (filters.style !== 'all' && !product.styles.includes(filters.style)) return false
    if (filters.availability !== 'all' && product.availability !== filters.availability) return false
    if (filters.maxPriceYuan !== 'all') {
      if (product.price_fen === null) return false
      if (product.price_fen > Number(filters.maxPriceYuan) * 100) return false
    }
    return true
  })

  const grouped = useMemo(() => {
    const map = new Map<string, Product[]>()
    for (const product of filtered) {
      const list = map.get(product.category) ?? []
      list.push(product)
      map.set(product.category, list)
    }
    return Array.from(map.entries()).sort((a, b) => b[1].length - a[1].length)
  }, [filtered])

  const set = <K extends keyof Filters>(key: K, value: Filters[K]) => setFilters((prev) => ({ ...prev, [key]: value }))

  return (
    <Container>
      <header className="pb-8 pt-14 md:pt-20">
        <div className="grid gap-8 md:grid-cols-[1fr_auto] md:items-end">
          <div className="max-w-[32em]">
            <p className="mono text-[11px] tracking-[0.2em] text-muted">OBJECTS / 全部作品</p>
            <h1 className="mt-5 max-w-[12em] text-[30px] leading-[1.15] tracking-[-0.01em] text-balance md:text-[48px]">
              每一件，都只有一件
            </h1>
            <p className="mt-5 max-w-[32em] font-serif text-[14px] leading-7 text-muted">
              {products.length > 0
                ? `在售手作共 ${products.length} 件，来自 ${artists.length} 位作者。`
                : '这里是在售的全部手作。'}
              按品类和价格筛，也可以直接问小鬼
            </p>
          </div>
          <div className="flex flex-col items-start gap-4 md:items-end">
            <Link to="/advisor" className="btn-ink">
              让小鬼帮我挑 ↗
            </Link>
            <p className="mono text-[11px] tracking-[0.14em] text-muted">
              {String(filtered.length).padStart(2, '0')} / {String(products.length).padStart(2, '0')} ITEMS
            </p>
          </div>
        </div>
        <div className="mt-8 h-px w-full bg-line" />
      </header>

      {/* 筛选：一条贴顶的细栏 */}
      <div className="sticky top-[86px] z-20 -mx-6 border-b border-line bg-paper/92 px-6 py-4 backdrop-blur md:-mx-8 md:px-8">
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <span className="mono text-[11px] tracking-[0.1em] text-muted">库存</span>
            <div className="flex items-center gap-1.5">
              <Pill active={filters.availability === 'all'} onClick={() => set('availability', 'all')}>
                全部
              </Pill>
              <Pill active={filters.availability === 'available'} onClick={() => set('availability', 'available')}>
                在售
              </Pill>
              <Pill active={filters.availability === 'sold_out'} onClick={() => set('availability', 'sold_out')}>
                已售
              </Pill>
            </div>

            <span className="hidden h-4 w-px bg-line sm:block" />

            <span className="mono text-[11px] tracking-[0.1em] text-muted">预算</span>
            <div className="flex items-center gap-1.5">
              {(['all', '100', '200', '500'] as const).map((value) => (
                <Pill key={value} active={filters.maxPriceYuan === value} onClick={() => set('maxPriceYuan', value)}>
                  {value === 'all' ? '不限' : `¥${value}`}
                </Pill>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setFilters(INITIAL)}
              className="mono ml-auto text-[11px] tracking-[0.14em] text-muted hover:text-ink"
            >
              RESET
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <span className="mono text-[11px] tracking-[0.1em] text-muted">属性</span>
            <Select label="品类" value={filters.category} options={categories} render={categoryLabel} onChange={(v) => set('category', v)} />
            <Select label="颜色" value={filters.color} options={colors} onChange={(v) => set('color', v)} />
            <Select label="材质" value={filters.material} options={materials} onChange={(v) => set('material', v)} />
            <Select label="风格" value={filters.style} options={styles} onChange={(v) => set('style', v)} />
          </div>
        </div>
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
        filtered.length === 0 ? (
          <EmptyState message="这里暂时没有合适的。放宽一点条件，或者去问问小鬼。" />
        ) : (
          <div className="pb-8">
            {grouped.map(([category, items], index) => (
              <section key={category} className="pt-10">
                <div className="flex items-baseline justify-between border-t border-line pt-4">
                  <div className="flex items-baseline gap-4">
                    <span className="mono text-[11px] tracking-[0.14em] text-accent">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                    <h2 className="text-[20px]">{categoryLabel(category)}</h2>
                  </div>
                  <span className="mono text-[11px] tracking-[0.12em] text-muted">{items.length} PCS</span>
                </div>

                <div className="mt-7 grid grid-cols-2 gap-x-6 gap-y-12 md:grid-cols-3 md:gap-x-8 lg:grid-cols-4">
                  {items.map((product) => (
                    <ProductCard
                      key={product.product_id}
                      product={product}
                      artistName={artistById.get(product.artist_id)}
                    />
                  ))}
                </div>
              </section>
            ))}
          </div>
        )
      ) : null}
    </Container>
  )
}

function Select({
  label,
  value,
  options,
  onChange,
  render,
}: {
  label: string
  value: string
  options: string[]
  onChange: (value: string) => void
  render?: (value: string) => string
}) {
  return (
    <label className="flex items-baseline gap-2 border-b border-line pb-1">
      <span className="mono text-[11px] tracking-[0.1em] text-muted">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="field-select appearance-none bg-transparent pr-4 text-[12px] text-ink-soft outline-none"
      >
        <option value="all">不限</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {render ? render(option) : option}
          </option>
        ))}
      </select>
    </label>
  )
}
