// 分析页通用组合式：统一管理「时间范围 + 数据/加载/错误状态 + 加载 + 导出」。
// 8 个分析页原本各自复制了 ~25 行同样的样板代码，这里收敛为一处。
import { ref, onMounted, onUnmounted, watch } from 'vue'
import * as api from '../api'
import { useRouteState } from './useRouteState'
import { showToast } from '../store'
import { parseLocalDate, isValidDateStr } from '../utils/format'

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const PRESET_KEYS = { today: 1, '7d': 7, '30d': 30, '90d': 90, '365d': 365 }
const CACHE_TTL_MS = 60_000
const CACHE_MAX_ENTRIES = 40
const analyticsCache = new Map()
const inflightRequests = new Map()
let cacheEpoch = 0

/** 清空分析页内存缓存（登出或 401 时调用，防止跨账号串数据） */
export function clearAnalyticsCache() {
  cacheEpoch += 1
  analyticsCache.clear()
  inflightRequests.clear()
}

function makeCacheKey(topic, r) {
  return `${topic}|${r.days}|${r.start || ''}|${r.end || ''}`
}

/**
 * 静默预拉取分析页数据并写入 analyticsCache（供侧栏 hover / focus 预热）。
 * 失败静默忽略；若命中有效缓存或请求正在进行中则直接跳过。
 */
export function prefetchAnalytics(topic, days, fetcher) {
  const r = { days, start: null, end: null }
  const key = makeCacheKey(topic, r)
  const cached = analyticsCache.get(key)
  if (cached && Date.now() - cached.ts < CACHE_TTL_MS) return
  if (inflightRequests.has(key)) return

  const epoch = cacheEpoch
  const p = Promise.resolve()
    .then(() => fetcher(r.days, r.start, r.end))
    .then((res) => {
      if (epoch !== cacheEpoch) return
      if (res && res.data !== undefined) {
        if (analyticsCache.has(key)) analyticsCache.delete(key)
        analyticsCache.set(key, { ts: Date.now(), data: res.data })
        while (analyticsCache.size > CACHE_MAX_ENTRIES) {
          const oldestKey = analyticsCache.keys().next().value
          analyticsCache.delete(oldestKey)
        }
      }
    })
    .catch(() => {})
    .finally(() => {
      if (inflightRequests.get(key) === p) inflightRequests.delete(key)
    })
  inflightRequests.set(key, p)
}

/** 从 URL query 解析初始统计范围，避免首屏重复请求 */
function resolveInitialRange(defaultDays, query) {
  const q = query || {}
  if (DATE_RE.test(q.start || '') && DATE_RE.test(q.end || '') && isValidDateStr(q.start) && isValidDateStr(q.end)) {
    const s = q.start <= q.end ? q.start : q.end
    const e = q.start <= q.end ? q.end : q.start
    const d = Math.round((parseLocalDate(e).getTime() - parseLocalDate(s).getTime()) / 86400000) + 1
    if (d >= 1 && d <= 1095) return { days: d, start: s, end: e }
  }
  const qDays = Number(q.days)
  if (Number.isFinite(qDays) && qDays >= 1 && qDays <= 1095) {
    return { days: Math.round(qDays), start: null, end: null }
  }
  if (q.range && PRESET_KEYS[q.range]) {
    return { days: PRESET_KEYS[q.range], start: null, end: null }
  }
  if (q.range === 'quarter') {
    const t = new Date()
    const s = new Date(t.getFullYear(), Math.floor(t.getMonth() / 3) * 3, 1)
    const d = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime() - s.getTime()) / 86400000) + 1
    return { days: Math.max(1, Math.min(1095, d)), start: null, end: null }
  }
  if (q.range === 'semester') {
    const t = new Date()
    const m = t.getMonth() + 1
    const y = t.getFullYear()
    const s = m >= 2 && m <= 7 ? new Date(y, 1, 1) : (m === 1 ? new Date(y - 1, 7, 1) : new Date(y, 7, 1))
    const d = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime() - s.getTime()) / 86400000) + 1
    return { days: Math.max(1, Math.min(1095, d)), start: null, end: null }
  }
  return { days: defaultDays, start: null, end: null }
}

/**
 * @param {string} topic 导出主题（与后端 /api/export/{topic} 对应）
 * @param {(days:number, start:?string, end:?string) => Promise<any>} fetcher 拉数函数
 * @param {object} [options]
 * @param {number} [options.days=90] 默认时间跨度
 * @param {boolean} [options.autoLoad=true] 挂载后是否自动加载（页面有前置异步逻辑时设 false）
 * @param {boolean} [options.initialLoading=true] 未命中缓存时首屏是否默认处于加载态
 * @param {(data:any)=>Promise<void>|void} [options.onLoaded] 数据就绪后的页面特有处理
 * @param {(nextRange:any)=>void} [options.onRangeSync] 浏览器前进/后退同步范围时、load 前触发
 * @returns {{range, data, loading, error, load, onRangeChange, exportExcel}}
 */
export function useAnalytics(topic, fetcher, options = {}) {
  const {
    days = 90,
    autoLoad = true,
    initialLoading = true,
    onLoaded = null,
    onRangeSync = null,
  } = options

  const { routeView, routeQuery } = useRouteState()
  const ownerView = routeView.value
  const range = ref(resolveInitialRange(days, routeQuery.value))

  const initKey = makeCacheKey(topic, range.value)
  const cachedEntry = analyticsCache.get(initKey)
  const hasFreshCache = Boolean(cachedEntry && (Date.now() - cachedEntry.ts < CACHE_TTL_MS))

  const data = ref(hasFreshCache ? cachedEntry.data : null)
  const loading = ref(hasFreshCache ? false : initialLoading)
  const exporting = ref(false)
  const error = ref('')

  let reqSeq = 0
  let activeCtrl = null
  async function load({ force = false } = {}) {
    const mySeq = ++reqSeq
    const epoch = cacheEpoch
    if (activeCtrl) {
      try { activeCtrl.abort() } catch (_) {}
      activeCtrl = null
    }
    const key = makeCacheKey(topic, range.value)
    if (!force && analyticsCache.has(key)) {
      const entry = analyticsCache.get(key)
      if (Date.now() - entry.ts < CACHE_TTL_MS) {
        error.value = ''
        data.value = entry.data
        loading.value = false
        if (onLoaded) {
          try { await onLoaded(entry.data, { ...range.value }) }
          catch (cbErr) {
            if (mySeq !== reqSeq || epoch !== cacheEpoch) return
            error.value = cbErr?.message || '关联数据加载失败'
          }
        }
        return
      }
      analyticsCache.delete(key)
    }
    if (!force && inflightRequests.has(key)) {
      loading.value = true
      error.value = ''
      try {
        await inflightRequests.get(key)
      } catch (_) {
        // 并发请求失败时回落重新拉取或呈现错误
      }
      if (mySeq !== reqSeq || epoch !== cacheEpoch) return
      const entry = analyticsCache.get(key)
      if (entry && Date.now() - entry.ts < CACHE_TTL_MS) {
        data.value = entry.data
        loading.value = false
        if (onLoaded) {
          try { await onLoaded(entry.data, { ...range.value }) }
          catch (cbErr) {
            if (mySeq !== reqSeq || epoch !== cacheEpoch) return
            error.value = cbErr?.message || '关联数据加载失败'
          }
        }
        return
      }
    }
    loading.value = true
    error.value = ''
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
    activeCtrl = ctrl
    try {
      const res = await fetcher(range.value.days, range.value.start, range.value.end, ctrl?.signal)
      if (mySeq !== reqSeq) return
      if (epoch === cacheEpoch && res && res.data !== undefined) {
        if (analyticsCache.has(key)) analyticsCache.delete(key)
        analyticsCache.set(key, { ts: Date.now(), data: res.data })
        while (analyticsCache.size > CACHE_MAX_ENTRIES) {
          const oldestKey = analyticsCache.keys().next().value
          analyticsCache.delete(oldestKey)
        }
      }
      data.value = res?.data ?? null
      if (onLoaded && res && res.data !== undefined) {
        try { await onLoaded(res.data, { ...range.value }) }
        catch (cbErr) {
          if (mySeq !== reqSeq || epoch !== cacheEpoch) return
          error.value = cbErr?.message || '关联数据加载失败'
        }
      }
    } catch (e) {
      if (mySeq !== reqSeq || e?.name === 'AbortError') return
      error.value = e.message || '加载失败'
    } finally {
      if (mySeq === reqSeq) {
        if (activeCtrl === ctrl) activeCtrl = null
        loading.value = false
      }
    }
  }

  function refresh() {
    return load({ force: true })
  }

  function onRangeChange(r) {
    range.value = r
    load()
  }

  async function exportExcel() {
    if (exporting.value) return
    exporting.value = true
    try {
      await api.downloadExport(topic, range.value.days, range.value.start, range.value.end)
    } catch (e) {
      showToast(e.message || '导出失败', 'error')
    } finally {
      exporting.value = false
    }
  }

  if (autoLoad) onMounted(() => load())
  onUnmounted(() => {
    reqSeq += 1
    if (activeCtrl) {
      try { activeCtrl.abort() } catch (_) {}
      activeCtrl = null
    }
  })

  watch(routeQuery, (q) => {
    if (routeView.value !== ownerView) return
    const next = resolveInitialRange(days, q)
    if (
      next.days !== range.value.days ||
      (next.start || null) !== (range.value.start || null) ||
      (next.end || null) !== (range.value.end || null)
    ) {
      range.value = next
      if (onRangeSync) {
        try { onRangeSync(next) } catch (_) {}
      }
      load()
    }
  }, { deep: true })

  return { range, data, loading, exporting, error, load, refresh, onRangeChange, exportExcel }
}
