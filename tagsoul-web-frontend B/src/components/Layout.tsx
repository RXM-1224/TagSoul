import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import { Container } from './ui.tsx'
import { useHeaderHide, useReveal } from '../lib/useReveal.ts'

const NAV = [
  { to: '/', zh: '首页', label: 'INDEX', end: true },
  { to: '/catalog', zh: '作品', label: 'OBJECTS', end: false },
  { to: '/advisor', zh: '和小鬼聊', label: 'GHOST', end: false },
]

const TICKER = [
  'HANDMADE IN SMALL BATCHES',
  '60 OBJECTS / 12 MAKERS',
  'SILVER · CLAY · PAPER',
  'TAG SOUL, TAG THE MOMENT',
  'SHANGHAI 11:00 — 20:00',
]

export default function Layout() {
  const location = useLocation()
  useReveal(location.pathname)
  useHeaderHide()

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])

  return (
    <div className="relative z-10 flex min-h-dvh flex-col overflow-x-clip">
      <header
        data-site-header
        className="site-header sticky top-0 z-30 border-b border-line bg-paper/80 backdrop-blur"
      >
        <div className="overflow-hidden border-b border-line py-1.5">
          <div className="ticker">
            {[0, 1].map((copy) => (
              <div key={copy} className="mono flex shrink-0 items-center gap-6 pr-6 text-[11px] tracking-[0.18em] text-muted">
                {TICKER.map((item) => (
                  <span key={item} className="flex items-center gap-6">
                    <span className="h-1 w-1 rounded-full bg-accent" />
                    {item}
                  </span>
                ))}
              </div>
            ))}
          </div>
        </div>

        <Container className="flex h-14 items-center justify-between md:h-16">
          <Link to="/" className="flex items-center gap-3">
            <img src="/brand/tagsoul-mark.png" alt="TagSoul" className="brand-mark h-9 w-auto md:h-11" />
            <span className="text-[14px] tracking-[0.3em]">心标</span>
            <span className="mono hidden text-[11px] tracking-[0.16em] text-muted sm:inline">TAGSOUL®</span>
          </Link>

          <nav className="flex items-center gap-5 md:gap-8">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `group flex shrink-0 items-baseline gap-2 whitespace-nowrap text-[12px] tracking-[0.1em] transition-colors ${
                    isActive ? 'text-ink' : 'text-muted hover:text-ink'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span className="mono hidden text-[8px] text-muted sm:inline">
                      0{NAV.findIndex((nav) => nav.to === item.to) + 1}
                    </span>
                    <span className={isActive ? 'border-b border-accent pb-0.5' : 'pb-0.5'}>{item.zh}</span>
                    <span className="mono hidden text-[8px] tracking-[0.16em] text-muted lg:inline">{item.label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </Container>
      </header>

      <main key={location.pathname} className="page-in flex-1">
        <Outlet />
      </main>

      <footer className="mt-16 border-t border-line">
        <Container className="grid gap-8 py-10 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <div className="flex items-center gap-3">
              <img src="/brand/tagsoul-mark.png" alt="TagSoul" className="brand-mark h-10 w-auto" />
              <p className="text-[13px] tracking-[0.24em]">心标 TagSoul</p>
            </div>
            <p className="mt-4 max-w-[22em] text-[12px] leading-7 text-muted">
              说不清的喜欢，最后都落到一件东西上。手作、旧物，和一点点不合时宜
            </p>
          </div>

          <div>
            <p className="label">Shop</p>
            <ul className="mt-3 space-y-2 text-[12px] text-muted">
              <li>
                <Link to="/catalog" className="transition-colors hover:text-ink">
                  全部作品
                </Link>
              </li>
              <li>
                <Link to="/advisor" className="transition-colors hover:text-ink">
                  和小鬼聊聊
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <p className="label">Info</p>
            <ul className="mt-3 space-y-2 text-[12px] text-muted">
              <li>小红书 @TagSoul心标</li>
              <li>营业 11:00 — 20:00</li>
              <li>
                <Link to="/staff" className="transition-colors hover:text-ink">
                  店员入口
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <p className="label">Index</p>
            <ul className="mt-3 space-y-2 text-[12px] text-muted">
              <li>60 objects</li>
              <li>12 makers</li>
              <li>EST. 2026</li>
            </ul>
          </div>
        </Container>

        <div className="overflow-hidden border-t border-line py-2">
          <div className="ticker">
            {[0, 1].map((copy) => (
              <div key={copy} className="mono flex shrink-0 items-center gap-8 pr-8 text-[11px] tracking-[0.2em] text-muted">
                {['TAGSOUL', 'TAG THE MOMENT', '心标', 'HANDMADE', '上海'].map((word) => (
                  <span key={word}>{word} ✦</span>
                ))}
              </div>
            ))}
          </div>
        </div>
      </footer>
    </div>
  )
}
