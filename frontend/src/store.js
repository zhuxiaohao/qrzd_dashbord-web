import { reactive, computed } from 'vue'
import * as api from './api'
import { clearAnalyticsCache } from './composables/useAnalytics'

// 全局单例状态：三个业务模块共用同一套时间范围 / 运行状态 / 进度 / 日志
const state = reactive({
  // 登录态
  user: null,
  authReady: false,

  // 时间范围
  periods: [],
  selectedPeriod: '',
  startDate: '',
  endDate: '',

  // 商户（列表项为「商户名（渠道）」，同名商户在农行/连连分别列出）
  merchants: [],
  merchantMapping: {},
  merchantCounts: { abc: 0, llpay: 0, both: 0, total: 0 },
  merchantStatus: '正在连接数据库…',
  merchantSelection: '',

  // 任务运行状态
  running: false,
  statusText: '系统就绪，请选择业务模块开始执行',
  progress: 0,
  indeterminate: true,
  lastSuccess: null,
  /** 任务手动触发序号 */
  lastLaunchSeq: 0,
  /** 涉税流水线当前模式与日志基线（切页保留） */
  activeTaskKind: '',
  activeTaskMode: '',
  runStartLogId: 0,

  // 日志
  logs: [],
  lastLogId: 0,

  // 任务触发错误提示
  error: '',

  // 配置（注：finance 财务对账导出复用 detail 输出目录与 fileCache.detail）
  config: null,
  fileCache: { tax: [], detail: [], merged: [] },
  // 任务打包 zip（每个模块单独，供一次下载本次任务全部输出）
  packageCache: { tax: [], detail: [], merged: [] },
  packageOpen: { tax: false, detail: false, merged: false },

  // 全局浮层通知
  toasts: []
})

let pollTimer = null
let pollInFlight = false
let logEpoch = 0
let visibilityBound = false
let sessionEpoch = 0
let toastSeq = 0
const toastTimers = new Map()
const TOAST_MAX = 4

export function dismissToast(id) {
  const timer = toastTimers.get(id)
  if (timer) { clearTimeout(timer); toastTimers.delete(id) }
  const idx = state.toasts.findIndex(t => t.id === id)
  if (idx >= 0) state.toasts.splice(idx, 1)
}

export function showToast(message, type = 'success', duration = 2600) {
  if (!message) return
  const id = ++toastSeq
  state.toasts.push({ id, message: String(message), type })
  while (state.toasts.length > TOAST_MAX) {
    const oldest = state.toasts[0]
    dismissToast(oldest.id)
  }
  if (duration > 0) {
    const timer = setTimeout(() => dismissToast(id), duration)
    toastTimers.set(id, timer)
  }
}
// 任务运行时 1 秒刷新进度/日志；空闲时 5 秒轻量探活，避免无意义的高频请求
const POLL_FAST_MS = 1000
const POLL_IDLE_MS = 5000

// ===== 登录态管理 =====
async function bootstrap() {
  if (!api.getToken()) {
    state.authReady = true
    return
  }
  const epoch = sessionEpoch
  try {
    const res = await api.getMe()
    if (epoch !== sessionEpoch) return
    state.user = res.user
    api.startAutoRefresh()
  } catch (e) {
    if (epoch !== sessionEpoch) return
    // 仅 401 时清除本地 token，避免网络抖动/502 误踢已登录用户
    if (e && e.status === 401) api.clearToken()
    state.user = null
  }
  state.authReady = true
  if (state.user) await init()
}

async function login(username, password) {
  state.error = ''
  const epoch = sessionEpoch
  const res = await api.login(username, password)
  if (epoch !== sessionEpoch) return
  api.replaceToken(res.token)
  state.user = res.user
  api.startAutoRefresh()
  await init()
}

function resetBusinessState() {
  state.periods = []
  state.selectedPeriod = ''
  state.startDate = ''
  state.endDate = ''
  state.merchants = []
  state.merchantMapping = {}
  state.merchantCounts = { abc: 0, llpay: 0, both: 0, total: 0 }
  state.merchantStatus = '正在连接数据库…'
  state.merchantSelection = ''
  state.config = null
  state.fileCache = { tax: [], detail: [], merged: [] }
  state.packageCache = { tax: [], detail: [], merged: [] }
  state.packageOpen = { tax: false, detail: false, merged: false }
  state.error = ''
  state.statusText = '系统就绪，请选择业务模块开始执行'
  state.progress = 0
  state.indeterminate = true
}

function logout() {
  sessionEpoch += 1
  api.logout()
  api.clearToken()
  clearAnalyticsCache()
  stopPolling()
  pollInFlight = false
  for (const timer of toastTimers.values()) clearTimeout(timer)
  toastTimers.clear()
  state.toasts.splice(0, state.toasts.length)
  state.user = null
  state.logs = []
  state.lastLogId = 0
  state.lastSuccess = null
  state.lastLaunchSeq = 0
  state.activeTaskKind = ''
  state.activeTaskMode = ''
  state.runStartLogId = 0
  state.running = false
  resetBusinessState()
}

export const REPORT_PAGES = ['tax', 'detail', 'finance']

export function isSuperadmin(user = state.user) {
  return !!user?.is_superadmin
}

export function hasPage(key, user = state.user) {
  if (!user) return false
  if (user.is_superadmin) return true
  return Array.isArray(user.pages) && user.pages.includes(key)
}

export function hasAnyPage(keys, user = state.user) {
  return Array.isArray(keys) && keys.some(k => hasPage(k, user))
}

async function init() {
  const epoch = sessionEpoch
  const isFinance = hasAnyPage(REPORT_PAGES)
  try {
    const [periodRes, merchantRes, configRes] = await Promise.all([
      api.getPeriods(),
      api.getMerchants(false),
      isFinance ? api.getConfig().catch(() => ({})) : Promise.resolve({})
    ])
    if (!state.user || epoch !== sessionEpoch) return
    state.periods = periodRes.periods || []
    const def = state.periods.find(p => p.default) || state.periods[0]
    if (def) applyPeriod(def)

    state.config = configRes
    if (merchantRes.ok) {
      state.merchants = merchantRes.merchants || []
      state.merchantMapping = merchantRes.mapping || {}
      state.merchantCounts = merchantRes.counts || { abc: 0, llpay: 0, both: 0, total: state.merchants.length }
      state.merchantStatus = `已载入 ${state.merchants.length} 个商户选项（农行 ${state.merchantCounts.abc} · 连连 ${state.merchantCounts.llpay} · 双渠道合并 ${state.merchantCounts.both}）`
    } else {
      state.merchantStatus = '商户加载失败 (网络异常)'
    }
  } catch (e) {
    if (!state.user || epoch !== sessionEpoch) return
    state.merchantStatus = '商户加载失败 (网络异常)'
    state.error = '连接后端服务失败，请确认 API 服务已启动'
  }
  if (isFinance && state.user && epoch === sessionEpoch) startPolling()
}

function applyPeriod(period) {
  if (!period || period.start == null) return
  state.selectedPeriod = period.label
  state.startDate = period.start
  state.endDate = period.end
}

function onPeriodChange(label) {
  const p = state.periods.find(x => x.label === label)
  if (!p) return
  if (p.start == null) {
    // 自定义时间范围：保持当前日期，仅切换标签
    state.selectedPeriod = label
    return
  }
  applyPeriod(p)
}

function setCustomDate(which, value) {
  // value: YYYY-MM-DD
  if (!value) return
  if (which === 'start') {
    state.startDate = `${value} 00:00:00`
  } else {
    state.endDate = `${value} 23:59:59`
  }
  if (state.startDate && state.endDate && state.startDate > state.endDate) {
    const s = state.startDate.slice(0, 10)
    const e = state.endDate.slice(0, 10)
    state.startDate = `${e} 00:00:00`
    state.endDate = `${s} 23:59:59`
  }
  state.selectedPeriod = '自定义时间范围'
}

async function refreshMerchants() {
  const epoch = sessionEpoch
  state.merchantStatus = '正在连接数据库…'
  try {
    const res = await api.getMerchants(true)
    if (!state.user || epoch !== sessionEpoch) return false
    if (res.ok) {
      state.merchants = res.merchants || []
      state.merchantMapping = res.mapping || {}
      state.merchantCounts = res.counts || { abc: 0, llpay: 0, both: 0, total: state.merchants.length }
      state.merchantStatus = `已载入 ${state.merchants.length} 个商户选项（农行 ${state.merchantCounts.abc} · 连连 ${state.merchantCounts.llpay} · 双渠道合并 ${state.merchantCounts.both}）`
      return true
    } else {
      state.merchantStatus = '商户加载失败 (网络异常)'
      return false
    }
  } catch (e) {
    if (!state.user || epoch !== sessionEpoch) return false
    state.merchantStatus = '商户加载失败 (网络异常)'
    return false
  }
}

function stopPolling() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
}

function scheduleNextPoll(delay) {
  stopPolling()
  const ms = delay || (state.running ? POLL_FAST_MS : POLL_IDLE_MS)
  pollTimer = setTimeout(pollOnce, ms)
}

async function pollOnce() {
  stopPolling()
  // 未登录 / 页面切到后台 / 上一次请求尚未返回时不发新请求，避免请求堆积
  if (!state.user || !hasAnyPage(REPORT_PAGES)) return
  if (typeof document !== 'undefined' && document.hidden) { scheduleNextPoll(); return }
  if (pollInFlight) { scheduleNextPoll(POLL_FAST_MS); return }
  const epoch = sessionEpoch
  const myLogEpoch = logEpoch
  pollInFlight = true
  try {
    const snap = await api.getTaskStatus(state.lastLogId)
    if (!state.user || epoch !== sessionEpoch) return
    if (myLogEpoch === logEpoch && snap.logs && snap.logs.length) {
      state.logs.push(...snap.logs)
      state.lastLogId = snap.logs[snap.logs.length - 1].id
      if (state.logs.length > 500) state.logs.splice(0, state.logs.length - 500)
    }
    state.running = snap.running
    state.statusText = snap.status_text
    state.progress = snap.progress
    state.indeterminate = snap.indeterminate
    if (!snap.running && typeof snap.success === 'boolean') {
      state.lastSuccess = snap.success
    }
  } catch (_) {
    // 401 已由 api 层清理登录态并停止轮询；其它错误下次按节奏重试
  } finally {
    if (epoch === sessionEpoch) pollInFlight = false
    if (state.user && epoch === sessionEpoch && hasAnyPage(REPORT_PAGES)) {
      scheduleNextPoll()
    }
  }
}

function startPolling() {
  if (!visibilityBound && typeof document !== 'undefined') {
    visibilityBound = true
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) stopPolling()
      else if (state.user && hasAnyPage(REPORT_PAGES)) startPolling()
    })
  }
  stopPolling()
  pollOnce()
}

let clearLogsInFlight = false
async function clearLogs() {
  if (clearLogsInFlight) return
  clearLogsInFlight = true
  const epoch = sessionEpoch
  try {
    await api.clearLogs()
    if (!state.user || epoch !== sessionEpoch) return
    logEpoch++
    state.logs = []
    state.lastLogId = 0
  } catch (e) {
    if (!state.user || epoch !== sessionEpoch) return
    showToast(e.message || '清空日志失败', 'error')
  } finally {
    if (epoch === sessionEpoch) clearLogsInFlight = false
  }
}

function basePayload() {
  return {
    start_date: String(state.startDate || '').slice(0, 10),
    end_date: String(state.endDate || '').slice(0, 10)
  }
}

async function launch(kind, extra) {
  if (state.running) return false
  const epoch = sessionEpoch
  state.error = ''
  const prevLogId = state.logs.length ? (state.logs[state.logs.length - 1].id || 0) : state.lastLogId
  try {
    const payload = { ...basePayload(), ...extra }
    if (kind === 'tax') {
      await api.startTax(payload)
      if (!state.user || epoch !== sessionEpoch) return false
      state.activeTaskKind = 'tax'
      state.activeTaskMode = extra?.mode || ''
      state.runStartLogId = prevLogId
    } else if (kind === 'detail') {
      await api.startDetail(payload)
      if (!state.user || epoch !== sessionEpoch) return false
      state.activeTaskKind = 'detail'
      state.activeTaskMode = ''
      state.runStartLogId = 0
    } else if (kind === 'finance') {
      await api.startFinance(payload)
      if (!state.user || epoch !== sessionEpoch) return false
      state.activeTaskKind = 'finance'
      state.activeTaskMode = ''
      state.runStartLogId = 0
    } else {
      return false
    }
    state.running = true
    state.lastSuccess = null
    state.lastLaunchSeq += 1
    // 任务启动后立即取一次状态，随后自动进入 1 秒快轮询
    pollOnce()
    return true
  } catch (e) {
    if (!state.user || epoch !== sessionEpoch) return false
    state.error = e.message || '任务启动失败'
    return false
  }
}

async function loadFiles(category) {
  const epoch = sessionEpoch
  try {
    const res = await api.getFiles(category)
    if (!state.user || epoch !== sessionEpoch) return { exists: false, files: [], packages: [], error: '' }
    state.fileCache[category] = res.files || []
    state.packageCache[category] = res.packages || []
    return { ...res, error: '' }
  } catch (e) {
    if (!state.user || epoch !== sessionEpoch) return { exists: false, files: [], packages: [], error: '' }
    state.fileCache[category] = []
    state.packageCache[category] = []
    return { exists: false, files: [], packages: [], error: e.message || '文件列表加载失败' }
  }
}

// 切换「打包下载」展开状态（展开时才拉取最新 zip 列表）
function togglePackages(category) {
  const next = !state.packageOpen[category]
  // 各分类独立展开：隐藏其它分类
  for (const k of Object.keys(state.packageOpen)) state.packageOpen[k] = k === category && next
  if (next) loadFiles(category)
}

async function openOutputDir(category) {
  try {
    const res = await api.openDir(category)
    return res
  } catch (e) {
    return { ok: false, msg: '打开失败' }
  }
}

export function useStore() {
  return {
    state,
    bootstrap,
    login,
    logout,
    init,
    applyPeriod,
    onPeriodChange,
    setCustomDate,
    refreshMerchants,
    clearLogs,
    launch,
    loadFiles,
    togglePackages,
    openOutputDir,
    showToast,
    dismissToast,
    downloadFile: api.downloadFile,
    statusClass: computed(() => {
      if (state.running) return 'running'
      if (state.lastSuccess === true) return 'success'
      if (state.lastSuccess === false) return 'error'
      return 'idle'
    })
  }
}
