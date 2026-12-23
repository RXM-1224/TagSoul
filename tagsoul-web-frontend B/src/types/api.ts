// 与 A 的 FastAPI / C 的目录接口共用的契约。
// 字段形状以 TagSoul_AB_handoff 里的 data/examples 与 tagsoul_catalog/api.py 为准。

export type Scene = 'room' | 'outfit'
export type Availability = 'available' | 'sold_out' | 'unknown'
export type AdvisorStatus = 'ok' | 'clarify' | 'waiting_human' | 'retryable_error'
export type AdvisorAction =
  | 'message'
  | 'select'
  | 'remove'
  | 'explore'
  | 'switch_mode'
  | 'reset'
export type ItemKind = 'recommendation' | 'explore'

/** 尺寸按厘米记录，键名由目录给出：width / height / diameter / chain_length … */
export type Dimensions = Record<string, number>

export interface Product {
  product_id: string
  artist_id: string
  title: string
  category: string
  availability: Availability
  description: string
  scenes: Scene[]
  colors: string[]
  materials: string[]
  shapes: string[]
  styles: string[]
  finishes: string[]
  dimensions_cm: Dimensions
  /** 目录里可能存在「可售但未标价」的作品，此时为 null，不进入购买推荐。 */
  price_fen: number | null
  image_url: string
  wearing_type: string | null
  care_instructions: string | null
}

export interface Artist {
  artist_id: string
  name: string
  bio: string
  creative_styles: string[]
  image_url: string
}

export interface ArtistDetail extends Artist {
  product_ids: string[]
}

/** A 只回传已确认的字段，所以全部可选。 */
export interface Profile {
  scene?: Scene
  budget_max_fen?: number | null
  categories?: string[]
  excluded_categories?: string[]
  excluded_wearing_types?: string[]
  required_wearing_types?: string[]
  excluded_materials?: string[]
  max_width_cm?: number | null
  max_dimensions_cm?: Dimensions | null
  styles?: string[]
  colors?: string[]
  materials?: string[]
  shapes?: string[]
  finishes?: string[]
}

export interface Plan {
  selected_ids: string[]
  remaining_budget_fen: number | null
}

export interface AdvisorItem {
  product_id: string
  artist_id: string
  artist_name: string
  title: string
  price_fen: number | null
  availability: Availability
  care_instructions: string | null
  dimensions_cm: Dimensions
  kind: ItemKind
  image_url: string
  reason: string
}

export interface AdvisorOption {
  action: AdvisorAction
  label: string
  mode?: Scene
  product_id?: string
}

export interface AdvisorRequest {
  session_id: string | null
  request_id: string
  action: AdvisorAction
  message?: string
  product_id?: string
  mode?: Scene
}

export interface AdvisorHistoryEntry {
  role: 'user' | 'advisor' | 'staff'
  text: string
  items?: AdvisorItem[]
  options?: AdvisorOption[]
  status?: AdvisorStatus
}

export interface AdvisorResponse {
  session_id: string
  request_id: string
  status: AdvisorStatus
  mode: Scene | null
  step: string
  reply: string
  profile: Profile
  plan: Plan
  items: AdvisorItem[]
  options: AdvisorOption[]
  /** 0.5.x 增补字段：code 说明这一轮具体做了什么，group 是会话实际所在组。 */
  code?: string
  group?: string
  reply_by?: string
  program_intercepted?: boolean
  human_intercepted?: boolean
  handoff_queued?: boolean
  handoff_id?: string
  /** 0.5.4 起返回的逐轮历史；旧会话可能没有 user 条目。 */
  history?: AdvisorHistoryEntry[]
}

export interface Capabilities {
  app_version?: string
  catalog_version?: string
  policy_version?: string
  model?: string
  ranker?: string
  default_group?: string
  groups?: string[]
  image_support?: boolean
  status?: string
}

/** A 的店员队列工单（0.5.2）。 */
export interface Handoff {
  handoff_id: string
  session_id: string
  visitor_id?: string
  mode: Scene | null
  group?: string
  request_id?: string
  /** 顾客原话 */
  question: string
  topics: string[]
  product_id: string | null
  verified_facts: { fact: string; value: unknown }[]
  pending_items: string[]
  status: string
  created_at: string
  answered_at: string | null
  staff_message: string | null
  staff_alias: string | null
  reply: string | null
}

export const EMPTY_PROFILE: Profile = {}

/** 目录里的 category 是英文枚举，页面上按这张表显示。 */
export const CATEGORY_LABELS: Record<string, string> = {
  brooch: '胸针',
  brooch_necklace: '胸针 / 项链',
  charm: '挂饰',
  clock: '时钟',
  decorative_art: '装饰艺术',
  earring: '耳饰',
  home_fragrance: '家居香氛',
  jewelry: '首饰',
  necklace: '项链',
  ornament: '摆件',
  print: '版画',
  ring: '戒指',
  vessel: '花器',
  zine: '独立出版物',
}

export const SCENE_LABELS: Record<Scene, string> = { room: '房间', outfit: '穿搭' }

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? category
}
