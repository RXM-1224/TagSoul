import { useState } from 'react'
import type { ReactNode } from 'react'
import type { Availability } from '../types/api.ts'

const AVAILABILITY_TEXT: Record<Availability, string> = {
  available: '在售',
  sold_out: '已售出',
  unknown: '待确认',
}

const AVAILABILITY_DOT: Record<Availability, string> = {
  available: 'bg-sage',
  sold_out: 'bg-muted',
  unknown: 'bg-butter',
}

/** 库存只留一个小圆点加一行小字，不和作品抢注意力。 */
export function AvailabilityBadge({ availability }: { availability: Availability }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] tracking-[0.12em] text-muted">
      <span className={`h-1 w-1 rounded-full ${AVAILABILITY_DOT[availability]}`} />
      {AVAILABILITY_TEXT[availability]}
    </span>
  )
}

export function Tag({ children }: { children: ReactNode }) {
  return (
    <span className="rounded-full bg-paper-deep/70 px-2.5 py-1 text-[11px] tracking-[0.08em] text-ink-soft">
      {children}
    </span>
  )
}

export function Container({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`mx-auto w-full max-w-[1180px] px-6 md:px-8 ${className}`}>{children}</div>
}

export function PageTitle({ eyebrow, title, lead }: { eyebrow?: string; title: string; lead?: string }) {
  return (
    <header className="pb-8 pt-12 md:pt-16">
      {eyebrow ? <p className="label">{eyebrow}</p> : null}
      <h1 className="mt-4 max-w-3xl text-[30px] leading-[1.32] md:text-[40px] md:leading-[1.26]">{title}</h1>
      {lead ? <p className="mt-5 max-w-[32em] text-[13px] leading-8 text-muted">{lead}</p> : null}
      <div className="mt-8 h-px w-full bg-line" />
    </header>
  )
}

export function Loading({ label = '正在取来…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-20">
      <span className="h-px w-6 bg-line" />
      <p className="label">{label}</p>
      <span className="h-px w-6 bg-line" />
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="py-20 text-center">
      <p className="text-[13px] text-muted">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-5 rounded-full border border-line px-5 py-2 text-[12px] tracking-[0.1em] transition-colors hover:border-ink"
        >
          再试一次
        </button>
      ) : null}
    </div>
  )
}

export function EmptyState({ message }: { message: string }) {
  return <p className="py-20 text-center text-[13px] leading-7 text-muted">{message}</p>
}

// 图片缺失时不留破图，用纸色占位。
export function ProductImage({
  src,
  alt,
  className = '',
  arch = false,
}: {
  src: string
  alt: string
  className?: string
  arch?: boolean
}) {
  const [failed, setFailed] = useState(false)
  if (!src || failed) {
    return (
      <div
        className={`flex items-center justify-center bg-paper-deep text-[11px] tracking-[0.14em] text-muted ${
          arch ? 'arch' : ''
        } ${className}`}
      >
        图片待补
      </div>
    )
  }
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`object-cover ${arch ? 'arch' : ''} ${className}`}
    />
  )
}
