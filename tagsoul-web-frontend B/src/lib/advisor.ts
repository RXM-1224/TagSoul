import type { AdvisorAction, AdvisorItem, AdvisorOption, Scene } from '../types/api.ts'

type RawOption = string | {
  action?: unknown
  label?: unknown
  mode?: unknown
  product_id?: unknown
}

const ACTIONS: AdvisorAction[] = ['message', 'select', 'remove', 'explore', 'switch_mode', 'reset']
const FEEDBACK_LABELS = ['喜欢这个材质', '想再看这位作者']

function isAction(value: unknown): value is AdvisorAction {
  return typeof value === 'string' && ACTIONS.includes(value as AdvisorAction)
}

/**
 * 0.5.x 的 options 是字符串数组，旧前端按 {label, action} 对象读，导致四个空按钮。
 * 这里同时兼容字符串和对象；网络响应与会话恢复都走这一层。
 */
export function normalizeAdvisorOptions(raw: unknown, items: AdvisorItem[] = []): AdvisorOption[] {
  if (!Array.isArray(raw)) return []

  const exploreCard = items.find((item) => item.kind === 'explore')
  const options: AdvisorOption[] = []

  for (const entry of raw as RawOption[]) {
    if (typeof entry === 'string') {
      const label = entry.trim()
      if (!label) continue
      const feedback = FEEDBACK_LABELS.includes(label)
      if (feedback && !exploreCard) continue
      options.push({
        action: 'message',
        label,
        ...(feedback && exploreCard ? { product_id: exploreCard.product_id } : {}),
      })
      continue
    }

    if (!entry || typeof entry !== 'object') continue
    const label = typeof entry.label === 'string' ? entry.label.trim() : ''
    if (!label || !isAction(entry.action)) continue

    const option: AdvisorOption = { action: entry.action, label }
    if (entry.mode === 'room' || entry.mode === 'outfit') option.mode = entry.mode as Scene
    if (typeof entry.product_id === 'string' && entry.product_id) option.product_id = entry.product_id
    options.push(option)
  }

  return options
}
