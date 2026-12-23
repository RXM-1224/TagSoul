import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { ArtistDetail, Product } from '../types/api.ts'
import { getArtist, getProducts } from '../api/client.ts'
import { ProductCard } from '../components/ProductCard.tsx'
import { Container, ErrorState, Loading, ProductImage } from '../components/ui.tsx'

export default function Artist() {
  const { id } = useParams<{ id: string }>()
  const [artist, setArtist] = useState<ArtistDetail | null>(null)
  const [works, setWorks] = useState<Product[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (!id) return
    let alive = true
    Promise.all([getArtist(id), getProducts()])
      .then(([detail, all]) => {
        if (!alive) return
        setArtist(detail)
        setWorks(all.filter((product) => detail.product_ids.includes(product.product_id)))
      })
      .catch((reason: unknown) => {
        if (alive) setError(reason instanceof Error ? reason.message : '作者加载失败')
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

  if (error || !artist) {
    return (
      <Container>
        <ErrorState
          message={error ?? '没有这位作者'}
          onRetry={() => {
            setLoading(true)
            setError(null)
            setReloadKey((k) => k + 1)
          }}
        />
      </Container>
    )
  }

  return (
    <Container>
      <div className="mono flex items-center gap-3 py-8 text-[11px] tracking-[0.14em] text-muted">
        <Link to="/catalog" className="transition-colors hover:text-ink">
          OBJECTS
        </Link>
        <span>/</span>
        <span className="text-ink-soft">{artist.artist_id.toUpperCase()}</span>
      </div>

      <header className="grid gap-10 border-t border-line pt-10 md:grid-cols-12 md:gap-12">
        <div className="md:col-span-5">
          <p className="mono text-[11px] tracking-[0.18em] text-muted">MAKER / 作者</p>
          <h1 className="mt-6 text-[36px] leading-[1.1] tracking-[-0.01em] md:text-[54px]">{artist.name}</h1>
          <div className="mt-8 h-24 w-24 overflow-hidden bg-paper-deep">
            <ProductImage src={artist.image_url} alt={artist.name} className="h-full w-full" />
          </div>
        </div>

        <div className="md:col-span-7">
          <p className="max-w-[30em] text-[14px] leading-8 text-ink-soft">{artist.bio}</p>
          <p className="mt-6 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-muted">
            {artist.creative_styles.map((style) => (
              <span key={style}>{style}</span>
            ))}
          </p>
          <p className="mono mt-8 border-t border-line pt-3 text-[11px] tracking-[0.12em] text-muted">
            {String(works.length).padStart(2, '0')} OBJECTS
          </p>
        </div>
      </header>

      <section className="mt-16 border-t border-line pt-8">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[18px]">作品</h2>
          <p className="mono text-[11px] tracking-[0.12em] text-muted">ALL WORKS</p>
        </div>
        <div className="mt-8 grid grid-cols-2 gap-x-6 gap-y-12 pb-10 md:grid-cols-3 md:gap-x-8 lg:grid-cols-4">
          {works.map((product) => (
            <ProductCard key={product.product_id} product={product} />
          ))}
        </div>
      </section>
    </Container>
  )
}
