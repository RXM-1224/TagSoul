import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { Artist, Product } from '../types/api.ts'
import { categoryLabel } from '../types/api.ts'
import { getArtist, getProducts } from '../api/client.ts'
import { ProductCard } from '../components/ProductCard.tsx'
import { formatDimensions } from '../lib/format.ts'
import { Price } from '../components/Price.tsx'
import { Container, ErrorState, Loading, ProductImage } from '../components/ui.tsx'

export default function ProductDetail() {
  const { id } = useParams<{ id: string }>()
  const [product, setProduct] = useState<Product | null>(null)
  const [artist, setArtist] = useState<Artist | null>(null)
  const [related, setRelated] = useState<Product[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (!id) return
    let alive = true
    getProducts()
      .then(async (all) => {
        const found = all.find((item) => item.product_id === id)
        if (!found) throw new Error('这件好像已经不在店里了')
        const detail = await getArtist(found.artist_id)
        if (!alive) return
        setProduct(found)
        setArtist(detail)
        setRelated(
          all.filter((item) => item.artist_id === found.artist_id && item.product_id !== found.product_id).slice(0, 4),
        )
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
  }, [id, reloadKey])

  if (loading) {
    return (
      <Container>
        <Loading label="正在取来…" />
      </Container>
    )
  }

  if (error || !product) {
    return (
      <Container>
        <ErrorState
          message={error ?? '这件好像已经不在店里了'}
          onRetry={() => {
            setLoading(true)
            setError(null)
            setReloadKey((k) => k + 1)
          }}
        />
      </Container>
    )
  }

  const size = formatDimensions(product.dimensions_cm)
  const tags = Array.from(
    new Set([...product.colors, ...product.materials, ...product.styles, ...product.shapes, ...product.finishes]),
  )
  const buyable = product.availability === 'available' && product.price_fen !== null

  return (
    <Container className="pt-6 md:pt-10">
      <div className="mono flex items-center gap-3 text-[11px] tracking-[0.14em] text-muted">
        <Link to="/catalog" className="transition-colors hover:text-ink">
          OBJECTS
        </Link>
        <span>/</span>
        <span className="text-ink-soft">{product.product_id.toUpperCase()}</span>
      </div>

      <div className="mt-8 grid gap-10 md:grid-cols-12 md:gap-12">
        <figure className="md:col-span-7">
          <div className="overflow-hidden bg-paper-deep">
            <ProductImage src={product.image_url} alt={product.title} className="aspect-[4/5] w-full" />
          </div>
          <figcaption className="mono mt-3 flex items-center justify-between text-[11px] tracking-[0.12em] text-muted">
            <span>{product.product_id.toUpperCase()}</span>
            <span>实物拍摄，尺寸以记录为准</span>
          </figcaption>
        </figure>

        <div className="md:col-span-5">
          <div className="flex items-baseline justify-between border-b border-line pb-3">
            <span className="mono text-[11px] tracking-[0.14em] text-muted">{categoryLabel(product.category)}</span>
            <span className="mono text-[11px] tracking-[0.12em] text-accent">
              {product.availability === 'available' ? '在售' : product.availability === 'sold_out' ? '已售出' : '待确认'}
            </span>
          </div>

          <h1 className="mt-8 text-[34px] leading-[1.12] tracking-[-0.01em] md:text-[44px]">{product.title}</h1>

          <p className="mt-5 text-[22px]">
            <Price fen={product.price_fen} />
          </p>

          <p className="mt-7 max-w-[26em] text-[14px] leading-8 text-ink-soft">{product.description}</p>

          <dl className="mt-8 text-[12px]">
            {[
              { label: 'SIZE', value: size ?? '未记录' },
              { label: 'WEAR', value: product.wearing_type ?? '未记录' },
              {
                label: 'MAKER',
                value: artist ? (
                  <Link to={`/artist/${artist.artist_id}`} className="border-b border-line pb-0.5 hover:border-ink">
                    {artist.name}
                  </Link>
                ) : (
                  '—'
                ),
              },
            ].map((row) => (
              <div key={row.label} className="flex items-baseline gap-6 border-t border-line py-3">
                <dt className="mono w-12 shrink-0 text-[11px] tracking-[0.12em] text-muted">{row.label}</dt>
                <dd className="text-ink-soft">{row.value}</dd>
              </div>
            ))}
          </dl>

          {tags.length > 0 ? (
            <p className="mt-4 flex flex-wrap gap-x-3 gap-y-1 text-[12px] text-muted">
              {tags.slice(0, 8).map((tag) => (
                <span key={tag}>{tag}</span>
              ))}
            </p>
          ) : null}

          {product.care_instructions ? (
            <p className="mt-6 border-t border-line pt-4 text-[11px] leading-6 text-muted">{product.care_instructions}</p>
          ) : null}

          <div className="mt-8 flex flex-wrap items-center gap-6">
            {buyable ? (
              <Link to={`/checkout?product=${product.product_id}`} className="btn-ink">
                带它回去 ↗
              </Link>
            ) : (
              <span className="border border-line px-5 py-3 text-[11px] tracking-[0.1em] text-muted">
                暂时不能带走
              </span>
            )}
            <Link to="/advisor" className="border-b border-line pb-1 text-[12px] text-muted hover:border-ink hover:text-ink">
              问小鬼
            </Link>
          </div>

          <p className="mt-4 max-w-[26em] text-[11px] leading-6 text-muted">
            {buyable
              ? '单件手作。下单后我们先跟你确认成色，再寄'
              : product.availability !== 'available'
                ? '这件已经被人带走了，或者库存还没确认'
                : '还没定价。可以先进店问一句'}
          </p>
        </div>
      </div>

      {related.length > 0 ? (
        <section className="mt-20 border-t border-line pt-10">
          <div className="flex items-baseline justify-between">
            <h2 className="text-[20px]">同一个作者</h2>
            <Link to={`/artist/${product.artist_id}`} className="mono text-[11px] tracking-[0.12em] text-muted hover:text-ink">
              ALL →
            </Link>
          </div>
          <div className="mt-8 grid grid-cols-2 gap-x-6 gap-y-12 md:grid-cols-4 md:gap-x-8">
            {related.map((item) => (
              <ProductCard key={item.product_id} product={item} />
            ))}
          </div>
        </section>
      ) : null}
    </Container>
  )
}
