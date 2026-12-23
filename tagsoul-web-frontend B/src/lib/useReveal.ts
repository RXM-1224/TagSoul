import { useEffect } from 'react'

/**
 * 全站的滚动渐入：任何带 data-reveal 的元素进入视口后加 is-visible。
 *
 * 之前只有首页自己观察，其它页面进来是"硬切"的，和参考站点那种
 * 一层层浮上来的感觉差很远。这里挂到 Layout 上，按路由重扫。
 */
export function useReveal(key: string) {
  useEffect(() => {
    if (typeof window === 'undefined') return
    const observed = new WeakSet<Element>()
    let observer: IntersectionObserver | null = null

    const ensureObserver = () => {
      if (observer) return observer
      if (!('IntersectionObserver' in window)) return null
      observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return
            entry.target.classList.add('is-visible')
            observer?.unobserve(entry.target)
          })
        },
        { rootMargin: '0px 0px -8% 0px', threshold: 0.08 },
      )
      return observer
    }

    const scan = () => {
      const nodes = Array.from(document.querySelectorAll<HTMLElement>('[data-reveal]'))
      const io = ensureObserver()
      if (!io) {
        nodes.forEach((node) => node.classList.add('is-visible'))
        return
      }
      nodes.forEach((node) => {
        if (observed.has(node)) return
        observed.add(node)
        io.observe(node)
      })
    }

    scan()
    // 列表是接口回来的，节点后到；除了定时补扫，再盯住 DOM 变化，
    // 否则晚到的卡片会一直停在 opacity:0。
    let debounce = 0
    const mutation = new MutationObserver(() => {
      window.clearTimeout(debounce)
      debounce = window.setTimeout(scan, 120)
    })
    mutation.observe(document.body, { childList: true, subtree: true })

    // 兜底：3 秒内凡是已经进入视口却还没出现的，直接放出来
    const safety = window.setTimeout(() => {
      document.querySelectorAll<HTMLElement>('[data-reveal]:not(.is-visible)').forEach((node) => {
        const rect = node.getBoundingClientRect()
        if (rect.top < window.innerHeight && rect.bottom > 0) node.classList.add('is-visible')
      })
    }, 3000)

    return () => {
      window.clearTimeout(debounce)
      window.clearTimeout(safety)
      mutation.disconnect()
      observer?.disconnect()
      observer = null
    }
  }, [key])
}

/**
 * 往下滚时收起导航，往上滚立刻放出来。
 * 参考站点几乎都是这个处理：内容优先，导航随叫随到。
 */
export function useHeaderHide(threshold = 96) {
  useEffect(() => {
    if (typeof window === 'undefined') return
    const header = document.querySelector<HTMLElement>('[data-site-header]')
    if (!header) return
    let last = window.scrollY
    let frame = 0

    const onScroll = () => {
      if (frame) return
      frame = window.requestAnimationFrame(() => {
        frame = 0
        const y = window.scrollY
        const goingDown = y > last
        header.dataset.hidden = y > threshold && goingDown ? 'true' : 'false'
        header.dataset.scrolled = y > 8 ? 'true' : 'false'
        last = y
      })
    }

    window.addEventListener('scroll', onScroll, { passive: true })
    onScroll()
    return () => {
      window.removeEventListener('scroll', onScroll)
      if (frame) window.cancelAnimationFrame(frame)
    }
  }, [threshold])
}
