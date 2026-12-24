// 数字/金额/增长率格式化工具
export function fmtNum(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '0'
  return Number(n).toLocaleString('zh-CN')
}

export function fmtMoney(n) {
  const v = Number(n || 0)
  const abs = Math.abs(v)
  if (abs >= 1e8) return (v / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (v / 1e4).toFixed(1) + '万'
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

export function fmtMoneyFull(n) {
  return '¥' + Number(n || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

export function fmtGmv(n) {
  const v = Number(n || 0)
  const abs = Math.abs(v)
  if (abs >= 1e8) return (v / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (v / 1e4).toFixed(1) + '万'
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

export function fmtPct(n) {
  if (n === null || n === undefined) return '—'
  return Number(n).toFixed(2) + '%'
}

export function fmtGrowth(n) {
  if (n === null || n === undefined) return '—'
  const v = Number(n)
  return (v > 0 ? '+' : '') + v.toFixed(1) + '%'
}

export function growthClass(n) {
  if (n === null || n === undefined || Number(n) === 0) return 'flat'
  return Number(n) > 0 ? 'up' : 'down'
}

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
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
