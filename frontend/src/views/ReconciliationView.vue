<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import * as api from '../api'
import { showToast } from '../store'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import EChart from '../components/EChart.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { fmtNum, fmtMoney, fmtMoneyFull, fmtPct, escapeHtml, isValidDateStr } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis,
  topLegend, cartesianGrid, lineSeries, barSeries
} from '../utils/chartTheme'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'

const loading = ref(true)
const error = ref('')
const data = ref(null)
const exporting = ref('')

const activeTab = ref('ledger')
const channel = ref('all')
const status = ref('all')
const q = ref('')
const appliedQ = ref('')
const sortBy = ref('available_balance')
const sortDir = ref('desc')
const trendMonths = ref(6)
const ledgerPage = ref(1)
const ledgerPageSize = ref(20)

const wdLoading = ref(false)
const wdLoaded = ref(false)
const wdError = ref('')
const wdData = ref({ items: [], total: 0, page: 1, page_size: 20 })
const wdChannel = ref('all')
const wdStatus = ref('all')
const wdQ = ref('')
const wdAppliedQ = ref('')
const wdStart = ref('')
const wdEnd = ref('')
const wdAppliedStart = ref('')
const wdAppliedEnd = ref('')
const wdDateError = ref('')
const wdPage = ref(1)
const wdPageSize = ref(20)

const perLoading = ref(false)
const perError = ref('')
const perData = ref(null)
const perGranularity = ref('semester')
const perSelected = ref('all')
const perChannel = ref('all')
const perQ = ref('')
const perAppliedQ = ref('')
const perSortBy = ref('gross_gmv')
const perSortDir = ref('desc')
const perPage = ref(1)
const perPageSize = ref(20)

const drawerOpen = ref(false)
const drawerLoading = ref(false)
const drawerError = ref('')
const drawerTarget = ref({ group_id: 0, group_name: '', channel: 'abc', channel_label: '' })
const drawerData = ref(null)
const drawerPage = ref(1)
const drawerCloseRef = ref(null)
const drawerPanelRef = ref(null)

const orgDrawerOpen = ref(false)
const orgDrawerQ = ref('')
const orgOnlyPositive = ref(true)
const orgDrawerCloseRef = ref(null)
const orgDrawerPanelRef = ref(null)
let orgUnlockScroll = null
let orgUnregisterEsc = null
let orgUnregisterTrap = null
let orgPrevFocusEl = null
let orgDownOnMask = false

const frozenDrawerOpen = ref(false)
const frozenDrawerLoading = ref(false)
const frozenDrawerError = ref('')
const frozenItems = ref([])
const frozenScope = ref('merchant')
const frozenDrawerCloseRef = ref(null)
const frozenDrawerPanelRef = ref(null)
let frozenSeq = 0
let frozenCtrl = null
let frozenUnlockScroll = null
let frozenUnregisterEsc = null
let frozenUnregisterTrap = null
let frozenPrevFocusEl = null
let frozenDownOnMask = false

let overviewSeq = 0
let overviewCtrl = null
let wdSeq = 0
let wdCtrl = null
let perSeq = 0
let perCtrl = null
let drawerSeq = 0
let drawerCtrl = null
let unmounted = false
let unlockScroll = null
let unregisterEsc = null
let unregisterTrap = null
let prevFocusEl = null
let downOnMask = false

const CHANNEL_OPTIONS = [
  { value: 'all', label: '全部渠道' },
  { value: 'abc', label: '农行新版' },
  { value: 'llpay', label: '连连支付' }
]
const LEDGER_STATUS_OPTIONS = [
  { value: 'all', label: '全部状态' },
  { value: 'balanced', label: '账实平账' },
  { value: 'pending', label: '提款在途' },
  { value: 'diff', label: '差异预警' }
]
const WD_STATUS_OPTIONS = [
  { value: 'all', label: '全部状态' },
  { value: 'paid', label: '已打款' },
  { value: 'processing', label: '在途冻结' },
  { value: 'closed', label: '已拒绝/失败/取消' }
]
const SORT_OPTIONS = [
  { value: 'available_balance', label: '账面可提余额' },
  { value: 'net_receivable', label: '应结算净入账' },
  { value: 'paid_amount', label: '已提款总额' },
  { value: 'frozen_amount', label: '在途冻结金额' },
  { value: 'payout_rate', label: '提款完成率' },
  { value: 'diff_amount', label: '差异金额' },
  { value: 'order_count', label: '订单笔数' }
]
const PERIOD_SORT_OPTIONS = [
  { value: 'gross_gmv', label: '订单总金额(GMV)' },
  { value: 'net_receivable', label: '应结算净入账' },
  { value: 'paid_amount', label: '当期已结算' },
  { value: 'frozen_amount', label: '在途冻结' },
  { value: 'net_diff', label: '当期净差额' },
  { value: 'payout_rate', label: '结算率' },
  { value: 'order_count', label: '订单笔数' }
]

const kpi = computed(() => data.value?.kpi || {})
const legacyAbc = computed(() => data.value?.legacy_abc || {})
const platformFee = computed(() => data.value?.platform_fee_summary || null)
const allOrgBalances = computed(() => data.value?.unwithdrawn_by_org || [])
const filteredOrgBalances = computed(() => {
  const kw = orgDrawerQ.value.trim().toLowerCase()
  return allOrgBalances.value.filter(o => {
    if (orgOnlyPositive.value && !(o.total_available > 0)) return false
    if (!kw) return true
    return `${o.group_id} ${o.group_name}`.toLowerCase().includes(kw)
  })
})
const orgTotals = computed(() => {
  let abc = 0
  let llpay = 0
  let total = 0
  let posCount = 0
  for (const o of allOrgBalances.value) {
    abc += Number(o.abc_available || 0)
    llpay += Number(o.llpay_available || 0)
    total += Number(o.total_available || 0)
    if (o.total_available > 0) posCount += 1
  }
  return { abc, llpay, total, posCount }
})

const frozenSummary = computed(() => {
  let merchantAmt = 0
  let merchantCnt = 0
  let abcAmt = 0
  let abcCnt = 0
  let llpayAmt = 0
  let llpayCnt = 0
  let platformAmt = 0
  let platformCnt = 0
  for (const w of frozenItems.value) {
    const amt = Number(w.actual_amount ?? w.draw_money ?? 0)
    if (Number(w.group_id || 0) <= 0) {
      platformAmt += amt
      platformCnt += 1
    } else {
      merchantAmt += amt
      merchantCnt += 1
      if (w.channel === 'abc') { abcAmt += amt; abcCnt += 1 }
      else { llpayAmt += amt; llpayCnt += 1 }
    }
  }
  return { merchantAmt, merchantCnt, abcAmt, abcCnt, llpayAmt, llpayCnt, platformAmt, platformCnt }
})
const frozenDisplayItems = computed(() => {
  if (frozenScope.value === 'all') return frozenItems.value
  return frozenItems.value.filter(w => Number(w.group_id || 0) > 0)
})
const rows = computed(() => data.value?.items || [])
const ledgerTotal = computed(() => Number(data.value?.total_rows ?? rows.value.length))
const ledgerTotalPages = computed(() => Math.max(1, Math.ceil(ledgerTotal.value / ledgerPageSize.value)))
const perRows = computed(() => perData.value?.items || [])
const perTotal = computed(() => Number(perData.value?.total_rows ?? perRows.value.length))
const perTotalPages = computed(() => Math.max(1, Math.ceil(perTotal.value / perPageSize.value)))
const wdTotalPages = computed(() => Math.max(1, Math.ceil((wdData.value.total || 0) / wdPageSize.value)))
const wdTabCount = computed(() => wdLoaded.value ? Number(wdData.value.total || 0) : (data.value?.tab_counts?.withdrawals ?? null))
const perTabCount = computed(() => perData.value ? Number(perData.value.total_rows ?? 0) : (data.value?.tab_counts?.periods ?? null))
const drawerTotalPages = computed(() => Math.max(1, Math.ceil((drawerData.value?.withdrawals?.total || 0) / 20)))

function buildPageList(cur, total) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1)
  const list = [1]
  const start = Math.max(2, cur - 1)
  const end = Math.min(total - 1, cur + 1)
  if (start > 2) list.push('…')
  for (let i = start; i <= end; i += 1) list.push(i)
  if (end < total - 1) list.push('…')
  list.push(total)
  return list
}
const ledgerPages = computed(() => buildPageList(ledgerPage.value, ledgerTotalPages.value))
const wdPages = computed(() => buildPageList(wdPage.value, wdTotalPages.value))
const perPages = computed(() => buildPageList(perPage.value, perTotalPages.value))

function buildOverviewParams() {
  return {
    channel: channel.value,
    status: status.value,
    q: appliedQ.value,
    sort_by: sortBy.value,
    sort_dir: sortDir.value,
    trend_months: trendMonths.value,
    page: ledgerPage.value,
    page_size: ledgerPageSize.value
  }
}

async function loadOverview() {
  const mySeq = ++overviewSeq
  if (overviewCtrl) { try { overviewCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  overviewCtrl = ctrl
  loading.value = true
  error.value = ''
  try {
    const r = await api.getReconciliationOverview(buildOverviewParams(), ctrl?.signal)
    if (mySeq !== overviewSeq || unmounted) return
    data.value = r.data
    if (r.data?.page) ledgerPage.value = Number(r.data.page)
  } catch (e) {
    if (mySeq !== overviewSeq || unmounted || e?.name === 'AbortError') return
    error.value = e.message || '加载失败'
  } finally {
    if (mySeq === overviewSeq && !unmounted) {
      if (overviewCtrl === ctrl) overviewCtrl = null
      loading.value = false
    }
  }
}

async function loadWithdrawals() {
  const mySeq = ++wdSeq
  if (wdCtrl) { try { wdCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  wdCtrl = ctrl
  wdLoading.value = true
  wdError.value = ''
  try {
    const params = {
      channel: wdChannel.value,
      status: wdStatus.value,
      q: wdAppliedQ.value,
      page: wdPage.value,
      page_size: wdPageSize.value
    }
    if (wdAppliedStart.value && wdAppliedEnd.value) {
      params.start = wdAppliedStart.value
      params.end = wdAppliedEnd.value
    }
    const r = await api.getReconciliationWithdrawals(params, ctrl?.signal)
    if (mySeq !== wdSeq || unmounted) return
    wdData.value = r.data
    wdLoaded.value = true || { items: [], total: 0, page: wdPage.value, page_size: wdPageSize.value }
  } catch (e) {
    if (mySeq !== wdSeq || unmounted || e?.name === 'AbortError') return
    wdError.value = e.message || '提款记录加载失败'
  } finally {
    if (mySeq === wdSeq && !unmounted) {
      if (wdCtrl === ctrl) wdCtrl = null
      wdLoading.value = false
    }
  }
}

async function loadDrawer() {
  if (!drawerOpen.value) return
  const mySeq = ++drawerSeq
  if (drawerCtrl) { try { drawerCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  drawerCtrl = ctrl
  drawerLoading.value = true
  drawerError.value = ''
  try {
    const r = await api.getReconciliationGroupDetail(
      drawerTarget.value.group_id,
      { channel: drawerTarget.value.channel, page: drawerPage.value, page_size: 20 },
      ctrl?.signal
    )
    if (mySeq !== drawerSeq || unmounted) return
    drawerData.value = r.data
  } catch (e) {
    if (mySeq !== drawerSeq || unmounted || e?.name === 'AbortError') return
    drawerError.value = e.message || '明细加载失败'
  } finally {
    if (mySeq === drawerSeq && !unmounted) {
      if (drawerCtrl === ctrl) drawerCtrl = null
      drawerLoading.value = false
    }
  }
}

async function loadPeriods() {
  const mySeq = ++perSeq
  if (perCtrl) { try { perCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  perCtrl = ctrl
  perLoading.value = true
  perError.value = ''
  try {
    const r = await api.getReconciliationPeriods({
      granularity: perGranularity.value,
      period: perSelected.value,
      channel: perChannel.value,
      q: perAppliedQ.value,
      sort_by: perSortBy.value,
      sort_dir: perSortDir.value,
      page: perPage.value,
      page_size: perPageSize.value
    }, ctrl?.signal)
    if (mySeq !== perSeq || unmounted) return
    perData.value = r.data
    if (r.data?.page) perPage.value = Number(r.data.page)
  } catch (e) {
    if (mySeq !== perSeq || unmounted || e?.name === 'AbortError') return
    perError.value = e.message || '周期结算汇总加载失败'
  } finally {
    if (mySeq === perSeq && !unmounted) {
      if (perCtrl === ctrl) perCtrl = null
      perLoading.value = false
    }
  }
}

function switchGranularity(g) {
  if (perGranularity.value === g) return
  perGranularity.value = g
  perSelected.value = 'all'
  perPage.value = 1
  loadPeriods()
}

function selectPeriodRow(pk) {
  perSelected.value = perSelected.value === pk ? 'all' : pk
  perPage.value = 1
  loadPeriods()
}

function applyPerFilters() {
  perAppliedQ.value = perQ.value.trim()
  perPage.value = 1
  loadPeriods()
}

function onPerFilterChange() {
  perPage.value = 1
  loadPeriods()
}

function togglePerSortDir() {
  perSortDir.value = perSortDir.value === 'desc' ? 'asc' : 'desc'
  perPage.value = 1
  loadPeriods()
}

function goPerPage(p) {
  const next = Math.max(1, Math.min(p, perTotalPages.value))
  if (next === perPage.value) return
  perPage.value = next
  loadPeriods()
}

function onPerPageSize(e) {
  perPageSize.value = Number(e.target.value)
  perPage.value = 1
  loadPeriods()
}

async function exportPeriods() {
  if (exporting.value) return
  exporting.value = 'periods'
  try {
    const extra = `&granularity=${encodeURIComponent(perGranularity.value)}&period=${encodeURIComponent(perSelected.value)}&channel=${encodeURIComponent(perChannel.value)}&q=${encodeURIComponent(perAppliedQ.value)}`
    await api.downloadExport('reconciliation_periods', 365, null, null, extra)
    showToast('周期结算汇总已开始下载', 'ok')
  } catch (err) {
    showToast(err.message || '导出失败', 'error')
  } finally {
    exporting.value = ''
  }
}

function switchTab(tab) {
  activeTab.value = tab
  if (tab === 'withdrawals' && !wdData.value.items.length && !wdLoading.value) {
    loadWithdrawals()
  }
  if (tab === 'periods' && !perData.value && !perLoading.value) {
    loadPeriods()
  }
}

function applyLedgerFilters() {
  appliedQ.value = q.value.trim()
  ledgerPage.value = 1
  loadOverview()
}

function onLedgerFilterChange() {
  ledgerPage.value = 1
  loadOverview()
}

function goLedgerPage(p) {
  const next = Math.max(1, Math.min(p, ledgerTotalPages.value))
  if (next === ledgerPage.value) return
  ledgerPage.value = next
  loadOverview()
}

function onLedgerPageSize(e) {
  ledgerPageSize.value = Number(e.target.value)
  ledgerPage.value = 1
  loadOverview()
}

function toggleDiffFilter() {
  status.value = status.value === 'diff' ? 'all' : 'diff'
  activeTab.value = 'ledger'
  ledgerPage.value = 1
  loadOverview()
}

function toggleSortDir() {
  sortDir.value = sortDir.value === 'desc' ? 'asc' : 'desc'
  ledgerPage.value = 1
  loadOverview()
}

function changeTrendMonths(m) {
  if (trendMonths.value === m) return
  trendMonths.value = m
  loadOverview()
}

function refreshAll() {
  loadOverview()
  if (activeTab.value === 'withdrawals') loadWithdrawals()
  if (activeTab.value === 'periods') loadPeriods()
  if (drawerOpen.value) loadDrawer()
}

function applyWdFilters() {
  wdDateError.value = ''
  const s = wdStart.value.trim()
  const e = wdEnd.value.trim()
  if ((s && !e) || (!s && e)) {
    wdDateError.value = '请同时填写开始日期和结束日期'
    return
  }
  if (s && e) {
    if (!isValidDateStr(s) || !isValidDateStr(e)) {
      wdDateError.value = '日期格式无效，请重新选择'
      return
    }
    if (s > e) {
      wdDateError.value = '开始日期不能晚于结束日期'
      return
    }
  }
  wdAppliedQ.value = wdQ.value.trim()
  wdAppliedStart.value = s
  wdAppliedEnd.value = e
  wdPage.value = 1
  loadWithdrawals()
}

function resetWdFilters() {
  wdChannel.value = 'all'
  wdStatus.value = 'all'
  wdQ.value = ''
  wdAppliedQ.value = ''
  wdStart.value = ''
  wdEnd.value = ''
  wdAppliedStart.value = ''
  wdAppliedEnd.value = ''
  wdDateError.value = ''
  wdPage.value = 1
  loadWithdrawals()
}

function goWdPage(p) {
  const next = Math.max(1, Math.min(p, wdTotalPages.value))
  if (next === wdPage.value) return
  wdPage.value = next
  loadWithdrawals()
}

function onWdPageSize(e) {
  wdPageSize.value = Number(e.target.value)
  wdPage.value = 1
  loadWithdrawals()
}

function openDetail(row) {
  drawerTarget.value = {
    group_id: row.group_id,
    group_name: row.group_name,
    channel: row.channel,
    channel_label: row.channel_label
  }
  drawerData.value = null
  drawerError.value = ''
  drawerPage.value = 1
  if (!drawerOpen.value) {
    prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    drawerOpen.value = true
    if (!unlockScroll) unlockScroll = lockBodyScroll()
    if (!unregisterEsc) unregisterEsc = registerEscHandler(closeDrawer)
    if (!unregisterTrap) unregisterTrap = createFocusTrap(() => drawerPanelRef.value)
    nextTick(() => drawerCloseRef.value?.focus())
  }
  loadDrawer()
}

function closeDrawer() {
  drawerOpen.value = false
  drawerSeq += 1
  if (drawerCtrl) { try { drawerCtrl.abort() } catch (_) {}; drawerCtrl = null }
  if (unregisterTrap) { unregisterTrap(); unregisterTrap = null }
  if (unregisterEsc) { unregisterEsc(); unregisterEsc = null }
  if (unlockScroll) { unlockScroll(); unlockScroll = null }
  if (prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
    try { prevFocusEl.focus() } catch (_) {}
  }
  prevFocusEl = null
}

function onMaskMouseDown(e) { downOnMask = e.target === e.currentTarget }
function onMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeDrawer()
}

function openOrgDrawer() {
  if (!orgDrawerOpen.value) {
    if (drawerOpen.value) closeDrawer()
    orgPrevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    orgDrawerOpen.value = true
    if (!orgUnlockScroll) orgUnlockScroll = lockBodyScroll()
    if (!orgUnregisterEsc) orgUnregisterEsc = registerEscHandler(closeOrgDrawer)
    if (!orgUnregisterTrap) orgUnregisterTrap = createFocusTrap(() => orgDrawerPanelRef.value)
    nextTick(() => orgDrawerCloseRef.value?.focus())
  }
}

function closeOrgDrawer() {
  orgDrawerOpen.value = false
  if (orgUnregisterTrap) { orgUnregisterTrap(); orgUnregisterTrap = null }
  if (orgUnregisterEsc) { orgUnregisterEsc(); orgUnregisterEsc = null }
  if (orgUnlockScroll) { orgUnlockScroll(); orgUnlockScroll = null }
  if (orgPrevFocusEl?.isConnected && typeof orgPrevFocusEl.focus === 'function') {
    try { orgPrevFocusEl.focus() } catch (_) {}
  }
  orgPrevFocusEl = null
}

function onOrgMaskMouseDown(e) { orgDownOnMask = e.target === e.currentTarget }
function onOrgMaskClick(e) {
  const shouldClose = orgDownOnMask && e.target === e.currentTarget
  orgDownOnMask = false
  if (shouldClose) closeOrgDrawer()
}

function openOrgChannelDetail(org, ch) {
  closeOrgDrawer()
  openDetail({
    group_id: org.group_id,
    group_name: org.group_name,
    channel: ch,
    channel_label: ch === 'abc' ? '农行新版' : '连连支付'
  })
}

async function loadFrozenWithdrawals() {
  const mySeq = ++frozenSeq
  if (frozenCtrl) { try { frozenCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  frozenCtrl = ctrl
  frozenDrawerLoading.value = true
  frozenDrawerError.value = ''
  try {
    const r = await api.getReconciliationWithdrawals({
      channel: channel.value,
      status: 'processing',
      page: 1,
      page_size: 200
    }, ctrl?.signal)
    if (mySeq !== frozenSeq || unmounted) return
    frozenItems.value = r.data?.items || []
  } catch (e) {
    if (mySeq !== frozenSeq || unmounted || e?.name === 'AbortError') return
    frozenDrawerError.value = e.message || '在途提款单加载失败'
  } finally {
    if (mySeq === frozenSeq && !unmounted) {
      if (frozenCtrl === ctrl) frozenCtrl = null
      frozenDrawerLoading.value = false
    }
  }
}

function openFrozenDrawer() {
  if (!frozenDrawerOpen.value) {
    if (drawerOpen.value) closeDrawer()
    if (orgDrawerOpen.value) closeOrgDrawer()
    frozenPrevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    frozenDrawerOpen.value = true
    if (!frozenUnlockScroll) frozenUnlockScroll = lockBodyScroll()
    if (!frozenUnregisterEsc) frozenUnregisterEsc = registerEscHandler(closeFrozenDrawer)
    if (!frozenUnregisterTrap) frozenUnregisterTrap = createFocusTrap(() => frozenDrawerPanelRef.value)
    nextTick(() => frozenDrawerCloseRef.value?.focus())
  }
  loadFrozenWithdrawals()
}

function closeFrozenDrawer() {
  frozenDrawerOpen.value = false
  frozenSeq += 1
  if (frozenCtrl) { try { frozenCtrl.abort() } catch (_) {}; frozenCtrl = null }
  if (frozenUnregisterTrap) { frozenUnregisterTrap(); frozenUnregisterTrap = null }
  if (frozenUnregisterEsc) { frozenUnregisterEsc(); frozenUnregisterEsc = null }
  if (frozenUnlockScroll) { frozenUnlockScroll(); frozenUnlockScroll = null }
  if (frozenPrevFocusEl?.isConnected && typeof frozenPrevFocusEl.focus === 'function') {
    try { frozenPrevFocusEl.focus() } catch (_) {}
  }
  frozenPrevFocusEl = null
}

function onFrozenMaskMouseDown(e) { frozenDownOnMask = e.target === e.currentTarget }
function onFrozenMaskClick(e) {
  const shouldClose = frozenDownOnMask && e.target === e.currentTarget
  frozenDownOnMask = false
  if (shouldClose) closeFrozenDrawer()
}

function openFrozenOrgDetail(w) {
  if (Number(w.group_id || 0) <= 0) return
  closeFrozenDrawer()
  openDetail({
    group_id: w.group_id,
    group_name: w.group_name,
    channel: w.channel,
    channel_label: w.channel_label
  })
}

function goWithdrawalsProcessing() {
  closeFrozenDrawer()
  wdChannel.value = channel.value
  wdStatus.value = 'processing'
  wdPage.value = 1
  activeTab.value = 'withdrawals'
  loadWithdrawals()
}

function stayDaysInfo(createdAt) {
  if (!createdAt || String(createdAt).startsWith('0000')) return { text: '时间未知', warn: false }
  const d = new Date(String(createdAt).replace(' ', 'T'))
  if (Number.isNaN(d.getTime())) return { text: '', warn: false }
  const diffMs = Math.max(0, Date.now() - d.getTime())
  const hours = Math.floor(diffMs / 3600000)
  if (hours < 24) return { text: hours < 1 ? '刚刚申请' : `已停留 ${hours} 小时`, warn: false }
  const days = Math.floor(hours / 24)
  return { text: `已停留 ${days} 天`, warn: days >= 2 }
}

async function copyWithdrawNo(no) {
  if (!no) return
  try {
    await navigator.clipboard.writeText(no)
    showToast(`已复制单号 ${no}`, 'ok')
  } catch (_) {
    showToast('复制失败，请手动选中复制', 'error')
  }
}

function goDrawerPage(p) {
  const next = Math.max(1, Math.min(p, drawerTotalPages.value))
  if (next === drawerPage.value) return
  drawerPage.value = next
  loadDrawer()
}

async function exportLedger() {
  if (exporting.value) return
  exporting.value = 'ledger'
  try {
    const extra = `&channel=${encodeURIComponent(channel.value)}&status=${encodeURIComponent(status.value)}&q=${encodeURIComponent(appliedQ.value)}`
    await api.downloadExport('reconciliation', 365, null, null, extra)
    showToast('资金对账台账已开始下载', 'ok')
  } catch (e) {
    showToast(e.message || '导出失败', 'error')
  } finally {
    exporting.value = ''
  }
}

async function exportWithdrawals() {
  if (exporting.value) return
  exporting.value = 'wd'
  try {
    const extra = `&channel=${encodeURIComponent(wdChannel.value)}&status=${encodeURIComponent(wdStatus.value)}&q=${encodeURIComponent(wdAppliedQ.value)}`
    const s = wdAppliedStart.value || null
    const e = wdAppliedEnd.value || null
    await api.downloadExport('reconciliation_withdrawals', 365, s, e, extra)
    showToast('提款记录明细已开始下载', 'ok')
  } catch (err) {
    showToast(err.message || '导出失败', 'error')
  } finally {
    exporting.value = ''
  }
}

const structureOption = computed(() => {
  const list = data.value?.charts?.top_structure || []
  const labels = list.map(it => it.label)
  return {
    tooltip: {
      ...BASE_TOOLTIP,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter(params) {
        if (!Array.isArray(params) || !params.length) return ''
        const lines = [`<div style="font-weight:600;margin-bottom:4px;">${escapeHtml(params[0].axisValue)}</div>`]
        for (const p of params) {
          lines.push(`<div>${p.marker}${escapeHtml(p.seriesName)}：<b>${escapeHtml(fmtMoneyFull(p.value))}</b></div>`)
        }
        return lines.join('')
      }
    },
    legend: topLegend(['已提款', '可提余额', '在途冻结']),
    grid: cartesianGrid(34, 16),
    xAxis: categoryAxis(labels, {
      axisLabel: {
        color: CHART_COLORS.slate,
        fontSize: 11,
        width: 88,
        overflow: 'truncate',
        hideOverlap: false,
        interval: 0,
        rotate: list.length > 5 ? 20 : 0
      }
    }),
    yAxis: valueAxis({ formatter: v => fmtMoney(v) }),
    series: [
      barSeries('已提款', list.map(it => it.paid_amount), {
        stack: 'funds',
        color: CHART_COLORS.successLight,
        itemStyle: { color: CHART_COLORS.successLight, borderRadius: 0 }
      }),
      barSeries('可提余额', list.map(it => it.available_balance), {
        stack: 'funds',
        color: CHART_COLORS.primary,
        itemStyle: { color: CHART_COLORS.primary, borderRadius: 0 }
      }),
      barSeries('在途冻结', list.map(it => it.frozen_amount), {
        stack: 'funds',
        color: CHART_COLORS.warnLine,
        itemStyle: { color: CHART_COLORS.warnLine, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      })
    ]
  }
})

const trendOption = computed(() => {
  const list = data.value?.charts?.monthly_trend || []
  return {
    tooltip: {
      ...BASE_TOOLTIP,
      trigger: 'axis',
      formatter(params) {
        if (!Array.isArray(params) || !params.length) return ''
        const lines = [`<div style="font-weight:600;margin-bottom:4px;">${escapeHtml(params[0].axisValue)}</div>`]
        for (const p of params) {
          lines.push(`<div>${p.marker}${escapeHtml(p.seriesName)}：<b>${escapeHtml(fmtMoneyFull(p.value))}</b></div>`)
        }
        return lines.join('')
      }
    },
    legend: topLegend(['应结算净入账', '实际已打款']),
    grid: cartesianGrid(34, 18),
    xAxis: categoryAxis(list.map(it => it.month)),
    yAxis: valueAxis({ formatter: v => fmtMoney(v) }),
    series: [
      lineSeries('应结算净入账', list.map(it => it.net_receivable), {
        color: CHART_COLORS.primary,
        area: true
      }),
      lineSeries('实际已打款', list.map(it => it.paid_amount), {
        color: CHART_COLORS.success,
        dashed: false
      })
    ]
  }
})

function statusBadgeClass(st) {
  if (st === 'diff') return 'badge-err'
  if (st === 'pending') return 'badge-warn'
  if (st === 'closed') return 'badge-neutral'
  return 'badge-ok'
}

function progressRatio(row) {
  if (!row || !Number.isFinite(Number(row.payout_rate))) return 0
  return Math.max(0, Math.min(1, Number(row.payout_rate) / 100))
}

onMounted(() => {
  loadOverview()
})

onUnmounted(() => {
  unmounted = true
  overviewSeq += 1
  wdSeq += 1
  perSeq += 1
  drawerSeq += 1
  if (overviewCtrl) { try { overviewCtrl.abort() } catch (_) {}; overviewCtrl = null }
  if (wdCtrl) { try { wdCtrl.abort() } catch (_) {}; wdCtrl = null }
  if (perCtrl) { try { perCtrl.abort() } catch (_) {}; perCtrl = null }
  if (drawerCtrl) { try { drawerCtrl.abort() } catch (_) {}; drawerCtrl = null }
  if (drawerOpen.value) closeDrawer()
  if (orgDrawerOpen.value) closeOrgDrawer()
  if (frozenDrawerOpen.value) closeFrozenDrawer()
})
</script>

<template>
  <div class="analytics-page">
    <Transition name="slide-down">
      <div v-if="error" class="error-banner" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="btn-mini" @click="loadOverview">重试</button>
      </div>
    </Transition>

    <div class="card range-bar recon-toolbar">
      <div class="recon-head-info">
        <span class="rl"><Icon name="wallet" :size="15" />资金对账中心</span>
        <span class="scope-pill">分账口径 · 全量累计</span>
        <span class="range-period mono">{{ data?.orders_updated_at ? `订单宽表 ${data.orders_updated_at} · 提款实时` : (data?.as_of ? `实时查询 ${data.as_of}` : '农行新版 + 连连分账（已剔除旧版农行）') }}</span>
      </div>
      <div class="range-actions">
        <button type="button" class="btn-outline" :disabled="loading || wdLoading || perLoading" @click="refreshAll">
          <Icon name="refresh" :size="13" :class="{ 'spin-icon': loading || wdLoading || perLoading }" />{{ loading || wdLoading || perLoading ? '刷新中…' : '刷新' }}
        </button>
        <button type="button" class="btn-outline" :disabled="Boolean(exporting)" @click="exportLedger">
          <Icon name="download" :size="13" />{{ exporting === 'ledger' ? '导出中…' : '导出台账' }}
        </button>
        <button type="button" class="btn-outline" :disabled="Boolean(exporting)" @click="exportWithdrawals">
          <Icon name="download" :size="13" />{{ exporting === 'wd' ? '导出中…' : '导出提款明细' }}
        </button>
      </div>
    </div>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="!data && !error" key="recon-skel" class="page-stack">
        <div class="kpi-grid recon-kpi-grid">
          <SkeletonBlock preset="kpi" :count="6" />
        </div>
        <SkeletonBlock preset="charts2" height="290px" />
        <SkeletonBlock preset="table" :count="6" />
      </div>

      <div v-else-if="data" key="recon-body" class="analytics-body" :class="{ 'is-refetching': loading }">
        <div class="kpi-grid recon-kpi-grid">
          <KpiCard
            label="累计应结算净入账"
            icon="wallet"
            :value="kpi.total_receivable || 0"
            prefix="¥"
            :decimals="2"
            :caption="`已担保 ¥${fmtMoney(kpi.total_guaranteed || 0)} · ${fmtNum(kpi.total_orders || 0)} 笔`"
            :stagger-index="0"
          />
          <KpiCard
            label="累计已提款总额"
            icon="check"
            :value="kpi.total_paid || 0"
            prefix="¥"
            :decimals="2"
            :caption="`提款完成率 ${fmtPct(kpi.payout_rate || 0)}`"
            :stagger-index="1"
          />
          <KpiCard
            label="账面可提余额"
            icon="receipt"
            tone="primary"
            interactive
            :value="kpi.total_available || 0"
            prefix="¥"
            :decimals="2"
            :caption="`${fmtNum(kpi.orgs_with_balance ?? kpi.groups_with_balance ?? 0)} 个组织 · ${fmtNum(kpi.groups_with_balance || 0)} 个渠道 · 点击查看明细`"
            :stagger-index="2"
            @click="openOrgDrawer"
          />
          <KpiCard
            label="在途 / 冻结金额"
            icon="clock"
            interactive
            :value="kpi.total_frozen || 0"
            prefix="¥"
            :decimals="2"
            :caption="`${fmtNum(kpi.frozen_count || 0)} 笔在途提款 · 点击查看单据`"
            :stagger-index="3"
            @click="openFrozenDrawer"
          />
          <KpiCard
            label="账实差异预警"
            icon="alert"
            :value="kpi.diff_group_count || 0"
            unit=" 项"
            :danger="(kpi.diff_group_count || 0) > 0"
            :pulse="(kpi.diff_group_count || 0) > 0"
            interactive
            :active="status === 'diff'"
            :caption="(kpi.diff_group_count || 0) > 0 ? `差异额 ¥${fmtMoney(kpi.diff_total_amount || 0)} · 点击筛选` : '账实一致'"
            :stagger-index="4"
            @click="toggleDiffFilter"
          />
          <KpiCard
            label="已剔除旧版农行"
            icon="info"
            badge="未纳入"
            badge-tone="neutral"
            tone="neutral"
            :value="legacyAbc.gross_gmv || 0"
            prefix="¥"
            :decimals="2"
            :caption="`${fmtNum(legacyAbc.order_count || 0)} 笔 · 退款 ¥${fmtMoney(legacyAbc.refund_total || 0)}`"
            :stagger-index="5"
          />
        </div>

        <div v-if="platformFee && (platformFee.paid_amount > 0 || platformFee.frozen_amount > 0 || platformFee.receivable_fee > 0)" class="card platform-fee-strip">
          <div class="pf-title"><Icon name="info" :size="14" />平台 1% 服务费账户（已从商户台账拆出，不计入差异预警）</div>
          <div class="pf-metrics mono">
            <span>应收服务费参考 <b>{{ fmtMoneyFull(platformFee.receivable_fee) }}</b></span>
            <span>平台已提款 <b class="amt-bal">{{ fmtMoneyFull(platformFee.paid_amount) }}</b>（{{ fmtNum(platformFee.paid_count || 0) }} 笔）</span>
            <span>在途冻结 <b>{{ fmtMoneyFull(platformFee.frozen_amount) }}</b>（{{ fmtNum(platformFee.pending_count || 0) }} 笔）</span>
          </div>
        </div>

        <div class="two-col">
          <div class="card chart-card">
            <div class="chart-head">
              <div class="card-title"><Icon name="chart" :size="16" />Top 8 组织渠道资金结构</div>
              <span class="meta-right">已提款 / 可提余额 / 在途冻结</span>
            </div>
            <EChart
              :option="structureOption"
              :empty="!(data.charts?.top_structure || []).length"
              height="280px"
              mobile-height="240px"
              name="资金对账-Top8资金结构"
            />
          </div>

          <div class="card chart-card">
            <div class="chart-head">
              <div class="card-title"><Icon name="calendar" :size="16" />入账与提款月度趋势</div>
              <div class="seg-track" role="group" aria-label="趋势月份切换">
                <button type="button" class="seg-btn" :class="{ active: trendMonths === 6 }" :aria-pressed="trendMonths === 6" @click="changeTrendMonths(6)">近6月</button>
                <button type="button" class="seg-btn" :class="{ active: trendMonths === 12 }" :aria-pressed="trendMonths === 12" @click="changeTrendMonths(12)">近12月</button>
              </div>
            </div>
            <EChart
              :option="trendOption"
              :empty="!(data.charts?.monthly_trend || []).length"
              height="280px"
              mobile-height="240px"
              name="资金对账-入账提款趋势"
            />
          </div>
        </div>

        <div class="card">
          <div class="recon-tab-bar">
            <div class="seg-track" role="tablist" aria-label="对账视图切换">
              <button
                type="button"
                role="tab"
                class="seg-btn"
                :class="{ active: activeTab === 'ledger' }"
                :aria-selected="activeTab === 'ledger'"
                @click="switchTab('ledger')"
              >组织渠道资金台账 <span class="tab-count mono">{{ data.total_rows || 0 }}</span></button>
              <button
                type="button"
                role="tab"
                class="seg-btn"
                :class="{ active: activeTab === 'withdrawals' }"
                :aria-selected="activeTab === 'withdrawals'"
                @click="switchTab('withdrawals')"
              >提款记录明细 <span v-if="wdTabCount !== null" class="tab-count mono">{{ wdTabCount }}</span></button>
              <button
                type="button"
                role="tab"
                class="seg-btn"
                :class="{ active: activeTab === 'periods' }"
                :aria-selected="activeTab === 'periods'"
                @click="switchTab('periods')"
              >学期 / 年度结算 <span v-if="perTabCount !== null" class="tab-count mono">{{ perTabCount }}</span></button>
            </div>
            <span class="meta-right recon-readonly-tip">只读汇总 · 不含审批操作</span>
          </div>

          <div v-show="activeTab === 'ledger'" class="recon-panel">
            <div class="filter-bar">
              <input
                v-model="q"
                class="ipt filter-search"
                type="search"
                aria-label="搜索组织名称或ID"
                placeholder="搜索组织名称 / ID"
                @keyup.enter="applyLedgerFilters"
              />
              <select v-model="channel" class="ipt" aria-label="筛选渠道" @change="onLedgerFilterChange">
                <option v-for="opt in CHANNEL_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
              <select v-model="status" class="ipt" aria-label="筛选对账状态" @change="onLedgerFilterChange">
                <option v-for="opt in LEDGER_STATUS_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
              <select v-model="sortBy" class="ipt" aria-label="选择排序字段" @change="onLedgerFilterChange">
                <option v-for="opt in SORT_OPTIONS" :key="opt.value" :value="opt.value">按{{ opt.label }}</option>
              </select>
              <button type="button" class="btn-outline sort-dir-btn" :aria-label="sortDir === 'desc' ? '当前降序，点击切换升序' : '当前升序，点击切换降序'" @click="toggleSortDir">
                {{ sortDir === 'desc' ? '降序 ↓' : '升序 ↑' }}
              </button>
              <button type="button" class="btn-primary-sm" @click="applyLedgerFilters">查询</button>
            </div>

            <div class="table-scroll">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>组织 / 渠道</th>
                    <th class="num">订单笔数</th>
                    <th class="num">应结算净入账</th>
                    <th class="num">已担保净入账</th>
                    <th class="num">已提款总额</th>
                    <th class="num">在途冻结</th>
                    <th class="num">账面可提余额</th>
                    <th>提款进度</th>
                    <th class="num">差异金额</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!rows.length">
                    <td colspan="11" class="table-empty">
                      <EmptyState compact title="暂无符合条件的组织渠道记录" description="可调整筛选条件后重试" />
                    </td>
                  </tr>
                  <tr v-for="row in rows" :key="`${row.group_id}-${row.channel}`" :class="{ 'row-diff': row.status === 'diff' }">
                    <td>
                      <div class="org-cell">
                        <span class="org-name" :title="row.group_name">{{ row.group_name }}</span>
                        <span class="org-meta">
                          <span class="mono">ID {{ row.group_id }}</span>
                          <span class="ch-tag" :class="row.channel === 'abc' ? 'ch-abc' : 'ch-llpay'">{{ row.channel_label }}</span>
                        </span>
                      </div>
                    </td>
                    <td class="num mono">{{ fmtNum(row.order_count) }}</td>
                    <td class="num mono">{{ fmtMoneyFull(row.net_receivable) }}</td>
                    <td class="num mono muted-cell">{{ fmtMoneyFull(row.guaranteed_receivable) }}</td>
                    <td class="num mono">{{ fmtMoneyFull(row.paid_amount) }}</td>
                    <td class="num mono">{{ fmtMoneyFull(row.frozen_amount) }}</td>
                    <td class="num mono" :class="row.available_balance < 0 ? 'amt-neg' : 'amt-bal'">{{ fmtMoneyFull(row.available_balance) }}</td>
                    <td>
                      <div class="prog-cell">
                        <div class="prog-track">
                          <div class="prog-fill" :style="{ transform: `scaleX(${progressRatio(row)})` }"></div>
                        </div>
                        <span class="mono prog-text">{{ fmtPct(row.payout_rate) }}</span>
                      </div>
                    </td>
                    <td class="num mono" :class="row.status === 'diff' ? 'amt-neg' : 'muted-cell'">
                      {{ row.status === 'diff' ? fmtMoneyFull(row.diff_amount) : '—' }}
                    </td>
                    <td>
                      <span class="status-pill" :class="statusBadgeClass(row.status)" :title="row.diff_reason || row.status_label">{{ row.status_label }}</span>
                    </td>
                    <td>
                      <button type="button" class="btn-mini" @click="openDetail(row)">明细</button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="pager">
              <span>共 <b class="mono">{{ ledgerTotal }}</b> 条 · 每页
                <select class="ipt-small" aria-label="台账每页显示条数" :value="ledgerPageSize" @change="onLedgerPageSize">
                  <option :value="20">20</option>
                  <option :value="50">50</option>
                  <option :value="100">100</option>
                </select> 条
              </span>
              <div class="pager-btns">
                <button type="button" class="btn-mini" :disabled="loading || ledgerPage <= 1" @click="goLedgerPage(ledgerPage - 1)">上一页</button>
                <template v-for="(p, idx) in ledgerPages" :key="typeof p === 'number' ? p : `ld-${idx}`">
                  <span v-if="p === '…'" class="pager-dots">…</span>
                  <button v-else type="button" class="btn-mini pager-num" :class="{ active: p === ledgerPage }" :disabled="loading" @click="goLedgerPage(p)">{{ p }}</button>
                </template>
                <span class="pager-compact mono">{{ ledgerPage }} / {{ ledgerTotalPages }}</span>
                <button type="button" class="btn-mini" :disabled="loading || ledgerPage >= ledgerTotalPages" @click="goLedgerPage(ledgerPage + 1)">下一页</button>
              </div>
            </div>
          </div>

          <div v-show="activeTab === 'withdrawals'" class="recon-panel">
            <div class="filter-bar">
              <input
                v-model="wdQ"
                class="ipt filter-search"
                type="search"
                aria-label="搜索提款单号、组织、商户号或流水号"
                placeholder="单号 / 组织 / 商户号 / 流水号"
                @keyup.enter="applyWdFilters"
              />
              <select v-model="wdChannel" class="ipt" aria-label="筛选提款渠道" @change="applyWdFilters">
                <option v-for="opt in CHANNEL_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
              <select v-model="wdStatus" class="ipt" aria-label="筛选提款状态" @change="applyWdFilters">
                <option v-for="opt in WD_STATUS_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
              <input v-model="wdStart" class="ipt mono date-ipt" type="date" aria-label="开始日期" />
              <span class="date-sep">至</span>
              <input v-model="wdEnd" class="ipt mono date-ipt" type="date" aria-label="结束日期" />
              <button type="button" class="btn-primary-sm" @click="applyWdFilters">筛选</button>
              <button type="button" class="btn-outline" @click="resetWdFilters">重置</button>
            </div>
            <p class="wd-scope-note">时间筛选仅作用于提款流水与月度趋势，不影响台账累计余额与恒等式校验。</p>
            <div v-if="wdDateError" class="error-banner inline-err" role="alert">{{ wdDateError }}</div>
            <div v-if="wdError" class="error-banner inline-err" role="alert">
              <span>{{ wdError }}</span>
              <button type="button" class="btn-mini" @click="loadWithdrawals">重试</button>
            </div>

            <div v-if="wdLoading && !wdData.items.length" class="wd-skel">
              <SkeletonBlock preset="table" :count="5" />
            </div>
            <div v-else class="table-scroll" :class="{ 'is-refetching': wdLoading }">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>提款单号 / 时间</th>
                    <th>组织 / 渠道</th>
                    <th>商户号 / 脱敏账号</th>
                    <th class="num">申请/订单额</th>
                    <th class="num">实际打款额</th>
                    <th class="num">手续费</th>
                    <th>银行流水号</th>
                    <th>状态</th>
                    <th>说明 / 原因</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!wdData.items.length">
                    <td colspan="9" class="table-empty">
                      <EmptyState compact title="暂无提款记录" description="可调整时间或筛选条件" />
                    </td>
                  </tr>
                  <tr v-for="w in wdData.items" :key="w.source_key">
                    <td>
                      <div class="org-cell">
                        <span class="mono wd-no">{{ w.withdraw_no || '—' }}</span>
                        <span class="org-meta mono">{{ w.created_at || '—' }}</span>
                      </div>
                    </td>
                    <td>
                      <div class="org-cell">
                        <span class="org-name" :title="w.group_name">{{ w.group_name }}</span>
                        <span class="org-meta">
                          <span class="ch-tag" :class="w.channel === 'abc' ? 'ch-abc' : 'ch-llpay'">{{ w.channel_label }}</span>
                        </span>
                      </div>
                    </td>
                    <td>
                      <div class="org-cell">
                        <span class="mono">{{ w.merchant_no || '—' }}</span>
                        <span class="org-meta mono">{{ w.account_mask || '—' }}</span>
                      </div>
                    </td>
                    <td class="num mono">{{ fmtMoneyFull(w.draw_money) }}</td>
                    <td class="num mono">{{ fmtMoneyFull(w.actual_amount) }}</td>
                    <td class="num mono muted-cell">{{ fmtMoneyFull(w.fee_amount) }}</td>
                    <td class="mono">{{ w.order_no || '—' }}</td>
                    <td>
                      <span class="status-pill" :class="statusBadgeClass(w.status === 'paid' ? 'balanced' : (w.status === 'processing' ? 'pending' : 'closed'))">
                        {{ w.raw_status_label }}
                      </span>
                    </td>
                    <td class="reason-cell" :title="w.reason">{{ w.reason || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="pager">
              <span>共 <b class="mono">{{ wdData.total }}</b> 条 · 每页
                <select class="ipt-small" aria-label="每页显示条数" :value="wdPageSize" @change="onWdPageSize">
                  <option :value="20">20</option>
                  <option :value="50">50</option>
                  <option :value="100">100</option>
                </select> 条
              </span>
              <div class="pager-btns">
                <button type="button" class="btn-mini" :disabled="wdLoading || wdPage <= 1" @click="goWdPage(wdPage - 1)">上一页</button>
                <template v-for="(p, idx) in wdPages" :key="typeof p === 'number' ? p : `wd-${idx}`">
                  <span v-if="p === '…'" class="pager-dots">…</span>
                  <button v-else type="button" class="btn-mini pager-num" :class="{ active: p === wdPage }" :disabled="wdLoading" @click="goWdPage(p)">{{ p }}</button>
                </template>
                <span class="pager-compact mono">{{ wdPage }} / {{ wdTotalPages }}</span>
                <button type="button" class="btn-mini" :disabled="wdLoading || wdPage >= wdTotalPages" @click="goWdPage(wdPage + 1)">下一页</button>
              </div>
            </div>
          </div>

          <div v-show="activeTab === 'periods'" class="recon-panel">
            <div class="filter-bar">
              <div class="seg-track" role="group" aria-label="结算周期粒度">
                <button type="button" class="seg-btn" :class="{ active: perGranularity === 'semester' }" :aria-pressed="perGranularity === 'semester'" @click="switchGranularity('semester')">按学期</button>
                <button type="button" class="seg-btn" :class="{ active: perGranularity === 'year' }" :aria-pressed="perGranularity === 'year'" @click="switchGranularity('year')">按自然年</button>
              </div>
              <select v-model="perSelected" class="ipt" aria-label="筛选周期" @change="onPerFilterChange">
                <option value="all">{{ perGranularity === 'semester' ? '全部学期' : '全部年份' }}</option>
                <option v-for="p in (perData?.available_periods || [])" :key="p.key" :value="p.key">{{ p.label }}</option>
              </select>
              <select v-model="perChannel" class="ipt" aria-label="筛选结算渠道" @change="onPerFilterChange">
                <option v-for="opt in CHANNEL_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
              <input
                v-model="perQ"
                class="ipt filter-search"
                type="search"
                aria-label="搜索组织名称或ID"
                placeholder="搜索组织名称 / ID"
                @keyup.enter="applyPerFilters"
              />
              <select v-model="perSortBy" class="ipt" aria-label="选择排序字段" @change="onPerFilterChange">
                <option v-for="opt in PERIOD_SORT_OPTIONS" :key="opt.value" :value="opt.value">按{{ opt.label }}</option>
              </select>
              <button type="button" class="btn-outline sort-dir-btn" :aria-label="perSortDir === 'desc' ? '当前降序，点击切换升序' : '当前升序，点击切换降序'" @click="togglePerSortDir">
                {{ perSortDir === 'desc' ? '降序 ↓' : '升序 ↑' }}
              </button>
              <button type="button" class="btn-primary-sm" @click="applyPerFilters">查询</button>
              <button type="button" class="btn-outline" :disabled="Boolean(exporting)" @click="exportPeriods">
                <Icon name="download" :size="13" />{{ exporting === 'periods' ? '导出中…' : '导出周期报表' }}
              </button>
            </div>
            <p class="wd-scope-note">{{ perData?.scope_label || '按发生时间对照：订单按订单创建时间归属学期（春季 2–7 月 / 秋季 8–次年 1 月）或自然年，已结算按提款单创建时间归属。' }}</p>
            <div v-if="perError" class="error-banner inline-err" role="alert">
              <span>{{ perError }}</span>
              <button type="button" class="btn-mini" @click="loadPeriods">重试</button>
            </div>
            <div v-if="perLoading && !perData" class="wd-skel">
              <SkeletonBlock preset="table" :count="5" />
            </div>
            <template v-else-if="perData">
              <div v-if="perData.period_totals?.length" class="period-summary-wrap table-scroll" :class="{ 'is-refetching': perLoading }">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>{{ perGranularity === 'semester' ? '学期（点击筛选）' : '年份（点击筛选）' }}</th>
                      <th class="num">组织渠道数</th>
                      <th class="num">订单笔数</th>
                      <th class="num">订单总金额 (GMV)</th>
                      <th class="num">应结算净入账</th>
                      <th class="num">当期已结算</th>
                      <th class="num">在途冻结</th>
                      <th class="num">当期净差额</th>
                      <th class="num">当期结算率</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="pt in perData.period_totals"
                      :key="pt.period_key"
                      class="period-sum-row"
                      :class="{ 'is-active': perSelected === pt.period_key }"
                      @click="selectPeriodRow(pt.period_key)"
                    >
                      <td><b class="org-name">{{ pt.period_label }}</b></td>
                      <td class="num mono">{{ fmtNum(pt.group_count) }}</td>
                      <td class="num mono">{{ fmtNum(pt.order_count) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(pt.gross_gmv) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(pt.net_receivable) }}</td>
                      <td class="num mono amt-bal">{{ fmtMoneyFull(pt.paid_amount) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(pt.frozen_amount) }}</td>
                      <td class="num mono" :class="pt.net_diff < 0 ? 'amt-neg' : 'muted-cell'">{{ fmtMoneyFull(pt.net_diff) }}</td>
                      <td class="num mono">{{ fmtPct(pt.payout_rate) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <p v-if="perData.platform_summary && (perData.platform_summary.paid_amount > 0 || perData.platform_summary.frozen_amount > 0 || perData.platform_summary.receivable_fee > 0)" class="wd-scope-note mono">
                纯商户口径：已拆出平台 1% 服务费提款（已提款 {{ fmtMoneyFull(perData.platform_summary.paid_amount) }} · 在途 {{ fmtMoneyFull(perData.platform_summary.frozen_amount) }} · 应收服务费参考 {{ fmtMoneyFull(perData.platform_summary.receivable_fee) }}）。
              </p>

              <div class="table-scroll" :class="{ 'is-refetching': perLoading }">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>周期</th>
                      <th>组织 / 渠道</th>
                      <th class="num">订单笔数</th>
                      <th class="num">订单总金额 (GMV)</th>
                      <th class="num">退款 / 服务费</th>
                      <th class="num">应结算净入账</th>
                      <th class="num">当期已结算</th>
                      <th class="num">在途冻结</th>
                      <th class="num">当期净差额</th>
                      <th>结算率</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!perRows.length">
                    <td colspan="11" class="table-empty">
                      <EmptyState compact title="暂无周期结算记录" description="可切换学期/年份或筛选条件" />
                    </td>
                  </tr>
                  <tr v-for="row in perRows" :key="`${row.period_key}-${row.group_id}-${row.channel}`">
                      <td class="mono period-cell">{{ row.period_label }}</td>
                      <td>
                        <div class="org-cell">
                          <span class="org-name" :title="row.group_name">{{ row.group_name }}</span>
                          <span class="org-meta">
                            <span class="mono">ID {{ row.group_id }}</span>
                            <span class="ch-tag" :class="row.channel === 'abc' ? 'ch-abc' : 'ch-llpay'">{{ row.channel_label }}</span>
                          </span>
                        </div>
                      </td>
                      <td class="num mono">{{ fmtNum(row.order_count) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(row.gross_gmv) }}</td>
                      <td class="num mono muted-cell">{{ fmtMoneyFull(row.refund_total) }} / {{ fmtMoneyFull(row.platform_fee) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(row.net_receivable) }}</td>
                      <td class="num mono amt-bal">{{ fmtMoneyFull(row.paid_amount) }}</td>
                      <td class="num mono">{{ fmtMoneyFull(row.frozen_amount) }}</td>
                      <td class="num mono" :class="row.net_diff < 0 ? 'amt-neg' : 'muted-cell'">{{ fmtMoneyFull(row.net_diff) }}</td>
                      <td>
                        <div class="prog-cell">
                          <div class="prog-track">
                            <div class="prog-fill" :style="{ transform: `scaleX(${progressRatio(row)})` }"></div>
                          </div>
                          <span class="mono prog-text">{{ fmtPct(row.payout_rate) }}</span>
                        </div>
                      </td>
                      <td>
                        <button type="button" class="btn-mini" @click="openDetail(row)">明细</button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="pager">
                <span>共 <b class="mono">{{ perTotal }}</b> 条 · 每页
                  <select class="ipt-small" aria-label="周期明细每页显示条数" :value="perPageSize" @change="onPerPageSize">
                    <option :value="20">20</option>
                    <option :value="50">50</option>
                    <option :value="100">100</option>
                  </select> 条
                </span>
                <div class="pager-btns">
                  <button type="button" class="btn-mini" :disabled="perLoading || perPage <= 1" @click="goPerPage(perPage - 1)">上一页</button>
                  <template v-for="(p, idx) in perPages" :key="typeof p === 'number' ? p : `pd-${idx}`">
                    <span v-if="p === '…'" class="pager-dots">…</span>
                    <button v-else type="button" class="btn-mini pager-num" :class="{ active: p === perPage }" :disabled="perLoading" @click="goPerPage(p)">{{ p }}</button>
                  </template>
                  <span class="pager-compact mono">{{ perPage }} / {{ perTotalPages }}</span>
                  <button type="button" class="btn-mini" :disabled="perLoading || perPage >= perTotalPages" @click="goPerPage(perPage + 1)">下一页</button>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>

      <EmptyState v-else-if="error" key="recon-empty" tone="error" title="资金对账数据加载失败" :description="error" retry @retry="loadOverview" />
    </Transition>

    <Teleport to="body">
      <Transition name="drawer-slide">
        <div
          v-if="drawerOpen"
          class="drawer-mask"
          @mousedown.stop="onMaskMouseDown"
          @click.stop="onMaskClick"
          @wheel.prevent.stop
          @touchmove.prevent.stop
        >
          <aside
            ref="drawerPanelRef"
            class="drawer-panel recon-drawer"
            role="dialog"
            aria-modal="true"
            :aria-label="`${drawerTarget.group_name} 对账明细`"
            @click.stop @mousedown.stop @wheel.stop @touchmove.stop
          >
            <header class="drawer-head">
              <div>
                <h3>{{ drawerTarget.group_name }}</h3>
                <p class="mono">组织 ID {{ drawerTarget.group_id }} · {{ drawerTarget.channel_label }} · 只读明细</p>
              </div>
              <button ref="drawerCloseRef" class="icon-btn" type="button" aria-label="关闭" @click="closeDrawer">
                <Icon name="close" :size="16" />
              </button>
            </header>

            <div class="drawer-body">
              <div v-if="drawerError" class="error-banner" role="alert">
                <span>{{ drawerError }}</span>
                <button type="button" class="btn-mini" @click="loadDrawer">重试</button>
              </div>
              <SkeletonBlock v-else-if="drawerLoading && !drawerData" preset="lines" :count="6" />
              <template v-else-if="drawerData">
                <div class="eq-card" :class="{ 'is-diff': drawerData.summary.status === 'diff' }">
                  <div class="eq-title">
                    <span>资金恒等式校验（全量累计分账口径）</span>
                    <span class="status-pill" :class="statusBadgeClass(drawerData.summary.status)">{{ drawerData.summary.status_label }}</span>
                  </div>
                  <div class="eq-grid">
                    <div class="eq-item"><span>收款总额</span><b class="mono">{{ fmtMoneyFull(drawerData.summary.gross_gmv) }}</b></div>
                    <div class="eq-item"><span>退款总额</span><b class="mono">-{{ fmtMoneyFull(drawerData.summary.refund_total) }}</b></div>
                    <div class="eq-item"><span>平台服务费(1%)</span><b class="mono">-{{ fmtMoneyFull(drawerData.summary.platform_fee) }}</b></div>
                    <div class="eq-item is-strong"><span>应结算净入账</span><b class="mono">{{ fmtMoneyFull(drawerData.summary.net_receivable) }}</b></div>
                    <div class="eq-item"><span>其中已担保应收</span><b class="mono">{{ fmtMoneyFull(drawerData.summary.guaranteed_receivable) }}</b></div>
                    <div class="eq-item"><span>已提款总额</span><b class="mono">-{{ fmtMoneyFull(drawerData.summary.paid_amount) }}</b></div>
                    <div class="eq-item"><span>在途冻结</span><b class="mono">-{{ fmtMoneyFull(drawerData.summary.frozen_amount) }}</b></div>
                    <div class="eq-item is-strong">
                      <span>账面可提余额</span>
                      <b class="mono" :class="drawerData.summary.available_balance < 0 ? 'amt-neg' : 'amt-bal'">{{ fmtMoneyFull(drawerData.summary.available_balance) }}</b>
                    </div>
                  </div>
                  <div v-if="drawerData.summary.diff_reason" class="eq-diff-note" role="alert">
                    {{ drawerData.summary.diff_reason }}
                  </div>
                  <div v-if="drawerData.summary.channel === 'llpay'" class="eq-extra-note mono">
                    连连凑单尾差累计（实际打款-申请额）：{{ fmtMoneyFull(drawerData.summary.reply_diff) }} · 手续费累计：{{ fmtMoneyFull(drawerData.summary.llpay_fee_total) }}
                  </div>
                </div>

                <div class="drawer-section-title">历史提款流水（共 {{ drawerData.withdrawals.total }} 笔）</div>
                <div class="table-scroll">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th>单号 / 时间</th>
                        <th>脱敏账号</th>
                        <th class="num">申请额</th>
                        <th class="num">实际打款</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-if="!drawerData.withdrawals.items.length">
                        <td colspan="5" class="table-empty"><EmptyState compact title="暂无提款流水" /></td>
                      </tr>
                      <tr v-for="w in drawerData.withdrawals.items" :key="w.source_key">
                        <td>
                          <div class="org-cell">
                            <span class="mono wd-no">{{ w.withdraw_no || '—' }}</span>
                            <span class="org-meta mono">{{ w.created_at || '—' }}</span>
                          </div>
                        </td>
                        <td class="mono">{{ w.account_mask || '—' }}</td>
                        <td class="num mono">{{ fmtMoneyFull(w.draw_money) }}</td>
                        <td class="num mono">{{ fmtMoneyFull(w.actual_amount) }}</td>
                        <td>
                          <span class="status-pill" :class="statusBadgeClass(w.status === 'paid' ? 'balanced' : (w.status === 'processing' ? 'pending' : 'closed'))">
                            {{ w.raw_status_label }}
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div v-if="drawerTotalPages > 1" class="pager">
                  <span class="mono">{{ drawerPage }} / {{ drawerTotalPages }}</span>
                  <div class="pager-btns">
                    <button type="button" class="btn-mini" :disabled="drawerPage <= 1" @click="goDrawerPage(drawerPage - 1)">上一页</button>
                    <button type="button" class="btn-mini" :disabled="drawerPage >= drawerTotalPages" @click="goDrawerPage(drawerPage + 1)">下一页</button>
                  </div>
                </div>
              </template>
            </div>
          </aside>
        </div>
      </Transition>
    </Teleport>

    <Teleport to="body">
      <Transition name="drawer-slide">
        <div
          v-if="orgDrawerOpen"
          class="drawer-mask"
          @mousedown.stop="onOrgMaskMouseDown"
          @click.stop="onOrgMaskClick"
          @wheel.prevent.stop
          @touchmove.prevent.stop
        >
          <aside
            ref="orgDrawerPanelRef"
            class="drawer-panel org-bal-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="按组织未提余额汇总"
            @click.stop @mousedown.stop @wheel.stop @touchmove.stop
          >
            <header class="drawer-head">
              <div>
                <h3>按组织未提余额汇总</h3>
                <p class="mono">合并农行新版 + 连连支付（纯商户口径）· 共 {{ fmtNum(orgTotals.posCount) }} 个组织仍有余额</p>
              </div>
              <button ref="orgDrawerCloseRef" class="icon-btn" type="button" aria-label="关闭" @click="closeOrgDrawer">
                <Icon name="close" :size="16" />
              </button>
            </header>

            <div class="drawer-body">
              <div class="eq-card">
                <div class="eq-grid org-sum-grid">
                  <div class="eq-item is-strong"><span>合计未提余额</span><b class="mono amt-bal">{{ fmtMoneyFull(orgTotals.total) }}</b></div>
                  <div class="eq-item"><span>农行新版可提</span><b class="mono">{{ fmtMoneyFull(orgTotals.abc) }}</b></div>
                  <div class="eq-item"><span>连连支付可提</span><b class="mono">{{ fmtMoneyFull(orgTotals.llpay) }}</b></div>
                  <div class="eq-item"><span>有余额组织数</span><b class="mono">{{ fmtNum(orgTotals.posCount) }} 个</b></div>
                </div>
              </div>

              <div class="filter-bar">
                <input
                  v-model="orgDrawerQ"
                  class="ipt filter-search"
                  type="search"
                  aria-label="搜索组织名称或ID"
                  placeholder="搜索组织名称 / ID"
                />
                <label class="only-pos-toggle">
                  <input v-model="orgOnlyPositive" type="checkbox" />
                  <span>仅看有余额</span>
                </label>
              </div>

              <div class="table-scroll">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th class="num">#</th>
                      <th>组织名称</th>
                      <th class="num">农行新版可提</th>
                      <th class="num">连连支付可提</th>
                      <th class="num">合计未提余额</th>
                      <th>占比</th>
                      <th class="num">已提款总额</th>
                      <th>明细</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!filteredOrgBalances.length">
                      <td colspan="8" class="table-empty"><EmptyState compact title="无匹配组织" description="可调整搜索词或取消勾选仅看有余额" /></td>
                    </tr>
                    <tr v-for="(org, idx) in filteredOrgBalances" :key="org.group_id">
                      <td class="num mono muted-cell">{{ idx + 1 }}</td>
                      <td>
                        <div class="org-cell">
                          <span class="org-name" :title="org.group_name">{{ org.group_name }}</span>
                          <span class="org-meta mono">ID {{ org.group_id }}</span>
                        </div>
                      </td>
                      <td class="num mono">{{ org.has_abc ? fmtMoneyFull(org.abc_available) : '—' }}</td>
                      <td class="num mono">{{ org.has_llpay ? fmtMoneyFull(org.llpay_available) : '—' }}</td>
                      <td class="num mono" :class="org.total_available > 0 ? 'amt-bal' : 'muted-cell'">{{ fmtMoneyFull(org.total_available) }}</td>
                      <td>
                        <div class="prog-cell">
                          <div class="prog-track">
                            <div class="prog-fill" :style="{ transform: `scaleX(${Math.max(0, Math.min(1, (org.share_pct || 0) / 100))})` }"></div>
                          </div>
                          <span class="mono prog-text">{{ fmtPct(org.share_pct) }}</span>
                        </div>
                      </td>
                      <td class="num mono muted-cell">{{ fmtMoneyFull(org.paid_amount) }}</td>
                      <td>
                        <div class="org-detail-btns">
                          <button v-if="org.has_abc" type="button" class="btn-mini" @click="openOrgChannelDetail(org, 'abc')">农行</button>
                          <button v-if="org.has_llpay" type="button" class="btn-mini" @click="openOrgChannelDetail(org, 'llpay')">连连</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </aside>
        </div>
      </Transition>
    </Teleport>

    <Teleport to="body">
      <Transition name="drawer-slide">
        <div
          v-if="frozenDrawerOpen"
          class="drawer-mask"
          @mousedown.stop="onFrozenMaskMouseDown"
          @click.stop="onFrozenMaskClick"
          @wheel.prevent.stop
          @touchmove.prevent.stop
        >
          <aside
            ref="frozenDrawerPanelRef"
            class="drawer-panel frozen-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="在途冻结提款单"
            @click.stop @mousedown.stop @wheel.stop @touchmove.stop
          >
            <header class="drawer-head">
              <div>
                <h3>在途 / 冻结提款单</h3>
                <p class="mono">实时直查上游提款表 · 含申请中、受理中、复核中、内部记账中等状态</p>
              </div>
              <button ref="frozenDrawerCloseRef" class="icon-btn" type="button" aria-label="关闭" @click="closeFrozenDrawer">
                <Icon name="close" :size="16" />
              </button>
            </header>

            <div class="drawer-body">
              <div v-if="frozenDrawerError" class="error-banner" role="alert">
                <span>{{ frozenDrawerError }}</span>
                <button type="button" class="btn-mini" @click="loadFrozenWithdrawals">重试</button>
              </div>
              <SkeletonBlock v-else-if="frozenDrawerLoading && !frozenItems.length" preset="lines" :count="6" />
              <template v-else>
                <div class="eq-card">
                  <div class="eq-grid org-sum-grid">
                    <div class="eq-item is-strong"><span>商户在途冻结</span><b class="mono amt-bal">{{ fmtMoneyFull(frozenSummary.merchantAmt) }}</b></div>
                    <div class="eq-item"><span>农行新版在途</span><b class="mono">{{ fmtMoneyFull(frozenSummary.abcAmt) }}</b><span class="sub-cnt mono">{{ frozenSummary.abcCnt }} 笔</span></div>
                    <div class="eq-item"><span>连连支付在途</span><b class="mono">{{ fmtMoneyFull(frozenSummary.llpayAmt) }}</b><span class="sub-cnt mono">{{ frozenSummary.llpayCnt }} 笔</span></div>
                    <div class="eq-item"><span>平台服务费在途</span><b class="mono">{{ fmtMoneyFull(frozenSummary.platformAmt) }}</b><span class="sub-cnt mono">{{ frozenSummary.platformCnt }} 笔</span></div>
                  </div>
                </div>

                <div class="frozen-toolbar">
                  <div class="seg-track" role="group" aria-label="在途范围切换">
                    <button type="button" class="seg-btn" :class="{ active: frozenScope === 'merchant' }" :aria-pressed="frozenScope === 'merchant'" @click="frozenScope = 'merchant'">商户在途 <span class="tab-count mono">{{ frozenSummary.merchantCnt }}</span></button>
                    <button type="button" class="seg-btn" :class="{ active: frozenScope === 'all' }" :aria-pressed="frozenScope === 'all'" @click="frozenScope = 'all'">全部含平台 <span class="tab-count mono">{{ frozenItems.length }}</span></button>
                  </div>
                  <button type="button" class="btn-mini" @click="goWithdrawalsProcessing">在「提款记录明细」中查看</button>
                </div>

                <EmptyState v-if="!frozenDisplayItems.length" compact title="当前无在途提款单" description="所有提款单均已打款或已关闭" />
                <div v-else class="frozen-list">
                  <article v-for="w in frozenDisplayItems" :key="w.source_key" class="frozen-card">
                    <div class="fc-head">
                      <div class="fc-no-wrap">
                        <span class="mono wd-no">{{ w.withdraw_no || '—' }}</span>
                        <button v-if="w.withdraw_no" type="button" class="copy-no-btn" @click="copyWithdrawNo(w.withdraw_no)">复制</button>
                        <span class="ch-tag" :class="w.channel === 'abc' ? 'ch-abc' : 'ch-llpay'">{{ w.channel_label }}</span>
                        <span v-if="Number(w.group_id || 0) <= 0" class="status-pill badge-neutral">平台手续费</span>
                      </div>
                      <div class="fc-badges">
                        <span v-if="stayDaysInfo(w.created_at).text" class="status-pill" :class="stayDaysInfo(w.created_at).warn ? 'badge-warn' : 'badge-neutral'">
                          {{ stayDaysInfo(w.created_at).text }}
                        </span>
                        <span class="status-pill badge-warn">{{ w.raw_status_label }}</span>
                      </div>
                    </div>

                    <div class="fc-amt-row">
                      <div class="fc-amt-main">
                        <span class="fc-lbl">冻结金额</span>
                        <b class="mono fc-money">{{ fmtMoneyFull(w.actual_amount ?? w.draw_money) }}</b>
                      </div>
                      <span v-if="w.channel === 'llpay' && Math.abs((w.actual_amount || 0) - (w.draw_money || 0)) >= 0.01" class="fc-meta-inline mono">
                        申请取整 {{ fmtMoneyFull(w.draw_money) }}
                      </span>
                      <span v-if="(w.fee_amount || 0) > 0" class="fc-meta-inline mono">
                        手续费 {{ fmtMoneyFull(w.fee_amount) }}
                      </span>
                    </div>

                    <div class="fc-meta-grid">
                      <div><span class="fc-lbl">组织</span><span class="fc-val">{{ w.group_id > 0 ? `${w.group_name}（ID ${w.group_id}）` : '杭州微校互联（平台账户）' }}</span></div>
                      <div><span class="fc-lbl">商户号</span><span class="fc-val mono">{{ w.merchant_no || '—' }}</span></div>
                      <div><span class="fc-lbl">收款户名 / 开户行</span><span class="fc-val">{{ w.account_name || '—' }}{{ w.bank_name ? ` · ${w.bank_name}` : '' }}</span></div>
                      <div><span class="fc-lbl">脱敏账号</span><span class="fc-val mono">{{ w.account_mask || '—' }}</span></div>
                      <div><span class="fc-lbl">申请时间</span><span class="fc-val mono">{{ w.created_at || '—' }}</span></div>
                      <div><span class="fc-lbl">银行流水号</span><span class="fc-val mono">{{ w.order_no || '待回填' }}</span></div>
                    </div>

                    <div v-if="w.group_id > 0 || w.reason" class="fc-foot">
                      <span v-if="w.reason" class="fc-reason" :title="w.reason">{{ w.reason }}</span>
                      <span v-else class="fc-reason muted-cell">等待渠道清算或复核完成</span>
                      <button v-if="w.group_id > 0" type="button" class="btn-mini" @click="openFrozenOrgDetail(w)">查看组织明细</button>
                    </div>
                  </article>
                </div>
              </template>
            </div>
          </aside>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.recon-toolbar { gap: 12px; align-items: center; }
.recon-head-info { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; min-width: 0; }
.recon-head-info .rl { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; color: var(--text-main); }
.scope-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 600;
  color: var(--primary);
  background: var(--primary-soft);
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-pill);
}
.recon-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.platform-fee-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px 18px;
  flex-wrap: wrap;
  padding: 10px 16px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
}
.pf-title { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 500; color: var(--text-sub); }
.pf-metrics { display: inline-flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; font-size: 12px; color: var(--text-muted); }
.pf-metrics b { color: var(--text-main); font-weight: 600; }
.recon-tab-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.recon-readonly-tip { font-size: 12px; color: var(--text-muted); }
.tab-count {
  display: inline-block;
  margin-left: 4px;
  padding: 0 5px;
  font-size: 11px;
  border-radius: var(--radius-pill);
  background: var(--surface-hover);
  color: var(--text-muted);
}
.seg-btn.active .tab-count { background: var(--primary-soft); color: var(--primary); }
.filter-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.filter-search { min-width: 190px; flex: 1 1 190px; max-width: 280px; }
.date-ipt { width: 146px; }
.date-sep { font-size: 12px; color: var(--text-muted); }
.sort-dir-btn { white-space: nowrap; }
.btn-primary-sm {
  height: var(--control-h-md);
  padding: 0 14px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-on-primary);
  background: var(--primary);
  border: 1px solid var(--primary);
  border-radius: var(--radius-control);
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}
.btn-primary-sm:hover { background: var(--primary-hover); border-color: var(--primary-hover); }
.wd-scope-note { margin: 0 0 10px; font-size: 12px; color: var(--text-muted); }
.inline-err { margin-bottom: 10px; }
.wd-skel { padding: 8px 0; }
.org-cell { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.org-name { font-weight: 500; color: var(--text-main); max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.org-meta { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-muted); }
.ch-tag {
  padding: 1px 6px;
  border-radius: var(--radius-badge);
  font-size: 11px;
  font-weight: 500;
}
.ch-abc { color: var(--status-ok); background: var(--status-ok-bg); border: 1px solid var(--status-ok-border); }
.ch-llpay { color: var(--primary); background: var(--primary-soft); border: 1px solid var(--primary-border); }
.amt-bal { font-weight: 600; color: var(--primary); }
.amt-neg { font-weight: 600; color: var(--status-err-text); }
.muted-cell { color: var(--text-muted); }
.row-diff td { background: var(--row-danger-bg); }
.row-diff:hover td { background: var(--row-danger-hover-bg); }
.prog-cell { display: inline-flex; align-items: center; gap: 8px; min-width: 104px; }
.prog-track { width: 58px; height: 6px; background: var(--surface-hover); border-radius: var(--radius-pill); overflow: hidden; }
.prog-fill {
  width: 100%;
  height: 100%;
  background: var(--primary);
  transform-origin: left center;
  transition: transform 0.36s var(--ease-out-expo);
}
.prog-text { font-size: 11px; color: var(--text-sub); }
.status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
}
.badge-ok { color: var(--status-ok); background: var(--status-ok-bg); border: 1px solid var(--status-ok-border); }
.badge-warn { color: var(--status-warn); background: var(--status-warn-bg); border: 1px solid var(--status-warn-border); }
.badge-err { color: var(--status-err-text); background: var(--status-err-bg); border: 1px solid var(--status-err-border); }
.badge-neutral { color: var(--text-muted); background: var(--surface-hover); border: 1px solid var(--border); }
.wd-no { font-weight: 500; color: var(--text-main); }
.reason-cell { max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-sub); font-size: 12px; }
.table-empty { text-align: center; padding: 16px 8px; }
.drawer-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-drawer);
  background: var(--backdrop-dim);
  backdrop-filter: blur(3px);
  -webkit-backdrop-filter: blur(3px);
  display: flex;
  justify-content: flex-end;
  pointer-events: auto;
  overscroll-behavior: contain;
}
.drawer-panel {
  max-width: 100vw;
  height: 100vh;
  height: 100dvh;
  background: var(--card-bg);
  border-left: 1px solid var(--border);
  box-shadow: var(--shadow-drawer);
  display: flex;
  flex-direction: column;
  overscroll-behavior: contain;
}
.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
}
.drawer-head h3 { margin: 0; font-size: 15px; font-weight: 600; color: var(--text-main); }
.drawer-head p { margin: 2px 0 0; font-size: 12px; color: var(--text-muted); }
.recon-drawer { width: min(760px, 100vw); }
.org-bal-drawer { width: min(920px, 100vw); }
.frozen-drawer { width: min(820px, 100vw); }
.sub-cnt { font-size: 11px; color: var(--text-muted); }
.frozen-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.frozen-list { display: flex; flex-direction: column; gap: 10px; }
.frozen-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--card-bg);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fc-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.fc-no-wrap, .fc-badges { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.copy-no-btn {
  padding: 1px 6px;
  font-size: 11px;
  color: var(--primary);
  background: var(--primary-soft);
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-badge);
  cursor: pointer;
}
.copy-no-btn:hover { background: var(--primary-border); }
.fc-amt-row { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.fc-amt-main { display: inline-flex; align-items: baseline; gap: 8px; }
.fc-money { font-size: 18px; font-weight: 700; color: var(--text-main); }
.fc-lbl { font-size: 11px; color: var(--text-muted); }
.fc-meta-inline { font-size: 12px; color: var(--text-sub); }
.fc-meta-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 12px; }
.fc-meta-grid > div { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.fc-val { font-size: 12px; color: var(--text-main); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fc-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-top: 8px; border-top: 1px solid var(--border); flex-wrap: wrap; }
.fc-reason { font-size: 12px; color: var(--text-sub); }
.org-sum-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.only-pos-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-sub); cursor: pointer; user-select: none; white-space: nowrap; }
.org-detail-btns { display: inline-flex; align-items: center; gap: 4px; }
.drawer-body { flex: 1; overflow-y: auto; padding: 16px 20px 24px; display: flex; flex-direction: column; gap: 14px; }
.eq-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface-subtle);
  padding: 14px 16px;
}
.eq-card.is-diff { border-color: var(--status-err-border); background: var(--status-err-bg); }
.eq-title { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-weight: 600; font-size: 13px; color: var(--text-main); margin-bottom: 10px; }
.eq-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.eq-item { display: flex; flex-direction: column; gap: 2px; font-size: 12px; color: var(--text-muted); }
.eq-item b { font-size: 14px; color: var(--text-main); font-weight: 600; }
.eq-item.is-strong b { font-size: 15px; }
.eq-diff-note { margin-top: 10px; font-size: 12px; color: var(--status-err-text); font-weight: 500; }
.eq-extra-note { margin-top: 6px; font-size: 11px; color: var(--text-muted); }
.drawer-section-title { font-size: 13px; font-weight: 600; color: var(--text-main); }
.period-summary-wrap {
  margin-bottom: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface-subtle);
}
.period-sum-row { cursor: pointer; transition: background-color 0.15s ease; }
.period-sum-row:hover td { background: var(--surface-hover); }
.period-sum-row.is-active td { background: var(--primary-soft); }
.period-cell { white-space: nowrap; font-weight: 500; color: var(--text-sub); }
@media (max-width: 768px) {
  .recon-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .eq-grid, .org-sum-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .fc-meta-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .filter-search { max-width: none; width: 100%; }
  .date-ipt { width: calc(50% - 14px); min-width: 0; }
}
@media (max-width: 480px) {
  .recon-kpi-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
