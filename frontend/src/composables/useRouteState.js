import { ref } from 'vue'

const routeView = ref('dashboard')
const routeQuery = ref({})

/** 解析 hash 字符串为视图 key 与查询参数对象（自动忽略空值） */
export function parseHash(rawHash = (typeof window !== 'undefined' ? window.location.hash : '')) {
  const cleaned = String(rawHash || '').replace(/^#\/?/, '')
  const qIdx = cleaned.indexOf('?')
  const view = (qIdx >= 0 ? cleaned.slice(0, qIdx) : cleaned).trim()
  const qs = qIdx >= 0 ? cleaned.slice(qIdx + 1) : ''
  const query = {}
  if (qs) {
    for (const [k, v] of new URLSearchParams(qs).entries()) {
      if (v !== '') query[k] = v
    }
  }
  return { view, query }
}

/** 构造带可选查询参数的规范 hash 字符串 */
export function buildHash(view, query = {}) {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== undefined && v !== null && String(v) !== '') sp.set(k, String(v))
  }
  const qs = sp.toString()
  return qs ? `#/${view}?${qs}` : `#/${view}`
}

/** 跳转至指定视图与查询参数 */
export function navigateTo(view, query = {}, { replace = false } = {}) {
  const nextHash = buildHash(view, query)
  routeView.value = view
  routeQuery.value = parseHash(nextHash).query
  if (typeof window === 'undefined') return
  if (replace) {
    window.history.replaceState(null, '', nextHash)
  } else if (window.location.hash !== nextHash) {
    window.location.hash = nextHash
  }
}

/** 仅更新当前视图查询参数，空值自动移除 */
export function patchQuery(partial = {}, { replace = true } = {}) {
  const next = { ...routeQuery.value }
  for (const [k, v] of Object.entries(partial)) {
    if (v === undefined || v === null || String(v) === '') delete next[k]
    else next[k] = String(v)
  }
  navigateTo(routeView.value, next, { replace })
}

/** 从当前 hash 同步视图与参数，并对视图 key 做权限校验 */
export function syncFromHash(allowedKeys, fallbackKey = 'dashboard') {
  const { view, query } = parseHash()
  if (allowedKeys.includes(view)) {
    routeView.value = view
    routeQuery.value = query
    return { view, query, redirected: false }
  }
  routeView.value = fallbackKey
  routeQuery.value = {}
  return { view: fallbackKey, query: {}, redirected: true }
}

/** 返回轻量响应式 hash 路由状态与导航方法 */
export function useRouteState() {
  return { routeView, routeQuery, parseHash, buildHash, navigateTo, patchQuery, syncFromHash }
}
