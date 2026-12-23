export function money(fen: number): string {
  const yuan = fen / 100
  return Number.isInteger(yuan) ? `¥${yuan}` : `¥${yuan.toFixed(2)}`
}

/** 未知价不要显示 ¥0 或 TBD；目录、顾问、方案、结算共用这一句。 */
export function formatPrice(fen: number | null | undefined): string {
  return fen == null ? '待确认' : money(fen)
}

const DIMENSION_LABELS: Record<string, string> = {
  width: '宽',
  height: '高',
  length: '长',
  diameter: '直径',
  thickness: '厚',
  chain_length: '链长',
  pendant_length: '吊坠长',
  pendant_width: '吊坠宽',
  pendant_thickness: '吊坠厚',
  extension_length: '延长链',
  artwork_width: '画芯宽',
  artwork_height: '画芯高',
}

/** 目录用厘米记录尺寸，键名不固定，按已知词表显示，未知键名原样保留。 */
export function formatDimensions(dimensions: Record<string, number>): string | null {
  const entries = Object.entries(dimensions)
  if (entries.length === 0) return null
  return entries.map(([key, value]) => `${DIMENSION_LABELS[key] ?? key} ${value}`).join(' × ') + ' cm'
}
