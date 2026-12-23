import { formatPrice } from '../lib/format.ts'

/** 价格只从目录/方案取整数分；未知价统一显示「待确认」，不显示 ¥0。 */
export function Price({ fen, className = '' }: { fen: number | null | undefined; className?: string }) {
  return <span className={`num ${className}`}>{formatPrice(fen)}</span>
}
