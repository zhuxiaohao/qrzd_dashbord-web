// 统一 API 封装：开发态走 Vite 代理，生产态同源（FastAPI 托管 dist）
const BASE = ''
const TOKEN_KEY = 'qrzd_token'

// token 自动续签：剩余有效期低于该阈值时主动续签（后端 TTL 12 小时）
const REFRESH_BEFORE_SECONDS = 2 * 3600
// 每分钟检查一次 token 是否临近过期；页面回到前台时也立即检查
const REFRESH_CHECK_MS = 60 * 1000

export function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || '' } catch (_) { return '' }
}
// 会话代际：clearToken() 时递增；登出后仍在途的续签/响应不得再写回 token
let authEpoch = 0
export function setToken(token) {
  try { localStorage.setItem(TOKEN_KEY, token || '') } catch (_) {}
}
export function replaceToken(token) {
  authEpoch += 1
  refreshPromise = null
  setToken(token)
}
export function clearToken() {
  authEpoch += 1
  refreshPromise = null
  try { localStorage.removeItem(TOKEN_KEY) } catch (_) {}
}

function emitUnauthorized() {
  try { window.dispatchEvent(new CustomEvent('qrzd:unauthorized')) } catch (_) {}
}

function handleUnauthorized(skipUnauthorized = false) {
  const hadToken = !!getToken()
  clearToken()
  if (hadToken && !skipUnauthorized) emitUnauthorized()
}

function decodeTokenPayload(token) {
  try {
    const body = String(token || '').split('.')[0]
    if (!body) return null
    const pad = '='.repeat((4 - (body.length % 4)) % 4)
    const bin = atob(body.replace(/-/g, '+').replace(/_/g, '/') + pad)
    // token 载荷为 UTF-8 JSON（用户名可能含中文），逐字节转码
    const json = decodeURIComponent(
      Array.from(bin).map((c) => '%' + c.charCodeAt(0).toString(16).padStart(2, '0')).join('')
    )
    return JSON.parse(json)
  } catch (_) {
    return null
  }
}

// 读取 token 过期时间（epoch 秒）；无法解析返回 0
export function getTokenExp(token) {
  const payload = decodeTokenPayload(token || getToken())
  const exp = payload && Number(payload.exp)
  return Number.isFinite(exp) ? exp : 0
}

// 续签请求并发合并：多个接口同时 401 时只发起一次 /api/auth/refresh
let refreshPromise = null
let refreshPromiseEpoch = 0

async function callRefresh(token) {
  const epoch = authEpoch
  const ctrl = new AbortController()
  const timeoutId = setTimeout(() => ctrl.abort(), 20000)
  try {
    let resp
    try {
      resp = await fetch(BASE + '/api/auth/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        signal: ctrl.signal
      })
    } catch (err) {
      const timedOut = err && err.name === 'AbortError'
      return {
        ok: false,
        transient: true,
        status: 0,
        detail: timedOut ? '续签请求超时，请稍后重试' : '网络异常，请检查连接后重试'
      }
    }
    if (resp.status === 401 || resp.status === 403) {
      let detail = statusFallback(resp.status)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      return { ok: false, unauthorized: true, status: resp.status, detail }
    }
    if (!resp.ok) {
      let detail = statusFallback(resp.status)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      return { ok: false, transient: true, status: resp.status, detail }
    }
    const body = await resp.json().catch(() => null)
    if (body && body.ok && body.token) {
      // 登出后（authEpoch 已变）丢弃在途续签结果，避免 localStorage 中的 token 复活
      if (epoch !== authEpoch) {
        return { ok: false, stale: true, status: 401, detail: '会话已变更，请求已取消' }
      }
      setToken(body.token)
      return { ok: true, token: body.token }
    }
    return { ok: false, transient: true, status: resp.status, detail: '续签响应异常，请稍后重试' }
  } finally {
    clearTimeout(timeoutId)
  }
}

export function refreshToken() {
  const token = getToken()
  if (!token) return Promise.resolve({ ok: false, unauthorized: true, status: 401, detail: statusFallback(401) })
  if (!refreshPromise || refreshPromiseEpoch !== authEpoch) {
    const reqEpoch = authEpoch
    const p = callRefresh(token)
      .catch(() => ({ ok: false, transient: true, status: 0, detail: '网络异常，请检查连接后重试' }))
      .finally(() => {
        if (refreshPromise === p) refreshPromise = null
      })
    refreshPromise = p
    refreshPromiseEpoch = reqEpoch
  }
  return refreshPromise
}

let autoRefreshTimer = null
let autoRefreshBound = false

// token 临近过期时主动续签；失败不抛错（后续业务请求 401 会再兜底处理）
async function maybeAutoRefresh() {
  const token = getToken()
  if (!token) return
  if (typeof document !== 'undefined' && document.hidden) return
  const exp = getTokenExp(token)
  if (!exp) return
  const now = Math.floor(Date.now() / 1000)
  if (exp - now <= REFRESH_BEFORE_SECONDS) await refreshToken()
}

// 启动 token 自动续签（登录成功后调用，重复调用无副作用）
export function startAutoRefresh() {
  if (autoRefreshTimer || typeof window === 'undefined') return
  autoRefreshTimer = setInterval(() => { maybeAutoRefresh().catch(() => {}) }, REFRESH_CHECK_MS)
  if (!autoRefreshBound) {
    autoRefreshBound = true
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) maybeAutoRefresh().catch(() => {})
    })
    window.addEventListener('focus', () => { maybeAutoRefresh().catch(() => {}) })
  }
  maybeAutoRefresh().catch(() => {})
}

export function stopAutoRefresh() {
  if (autoRefreshTimer) { clearInterval(autoRefreshTimer); autoRefreshTimer = null }
}

function statusFallback(status) {
  const map = {
    400: '请求参数有误，请检查后重试',
    401: '未登录或登录已过期',
    403: '无权限访问该功能',
    404: '请求的资源不存在',
    409: '请求冲突或已有任务运行中',
    422: '请求参数格式不正确',
    429: '请求过于频繁，请稍后重试',
    500: '服务内部错误，请稍后重试',
    502: '服务正在重启或网关异常，请稍后重试',
    503: '服务暂时不可用，请稍后重试',
    504: '网关超时，请稍后重试'
  }
  return map[status] || `请求失败 (${status || '网络异常'})`
}

function formatDetail(detail, fallback) {
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  if (Array.isArray(detail) && detail.length) {
    const msgs = detail.map(item => {
      if (typeof item === 'string') return item.trim()
      if (!item || typeof item !== 'object') return ''
      const loc = Array.isArray(item.loc)
        ? item.loc.filter(p => p !== 'body' && p !== 'query' && p !== 'path' && p !== 'header').join('.')
        : ''
      const msg = typeof item.msg === 'string' ? item.msg.trim() : ''
      if (loc && msg) return `${loc}: ${msg}`
      return msg || loc
    }).filter(Boolean)
    if (msgs.length) return msgs.join('；')
  }
  if (detail && typeof detail === 'object') {
    for (const k of ['msg', 'message', 'detail', 'error']) {
      if (typeof detail[k] === 'string' && detail[k].trim()) return detail[k].trim()
    }
  }
  return fallback || '请求失败，请稍后重试'
}

// 响应头携带续签后的 token（滑动续签）：任何业务请求都会顺带拿到新 token 并替换本地
function absorbNewToken(resp, epoch) {
  try {
    if (epoch !== authEpoch || !resp || resp.status >= 400) return
    const fresh = resp.headers.get('X-New-Token')
    if (!fresh) return
    const freshExp = getTokenExp(fresh)
    const curExp = getTokenExp(getToken())
    if (freshExp > 0 && curExp > 0 && freshExp < curExp) return
    setToken(fresh)
  } catch (_) {}
}

async function request(path, options = {}) {
  // skipUnauthorized: 退出登录等特殊请求不再触发 401 事件，避免与 logout 相互递归
  // _authRetried: 401 后已用新 token 重试过一次，避免无限递归
  // timeoutMs: 单次请求超时（默认 45s），超时按 AbortError 转为友好提示
  const { skipUnauthorized = false, _authRetried = false, timeoutMs = 45000, ...fetchOptions } = options
  const hasBody = fetchOptions.body !== undefined && fetchOptions.body !== null
  const headers = hasBody
    ? { 'Content-Type': 'application/json', ...(fetchOptions.headers || {}) }
    : { ...(fetchOptions.headers || {}) }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const epoch = authEpoch
  const fetchOpts = { ...fetchOptions, headers }
  const externalSignal = fetchOptions.signal
  let timeoutId = null
  let timedOut = false
  let onExternalAbort = null
  let ctrl = null
  if (timeoutMs > 0 || externalSignal) {
    ctrl = new AbortController()
    fetchOpts.signal = ctrl.signal
    if (externalSignal) {
      if (externalSignal.aborted) ctrl.abort()
      else {
        onExternalAbort = () => ctrl.abort()
        externalSignal.addEventListener('abort', onExternalAbort, { once: true })
      }
    }
    if (timeoutMs > 0) {
      timeoutId = setTimeout(() => {
        timedOut = true
        ctrl.abort()
      }, timeoutMs)
    }
  }
  const clearReqTimer = () => {
    if (timeoutId) { clearTimeout(timeoutId); timeoutId = null }
    if (externalSignal && onExternalAbort) {
      externalSignal.removeEventListener('abort', onExternalAbort)
      onExternalAbort = null
    }
  }
  try {
    let resp
    try {
      resp = await fetch(BASE + path, fetchOpts)
    } catch (err) {
      if (err && err.name === 'AbortError' && timedOut) {
        const e = new Error('请求超时，请稍后重试')
        e.status = 0
        throw e
      }
      if (err && err.name !== 'AbortError' && err.status == null) {
        const e = new Error('网络异常，请检查连接后重试')
        e.status = 0
        throw e
      }
      throw err
    }
    absorbNewToken(resp, epoch)

    if (resp.status === 401) {
      // FE-09：若其他并发请求已刷新出新 token，直接用新 token 重试，避免重复 refresh
      if (token && !skipUnauthorized && !_authRetried && epoch === authEpoch) {
        const current = getToken()
        if (current && current !== token) {
          clearReqTimer()
          if (externalSignal?.aborted) { const e = new Error('请求已取消'); e.name = 'AbortError'; throw e }
          return request(path, { ...options, _authRetried: true })
        }
        const refRes = await refreshToken()
        if (refRes && refRes.ok && refRes.token) {
          clearReqTimer()
          if (externalSignal?.aborted) { const e = new Error('请求已取消'); e.name = 'AbortError'; throw e }
          return request(path, { ...options, _authRetried: true })
        }
        if (epoch !== authEpoch || refRes?.stale) {
          const err = new Error('会话已变更，请求已取消')
          err.status = 401
          err.silent = true
          throw err
        }
        if (refRes && refRes.transient) {
          const err = new Error(refRes.detail || statusFallback(refRes.status))
          err.status = refRes.status || 0
          throw err
        }
      }
      if (epoch !== authEpoch) {
        const err = new Error('会话已变更，请求已取消')
        err.status = 401
        err.silent = true
        throw err
      }
      handleUnauthorized(skipUnauthorized)
      let detail = statusFallback(401)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      const err = new Error(detail)
      err.status = 401
      throw err
    }
    if (!resp.ok) {
      let detail = statusFallback(resp.status)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      const err = new Error(detail)
      err.status = resp.status
      throw err
    }
    try {
      return await resp.json()
    } catch (err) {
      if (err && err.name === 'AbortError' && timedOut) {
        const e = new Error('请求超时，请稍后重试')
        e.status = 0
        throw e
      }
      if (err && err.name === 'SyntaxError') {
        const e = new Error('服务返回异常响应，请稍后重试')
        e.status = resp.status
        throw e
      }
      if (err && err.name !== 'AbortError' && err.status == null) {
        const e = new Error('网络异常，请检查连接后重试')
        e.status = 0
        throw e
      }
      throw err
    }
  } finally {
    clearReqTimer()
  }
}

// ===== 认证 =====
export function login(username, password) {
  return request('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password })
  })
}

export function getMe() {
  return request('/api/auth/me')
}

export function logout() {
  stopAutoRefresh()
  return request('/api/auth/logout', { method: 'POST', skipUnauthorized: true }).catch(() => null)
}

// ===== 运营数据统计 =====
export function getStatsOverview() {
  return request('/api/stats/overview')
}

/** 趋势查询（days 范围：1..90；unit：day | month） */
export function getStatsTrend(days = 30, unit = 'day') {
  return request(`/api/stats/trend?days=${days}&unit=${encodeURIComponent(unit)}`)
}

export function getStatsChannels() {
  return request('/api/stats/channels')
}

export function getStatsTopMerchants(limit = 10) {
  return request(`/api/stats/top-merchants?limit=${limit}`)
}

export function getStatsHourly() {
  return request('/api/stats/hourly')
}

export function getPeriods() {
  return request('/api/periods')
}

export function getConfig() {
  return request('/api/config')
}

export function getMerchants(refresh = false) {
  return request(`/api/merchants?refresh=${refresh ? 1 : 0}`)
}

export function getTaskStatus(afterId = 0) {
  return request(`/api/task/status?after_id=${afterId}`)
}

export function clearLogs() {
  return request('/api/task/clear-logs', { method: 'POST' })
}

export function startTax(payload) {
  return request('/api/task/tax', { method: 'POST', body: JSON.stringify(payload) })
}

export function startDetail(payload) {
  return request('/api/task/detail', { method: 'POST', body: JSON.stringify(payload) })
}

export function startFinance(payload) {
  return request('/api/task/finance', { method: 'POST', body: JSON.stringify(payload) })
}

export function getFiles(category) {
  return request(`/api/files?category=${encodeURIComponent(category)}`)
}

export function openDir(category) {
  return request(`/api/open-dir?category=${encodeURIComponent(category)}`, { method: 'POST' })
}

// 通用 blob 下载：fetch 带鉴权头后触发浏览器下载
async function _blobDownload(url, fallbackName, timeoutMs = 120000) {
  const epoch = authEpoch
  const sentToken = getToken()
  let activeCleanup = null
  let activeTimedOut = false
  const rethrowDownloadErr = (err) => {
    if (err && err.name === 'AbortError' && activeTimedOut) {
      const e = new Error('下载超时，请稍后重试')
      e.status = 0
      throw e
    }
    if (err && err.name !== 'AbortError' && err.status == null) {
      const e = new Error('网络异常，下载中断，请检查连接后重试')
      e.status = 0
      throw e
    }
    throw err
  }
  const startFetch = async () => {
    if (activeCleanup) { activeCleanup(); activeCleanup = null }
    activeTimedOut = false
    const token = getToken()
    const opts = { headers: token ? { Authorization: `Bearer ${token}` } : {} }
    let tid = null
    if (timeoutMs > 0) {
      const ctrl = new AbortController()
      opts.signal = ctrl.signal
      tid = setTimeout(() => {
        activeTimedOut = true
        ctrl.abort()
      }, timeoutMs)
      activeCleanup = () => { if (tid) { clearTimeout(tid); tid = null } }
    }
    try {
      return await fetch(url, opts)
    } catch (err) {
      rethrowDownloadErr(err)
    }
  }
  let blob
  let resp
  try {
    resp = await startFetch()
    absorbNewToken(resp, epoch)
    if (resp.status === 401) {
      // 会话已退出：不再续签或重试，直接按未登录处理
      if (epoch !== authEpoch) {
        const err = new Error('会话已变更，下载已取消')
        err.status = 401
        err.silent = true
        throw err
      }
      const cur = getToken()
      if (cur && cur !== sentToken) {
        resp = await startFetch()
        absorbNewToken(resp, epoch)
      } else {
        const refRes = await refreshToken()
        if (epoch !== authEpoch || refRes?.stale) {
          const err = new Error('会话已变更，下载已取消')
          err.status = 401
          err.silent = true
          throw err
        }
        if (refRes && refRes.transient) {
          const err = new Error(refRes.detail || statusFallback(refRes.status))
          err.status = refRes.status || 0
          throw err
        }
        if (refRes && refRes.ok && refRes.token) {
          resp = await startFetch()
          absorbNewToken(resp, epoch)
        }
      }
    }
    if (resp.status === 401) {
      if (epoch !== authEpoch) {
        const err = new Error('会话已变更，下载已取消')
        err.status = 401
        err.silent = true
        throw err
      }
      handleUnauthorized(false)
      let detail = statusFallback(401)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      const err = new Error(detail)
      err.status = 401
      throw err
    }
    if (!resp.ok) {
      let detail = statusFallback(resp.status)
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      const err = new Error(detail)
      err.status = resp.status
      throw err
    }
    const respCt = String(resp.headers.get('content-type') || '').toLowerCase()
    if (respCt.includes('application/json')) {
      let detail = '下载失败，服务端返回了异常响应'
      try { const body = await resp.json(); detail = formatDetail(body?.detail ?? body?.msg, detail) } catch (_) {}
      const err = new Error(detail)
      err.status = resp.status
      throw err
    }
    try {
      blob = await resp.blob()
    } catch (err) {
      rethrowDownloadErr(err)
    }
  } finally {
    if (activeCleanup) { activeCleanup(); activeCleanup = null }
  }
  let filename = fallbackName || 'download'
  try {
    const cd = resp.headers.get('content-disposition') || ''
    const mUtf8 = cd.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)
    const mPlain = cd.match(/filename\s*=\s*"?([^";]+)"?/i)
    const rawName = (mUtf8 && mUtf8[1]) || (mPlain && mPlain[1]) || ''
    if (rawName) filename = decodeURIComponent(rawName.trim().replace(/"/g, ''))
  } catch (_) {}
  const url2 = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url2
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url2), 1500)
}

// 下载输出目录文件
export function downloadFile(category, relPath) {
  return _blobDownload(
    `${BASE}/api/download?category=${encodeURIComponent(category)}&rel_path=${encodeURIComponent(relPath)}`,
    (relPath || '').split('/').pop() || 'download',
    // 任务打包 zip 可能较大，单独放宽超时；其余导出走默认 120s
    /\.zip$/i.test(relPath || '') ? 300000 : 120000
  )
}

// 区间参数拼装：days 必有；自定义时 start/end 须成对提供
function rangeQS(days, start, end) {
  let qs = `days=${days}`
  const hasStart = Boolean(start && String(start).trim())
  const hasEnd = Boolean(end && String(end).trim())
  if (hasStart !== hasEnd) {
    throw new Error('自定义日期须同时选择开始日期和结束日期')
  }
  if (hasStart && hasEnd) qs += `&start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`
  return qs
}

function withRange(days, start, end, fn) {
  try {
    return fn(rangeQS(days, start, end))
  } catch (err) {
    return Promise.reject(err)
  }
}

// 下载分析明细 Excel（extra 为附加查询串，如 &month=2025-06）
export function downloadExport(topic, days = 90, start = null, end = null, extra = '') {
  return withRange(days, start, end, qs => _blobDownload(`${BASE}/api/export/${encodeURIComponent(topic)}?${qs}${extra}`, `${topic}.xlsx`))
}

// ===== 运营分析（经营 / 商品 / 用户 / 区域 / 渠道 / 大屏） =====
export function getBusinessAnalytics(days = 180, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/business?${qs}`, signal ? { signal } : {}))
}

// 年度对比（历年订单/GMV + 同比 + 月度环比）
export function getAnnualAnalytics(signal = undefined) {
  return request('/api/analytics/annual', signal ? { signal } : {})
}

export function getProductAnalytics(days = 90, limit = 10, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/product?${qs}&limit=${limit}`, signal ? { signal } : {}))
}

export function getOwnMagazinesAnalytics(days = 90, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/own-magazines?${qs}`, signal ? { signal } : {}))
}

export function getUserAnalytics(days = 90, weeks = 8, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/user?${qs}&weeks=${weeks}`, signal ? { signal } : {}))
}

export function getUserOrderFrequency(days = 365, start = null, end = null, scope = 'period', signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/user/frequency?${qs}&scope=${encodeURIComponent(scope)}`, signal ? { signal } : {}))
}

export function getRegionAnalytics(days = 90, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/region?${qs}`, signal ? { signal } : {}))
}

export function getRegionCities(provinceId, days = 90, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/region/cities?province_id=${encodeURIComponent(provinceId)}&${qs}`, signal ? { signal } : {}))
}

export function getChannelAnalytics(days = 90, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/channel?${qs}`, signal ? { signal } : {}))
}

export function getScreenData() {
  return request('/api/analytics/screen')
}

export function getSchedulerStatus() {
  return request('/api/scheduler/status')
}

// ===== 运营分析扩展（订阅续订 / 支付转化 / 学校） =====
export function getSubscriptionAnalytics(days = 365, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/subscription?${qs}`, signal ? { signal } : {}))
}

export function getUnrenewedAccounts(month, limit = 200) {
  return request(`/api/analytics/unrenewed?month=${encodeURIComponent(month)}&limit=${limit}`)
}

export function getPayAnalytics(days = 90, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/pay?${qs}`, signal ? { signal } : {}))
}

export function getUnpaidOrders(days = 90, start = null, end = null, limit = 30) {
  return withRange(days, start, end, qs => request(`/api/analytics/unpaid?${qs}&limit=${limit}`))
}

export function getSchoolAnalytics(days = 90, limit = 20, start = null, end = null, signal = undefined) {
  return withRange(days, start, end, qs => request(`/api/analytics/school?${qs}&limit=${limit}`, signal ? { signal } : {}))
}

export function getSchoolDetail(schoolId, days = 90, start = null, end = null) {
  return withRange(days, start, end, qs => request(`/api/analytics/school/detail?school_id=${encodeURIComponent(schoolId)}&${qs}`))
}

// ===== 平台工程（数据质量 / 报表订阅 / 审计日志） =====
export function getDqLatest() {
  return request('/api/dq/latest')
}

export function runDqChecks(day = null) {
  const qs = day ? `?day=${encodeURIComponent(day)}` : ''
  return request(`/api/dq/run${qs}`, { method: 'POST', timeoutMs: 120000 })
}

export function getReportsList() {
  return request('/api/reports/list')
}

export function generateReport(kind = 'weekly') {
  return request('/api/reports/generate', { method: 'POST', body: JSON.stringify({ kind }), timeoutMs: 120000 })
}

export function downloadReport(file) {
  return _blobDownload(
    `${BASE}/api/reports/download?file=${encodeURIComponent(file)}`,
    file || 'report.xlsx'
  )
}

export function getAuditLogs(limit = 100) {
  return request(`/api/audit/recent?limit=${limit}`)
}

// ===== 「查看更多」统一分页接口 =====
function pageQS(page = 1, pageSize = 20, q = '') {
  const qs = `page=${page}&page_size=${pageSize}`
  return q ? `${qs}&q=${encodeURIComponent(q)}` : qs
}

export function getMerchantsPage(page = 1, pageSize = 20, q = '', channel = '') {
  const ch = channel ? `&channel=${encodeURIComponent(channel)}` : ''
  return request(`/api/stats/merchants?${pageQS(page, pageSize, q)}${ch}`)
}

export function getSilentMerchants(page = 1, pageSize = 20, q = '', channel = '', level = '', minDays = 30) {
  const ch = channel ? `&channel=${encodeURIComponent(channel)}` : ''
  const lv = level ? `&level=${encodeURIComponent(level)}` : ''
  return request(`/api/stats/silent-merchants?${pageQS(page, pageSize, q)}${ch}${lv}&min_days=${minDays}`)
}

export function getSchoolsPage(days = 90, start = null, end = null, page = 1, pageSize = 20, q = '') {
  return withRange(days, start, end, qs => request(`/api/analytics/schools?${qs}&${pageQS(page, pageSize, q)}`))
}

export function getProductRankPage(dim, days = 90, start = null, end = null, page = 1, pageSize = 20, q = '') {
  return withRange(days, start, end, qs => request(`/api/analytics/product/rank?dim=${encodeURIComponent(dim)}&${qs}&${pageQS(page, pageSize, q)}`))
}

export function getRegionRankPage(level, provinceId = null, days = 90, start = null, end = null, page = 1, pageSize = 20, q = '') {
  const pid = provinceId ? `&province_id=${encodeURIComponent(provinceId)}` : ''
  return withRange(days, start, end, qs => request(`/api/analytics/region/rank?level=${encodeURIComponent(level)}${pid}&${qs}&${pageQS(page, pageSize, q)}`))
}

export function getSubscriptionSchoolsPage(days = 365, start = null, end = null, page = 1, pageSize = 20, q = '') {
  return withRange(days, start, end, qs => request(`/api/analytics/subscription/schools?${qs}&${pageQS(page, pageSize, q)}`))
}

export function getUnpaidOrdersPage(days = 90, start = null, end = null, page = 1, pageSize = 20, q = '') {
  return withRange(days, start, end, qs => request(`/api/analytics/unpaid/page?${qs}&${pageQS(page, pageSize, q)}`))
}

export function getUnrenewedAccountsPage(month, page = 1, pageSize = 20, q = '') {
  return request(`/api/analytics/unrenewed/page?month=${encodeURIComponent(month)}&${pageQS(page, pageSize, q)}`)
}

export function getAuditLogsPage(page = 1, pageSize = 20, q = '', extra = {}) {
  const parts = []
  if (extra.method) parts.push(`method=${encodeURIComponent(extra.method)}`)
  if (extra.status_min !== undefined && extra.status_min !== null && extra.status_min !== '') {
    parts.push(`status_min=${encodeURIComponent(extra.status_min)}`)
  }
  if (extra.start) parts.push(`start=${encodeURIComponent(extra.start)}`)
  if (extra.end) parts.push(`end=${encodeURIComponent(extra.end)}`)
  const tail = parts.length ? `&${parts.join('&')}` : ''
  return request(`/api/audit/page?${pageQS(page, pageSize, q)}${tail}`)
}

// ===== P1 / P2（目标管理 / 预警中心 / 销量预测 / RFM 分层） =====
export function getTargetProgress(month = null) {
  const qs = month ? `?month=${encodeURIComponent(month)}` : ''
  return request(`/api/targets${qs}`)
}

export function saveTarget(payload) {
  return request('/api/targets', { method: 'POST', body: JSON.stringify(payload) })
}

export function getAlerts() {
  return request('/api/analytics/alerts')
}

export function getForecast(months = 3) {
  return request(`/api/analytics/forecast?months=${months}`)
}

/** RFM 客户分层（days 范围：30..1095） */
export function getRfmAnalysis(days = 365) {
  return request(`/api/analytics/rfm?days=${days}`)
}

// ===== 异常名单运营跟进留痕 =====
export function getFollowups(entityType, keys = []) {
  const qs = `entity_type=${encodeURIComponent(entityType)}&keys=${encodeURIComponent(keys.join(','))}`
  return request(`/api/ops/followups?${qs}`)
}

export function saveFollowup(payload) {
  return request('/api/ops/followups', { method: 'POST', body: JSON.stringify(payload) })
}

export function getFollowupHistory(entityType, entityKey, limit = 30) {
  const qs = `entity_type=${encodeURIComponent(entityType)}&entity_key=${encodeURIComponent(entityKey)}&limit=${limit}`
  return request(`/api/ops/followups/history?${qs}`)
}

// ===== 独立用户管理与自助改密 =====
export function getUsers(params = {}) {
  const sp = new URLSearchParams()
  if (params.q) sp.set('q', params.q)
  if (params.status !== undefined && params.status !== null && params.status !== '') sp.set('status', String(params.status))
  if (params.page) sp.set('page', String(params.page))
  if (params.page_size) sp.set('page_size', String(params.page_size))
  const qs = sp.toString()
  return request(`/api/users${qs ? '?' + qs : ''}`)
}

export function createUser(payload) {
  return request('/api/users', { method: 'POST', body: JSON.stringify(payload) })
}

export function updateUser(id, payload) {
  return request(`/api/users/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(payload) })
}

export function resetUserPassword(id, newPassword) {
  return request(`/api/users/${encodeURIComponent(id)}/reset-password`, {
    method: 'POST',
    body: JSON.stringify({ new_password: newPassword })
  })
}

export function deleteUser(id) {
  return request(`/api/users/${encodeURIComponent(id)}`, {
    method: 'DELETE'
  })
}

export function changePassword(oldPassword, newPassword) {
  return request('/api/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword })
  })
}

// ===== 组织渠道资金对账中心（纯只读：农行新版 + 连连分账口径） =====
export function getReconciliationOverview(params = {}, signal = undefined) {
  const sp = new URLSearchParams()
  if (params.channel) sp.set('channel', params.channel)
  if (params.status) sp.set('status', params.status)
  if (params.q) sp.set('q', params.q)
  if (params.sort_by) sp.set('sort_by', params.sort_by)
  if (params.sort_dir) sp.set('sort_dir', params.sort_dir)
  if (params.trend_months) sp.set('trend_months', String(params.trend_months))
  if (params.page) sp.set('page', String(params.page))
  if (params.page_size) sp.set('page_size', String(params.page_size))
  const qs = sp.toString()
  return request(`/api/reconciliation/overview${qs ? '?' + qs : ''}`, signal ? { signal } : {})
}

export function getReconciliationWithdrawals(params = {}, signal = undefined) {
  const sp = new URLSearchParams()
  if (params.group_id !== undefined && params.group_id !== null && params.group_id !== '') {
    sp.set('group_id', String(params.group_id))
  }
  if (params.channel) sp.set('channel', params.channel)
  if (params.status) sp.set('status', params.status)
  if (params.q) sp.set('q', params.q)
  if (params.start) sp.set('start', params.start)
  if (params.end) sp.set('end', params.end)
  if (params.page) sp.set('page', String(params.page))
  if (params.page_size) sp.set('page_size', String(params.page_size))
  const qs = sp.toString()
  return request(`/api/reconciliation/withdrawals${qs ? '?' + qs : ''}`, signal ? { signal } : {})
}

export function getReconciliationGroupDetail(groupId, params = {}, signal = undefined) {
  const sp = new URLSearchParams()
  if (params.channel) sp.set('channel', params.channel)
  if (params.page) sp.set('page', String(params.page))
  if (params.page_size) sp.set('page_size', String(params.page_size))
  const qs = sp.toString()
  return request(`/api/reconciliation/groups/${encodeURIComponent(groupId)}${qs ? '?' + qs : ''}`, signal ? { signal } : {})
}

export function getReconciliationPeriods(params = {}, signal = undefined) {
  const sp = new URLSearchParams()
  if (params.granularity) sp.set('granularity', params.granularity)
  if (params.period) sp.set('period', params.period)
  if (params.channel) sp.set('channel', params.channel)
  if (params.q) sp.set('q', params.q)
  if (params.sort_by) sp.set('sort_by', params.sort_by)
  if (params.sort_dir) sp.set('sort_dir', params.sort_dir)
  if (params.page) sp.set('page', String(params.page))
  if (params.page_size) sp.set('page_size', String(params.page_size))
  const qs = sp.toString()
  return request(`/api/reconciliation/periods${qs ? '?' + qs : ''}`, signal ? { signal } : {})
}
