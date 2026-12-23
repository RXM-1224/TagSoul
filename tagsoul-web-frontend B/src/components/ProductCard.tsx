import { Link } from 'react-router-dom'
import type { Product } from '../types/api.ts'
import { Price } from './Price.tsx'
import { ProductImage } from './ui.tsx'

/** 编辑式条目：大图 + 一条细线 + 名称/作者/价格，不加卡片边框。 */
export function ProductCard({ product, artistName }: { product: Product; artistName?: string }) {
  return (
    <Link to={`/product/${product.product_id}`} className="group block">
      <div className="overflow-hidden bg-paper-deep">
        <ProductImage
          src={product.image_url}
          alt={product.title}
          className="aspect-[4/5] w-full transition-transform duration-[1400ms] ease-out group-hover:scale-[1.03]"
        />
      </div>

      <div className="mt-4 flex items-baseline justify-between gap-4 border-t border-line pt-3">
        <h3 className="truncate text-[16px] transition-colors group-hover:text-accent">{product.title}</h3>
        <Price fen={product.price_fen} className="shrink-0 text-[13px] text-muted" />
      </div>
      <div className="mt-1 flex items-baseline justify-between gap-3">
        {artistName ? <p className="truncate text-[12px] text-muted">{artistName}</p> : <span />}
        <p className="mono text-[11px] tracking-[0.1em] text-muted">
          {product.availability === 'available' ? '在售' : product.availability === 'sold_out' ? '已售' : '待确认'}
        </p>
      </div>
    </Link>
  )
}
