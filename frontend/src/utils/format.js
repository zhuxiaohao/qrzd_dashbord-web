// 数字/金额/增长率格式化工具
function toFiniteNum(n) {
  if (n == null || typeof n === 'boolean' || Array.isArray(n) || typeof n === 'symbol' || (typeof n === 'string' && !n.trim())) {
    return null
  }
  const v = Number(n)
  if (!Number.isFinite(v)) return null
  return v === 0 ? 0 : v
}

export function fmtNum(n) {
  const v = toFiniteNum(n)
  if (v === null) return '—'
  return (v === 0 ? 0 : v).toLocaleString('zh-CN')
}

export function fmtCompactNum(n) {
  const v = toFiniteNum(n)
  if (v === null) return '—'
  const abs = Math.abs(v)
  if (abs >= 1e8) return (v / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (v / 1e4).toFixed(1) + '万'
  const rounded = Math.round(v)
  return (rounded === 0 ? 0 : rounded).toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

export function fmtMoney(n) {
  return fmtCompactNum(n)
}

export function fmtMoneyFull(n) {
  const v = toFiniteNum(n)
  if (v === null) return '—'
  const rounded = Number(v.toFixed(2))
  return '¥' + (rounded === 0 ? 0 : rounded).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

export function fmtPct(n) {
  const v = toFiniteNum(n)
  if (v === null) return '—'
  const rounded = Number(v.toFixed(2))
  return (rounded === 0 ? 0 : rounded).toFixed(2) + '%'
}

export function fmtGrowth(n) {
  const v = toFiniteNum(n)
  if (v === null) return '—'
  const rounded = Number(v.toFixed(1))
  if (rounded === 0) return '0.0%'
  return (rounded > 0 ? '+' : '') + rounded.toFixed(1) + '%'
}

export function growthClass(n) {
  const v = toFiniteNum(n)
  if (v === null || Number(v.toFixed(1)) === 0) return 'flat'
  return v > 0 ? 'up' : 'down'
}

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// 严格日历日期校验：拒绝 2026-02-31 等正则可通过但日历不存在的日期
export function isValidDateStr(val) {
  const m = String(val || '').match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!m) return false
  const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3])
  const dt = new Date(y, mo - 1, d)
  return dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d
}

// 本地日期解析：把 YYYY-MM-DD 解析为本地时区零点，避免 new Date(str) 按 UTC 解析导致跨日偏移
export function parseLocalDate(val) {
  const m = String(val || '').match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  const d = new Date(val)
  return Number.isNaN(d.getTime()) ? new Date() : d
}

// 趋势 X 轴标签：同年份返回 MM-DD，跨年自动保留 YY-MM-DD；非 ISO 标签原样返回
export function formatTrendLabels(dates) {
  const list = Array.isArray(dates) ? dates : []
  if (!list.length) return []
  const isoRe = /^\d{4}-\d{2}/
  const isoDates = list.filter(d => isoRe.test(String(d || '')))
  if (!isoDates.length) return list.map(d => String(d ?? ''))
  const firstYear = String(isoDates[0]).slice(0, 4)
  const lastYear = String(isoDates[isoDates.length - 1]).slice(0, 4)
  const crossYear = firstYear !== lastYear
  return list.map(d => {
    const s = String(d ?? '')
    if (!isoRe.test(s)) return s
    return crossYear ? s.slice(2) : s.slice(5)
  })
}

// 省份名归一化为 ECharts 中国地图使用的简称（如 广东省 → 广东、内蒙古自治区 → 内蒙古）
export function normalizeProvince(name) {
  let n = name || ''
  const suffixes = ['壮族自治区', '回族自治区', '维吾尔自治区', '特别行政区', '自治区', '省', '市']
  for (const s of suffixes) {
    if (n.endsWith(s)) {
      n = n.slice(0, -s.length)
      break
    }
  }
  return n
}
