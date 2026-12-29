<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { fmtNum, fmtMoney, fmtGrowth, fmtPct, escapeHtml } from '../utils/format'
import { CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend, cartesianGrid, lineSeries, barSeries } from '../utils/chartTheme'
import { useStore, showToast, hasPage } from '../store'
import { useRouteState } from '../composables/useRouteState'
import { useCountUp } from '../composables/useCountUp'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'

const { state } = useStore()
const { navigateTo } = useRouteState()
const isOps = computed(() => hasPage('targets'))

const loading = ref(false)
const error = ref('')
const notice = ref('')

const target = ref(null)
const alerts = ref([])
const forecast = ref(null)
const barReady = ref(false)
const alertFilter = ref('all')
let targetReqSeq = 0
let alertsReqSeq = 0
let forecastReqSeq = 0
let unmounted = false
let barRaf1 = 0
let barRaf2 = 0
let targetPanelMounted = false

function cancelBarRaf() {
  if (barRaf1) { cancelAnimationFrame(barRaf1); barRaf1 = 0 }
  if (barRaf2) { cancelAnimationFrame(barRaf2); barRaf2 = 0 }
}
function triggerBarAnim() {
  if (unmounted || !targetPanelMounted || !target.value) return
  cancelBarRaf()
  barReady.value = false
  barRaf1 = requestAnimationFrame(() => {
    barRaf1 = 0
    if (unmounted) return
    barRaf2 = requestAnimationFrame(() => {
      barRaf2 = 0
      if (!unmounted && targetPanelMounted && target.value) barReady.value = true
    })
  })
}
function onPanelEnter(el) {
  if (el?.classList?.contains('page-stack')) {
    targetPanelMounted = true
    triggerBarAnim()
  }
}
function onPanelBeforeLeave(el) {
  if (el?.classList?.contains('page-stack')) {
    targetPanelMounted = false
    cancelBarRaf()
    barReady.value = false
  }
}

function appendError(msg) {
  if (!msg) return
  if (!error.value) error.value = msg
  else if (!error.value.includes(msg)) error.value = `${error.value}；${msg}`
}

async function loadAll() {
  loading.value = true
  error.value = ''
  if (!target.value) barReady.value = false
  await Promise.all([loadTarget(), loadAlerts(), loadForecast()])
  loading.value = false
}

async function loadTarget() {
  const mySeq = ++targetReqSeq
  try {
    const r = await api.getTargetProgress()
    if (mySeq !== targetReqSeq) return
    target.value = r.data
  } catch (e) {
    if (mySeq !== targetReqSeq) return
    appendError(e.message || '目标进度加载失败')
  } finally {
    if (mySeq === targetReqSeq && !unmounted && targetPanelMounted && target.value) {
      await nextTick()
      if (unmounted) return
      cancelBarRaf()
      barRaf1 = requestAnimationFrame(() => {
        barRaf1 = 0
        if (unmounted) return
        barRaf2 = requestAnimationFrame(() => {
          barRaf2 = 0
          if (!unmounted && targetPanelMounted && target.value) barReady.value = true
        })
      })
    }
  }
}

async function loadAlerts() {
  const mySeq = ++alertsReqSeq
  try {
    const r = await api.getAlerts()
    if (mySeq !== alertsReqSeq) return
    alerts.value = r.data.alerts || []
  } catch (e) {
    if (mySeq !== alertsReqSeq) return
    appendError(e.message || '预警加载失败')
  }
}

async function loadForecast() {
  const mySeq = ++forecastReqSeq
  try {
    const r = await api.getForecast(3)
    if (mySeq !== forecastReqSeq) return
    forecast.value = r.data
  } catch (e) {
    if (mySeq !== forecastReqSeq) return
    appendError(e.message || '预测加载失败')
  }
}

const editOpen = ref(false)
const editMonth = ref('')
const editOrders = ref('')
const editGmv = ref('')
const modalError = ref('')
const saving = ref(false)
const targetCardRef = ref(null)
const alertsCardRef = ref(null)
const editDialogRef = ref(null)
const editMonthInputRef = ref(null)
let releaseScroll = null
let releaseEsc = null
let releaseTrap = null
let prevFocusEl = null
// 遮罩关闭需 mousedown 与 click 均落在遮罩本身，避免弹窗内拖选到遮罩松手时误关
let downOnMask = false
function onMaskMouseDown(e) {
  downOnMask = e.target === e.currentTarget
}
function onMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeEditModal()
}

function openEditModal() {
  editMonth.value = target.value?.month || ''
  editOrders.value = target.value?.orders?.target ?? ''
  editGmv.value = target.value?.gmv?.target ?? ''
  modalError.value = ''
  prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
  editOpen.value = true
  if (!releaseScroll) releaseScroll = lockBodyScroll()
  if (!releaseEsc) releaseEsc = registerEscHandler(() => closeEditModal())
  if (!releaseTrap) releaseTrap = createFocusTrap(() => editDialogRef.value)
  nextTick(() => editMonthInputRef.value?.focus?.())
}
function closeEditModal(force = false, restoreFocus = true) {
  if (!force && saving.value) return
  const dialogEl = editDialogRef.value
  editOpen.value = false
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (releaseScroll) { releaseScroll(); releaseScroll = null }
  const shouldRestore = !dialogEl || dialogEl.contains(document.activeElement) || document.activeElement === document.body
  if (restoreFocus && shouldRestore && prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
    try { prevFocusEl.focus() } catch (_) {}
  }
  prevFocusEl = null
}
onMounted(() => { loadAll() })
onUnmounted(() => {
  unmounted = true
  if (barRaf1) { cancelAnimationFrame(barRaf1); barRaf1 = 0 }
  if (barRaf2) { cancelAnimationFrame(barRaf2); barRaf2 = 0 }
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (releaseScroll) { releaseScroll(); releaseScroll = null }
  prevFocusEl = null
})

async function saveTarget() {
  if (saving.value) return
  const month = (editMonth.value || (target.value?.month || '')).trim()
  if (!/^\d{4}-\d{2}$/.test(month)) { modalError.value = '请选择有效的目标月份（YYYY-MM）'; return }
  const ordersRaw = editOrders.value === '' ? null : Number(editOrders.value)
  const gmvRaw = editGmv.value === '' ? null : Number(editGmv.value)
  if ((ordersRaw !== null && (!Number.isFinite(ordersRaw) || ordersRaw <= 0)) ||
      (gmvRaw !== null && (!Number.isFinite(gmvRaw) || gmvRaw <= 0))) {
    modalError.value = '目标数值必须为大于 0 的数字'
    return
  }
  if (ordersRaw !== null && !Number.isInteger(ordersRaw)) {
    modalError.value = '订单数目标必须为正整数'
    return
  }
  if (ordersRaw !== null && ordersRaw > 1_000_000_000) {
    modalError.value = '订单数目标不能超过 10 亿'
    return
  }
  if (gmvRaw !== null && gmvRaw > 1_000_000_000_000) {
    modalError.value = 'GMV 目标不能超过 1 万亿'
    return
  }
  if (ordersRaw === null && gmvRaw === null) {
    modalError.value = '请至少填写订单数或 GMV 目标'
    return
  }
  saving.value = true
  modalError.value = ''
  notice.value = ''
  try {
    const r = await api.saveTarget({ month, orders: ordersRaw, gmv: gmvRaw })
    const curMonth = target.value?.month
    // 仅保存当月目标时原地更新主面板，修改历史/其他月份时重新拉取当月进度
    if (!curMonth || month === curMonth) {
      ++targetReqSeq
      target.value = r.data
    } else {
      loadTarget()
    }
    notice.value = `已保存 ${month} 月度目标`
    showToast(`已保存 ${month} 月度目标`, 'success')
    closeEditModal(true)
    loadAlerts()
  } catch (e) {
    const msg = e.message || '目标保存失败'
    modalError.value = msg
    showToast(msg, 'error')
  } finally {
    saving.value = false
  }
}

const targetItems = computed(() => {
  const t = target.value
  if (!t) return []
  return [t.orders, t.gmv].filter(Boolean)
})
const ordersActualNum = useCountUp(() => Number(target.value?.orders?.actual ?? NaN), { decimals: 0 })
const gmvActualNum = useCountUp(() => Number(target.value?.gmv?.actual ?? NaN), { decimals: 2 })
const ordersPctNum = useCountUp(() => Number(target.value?.orders?.completion ?? NaN), { decimals: 1 })
const gmvPctNum = useCountUp(() => Number(target.value?.gmv?.completion ?? NaN), { decimals: 1 })
function actualDisplay(it) {
  return it.key === 'gmv' ? '¥' + fmtMoney(gmvActualNum.value) : fmtNum(Math.round(ordersActualNum.value)) + ' 笔'
}
function completionDisplay(it) {
  if (it.completion === null || it.completion === undefined) return '—'
  const v = it.key === 'gmv' ? gmvPctNum.value : ordersPctNum.value
  return Number(v).toFixed(1) + '%'
}

function pct(v) {
  return v === null || v === undefined ? '—' : Number(v).toFixed(1) + '%'
}
function isAhead(it, tp) {
  return (it.completion || 0) >= (tp || 0)
}
function projectedCaption(it) {
  // 未设置目标时上方已显示「未设置目标」，此处不再重复输出缺口/预测
  if (!it.has_target) return ''
  const gap = Math.max(0, it.gap || 0)
  const projected = it.projected || 0
  const val = it.key === 'gmv'
    ? '¥' + fmtMoney(gap)
    : fmtNum(Math.round(gap))
  const proj = it.key === 'gmv'
    ? '¥' + fmtMoney(projected)
    : fmtNum(Math.round(projected))
  return `缺口 ${val} · 预计全月 ${proj}`
}

const forecastHasData = computed(() => {
  const f = forecast.value
  return Boolean(f && ((f.history || []).length || (f.forecast || []).length))
})

const forecastOption = computed(() => {
  const f = forecast.value
  if (!f || !forecastHasData.value) return {}
  const hist = f.history || []
  const fc = f.forecast || []
  const months = [...hist.map(h => h.month), ...fc.map(x => x.month)]
  const orders = [...hist.map(h => h.orders), ...fc.map(() => null)]
  const fcOrders = [...hist.map(() => null), ...fc.map(x => x.orders)]
  const gmv = [...hist.map(h => h.gmv), ...fc.map(() => null)]
  const fcGmv = [...hist.map(() => null), ...fc.map(x => x.gmv)]
  const splitIndex = hist.length
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const i = ps[0].dataIndex
        const parts = [escapeHtml(months[i])]
        for (const p of ps) {
          if (p.value === null || p.value === undefined) continue
          const unit = p.seriesName.includes('GMV') ? '¥' + fmtMoney(p.value) : fmtNum(p.value) + ' 笔'
          parts.push(`${p.marker}${escapeHtml(p.seriesName)} ${unit}`)
        }
        const fb = fc.find(x => x.month === months[i])
        if (fb) parts.push(`<span style="color:${CHART_COLORS.darkText}">${escapeHtml(fb.basis)}</span>`)
        return parts.join('<br/>')
      }
    },
    legend: topLegend(['订单数（实际）', 'GMV（实际）', '订单数（预测）', 'GMV（预测）']),
    grid: cartesianGrid(72, 24),
    xAxis: categoryAxis(months, { rotate: months.length > 10 ? 30 : 0 }),
    yAxis: [
      valueAxis({ name: '订单', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 }, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
      valueAxis({ name: 'GMV', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 }, formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false })
    ],
    series: [
      barSeries('订单数（实际）', orders, { color: CHART_COLORS.primary, barMaxWidth: 20 }),
      lineSeries('GMV（实际）', gmv, { yAxisIndex: 1, smooth: false, showSymbol: true, symbolSize: 5, color: CHART_COLORS.slateDark }),
      barSeries('订单数（预测）', fcOrders, { color: CHART_COLORS.primaryMuted, barMaxWidth: 20 }),
      lineSeries('GMV（预测）', fcGmv, {
        yAxisIndex: 1, smooth: false, showSymbol: true, symbolSize: 5, dashed: true, color: CHART_COLORS.slateMid,
        ...(fc.length >= 2 ? {
          markArea: {
            silent: true,
            itemStyle: { color: CHART_COLORS.primaryAreaTint },
            label: { show: true, position: 'insideTop', color: CHART_COLORS.slate, fontSize: 10, formatter: '预测区间' },
            data: [[{ xAxis: months[splitIndex] }, { xAxis: months[months.length - 1] }]]
          }
        } : {}),
        ...(fc.length >= 1 ? {
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: CHART_COLORS.slateMid, type: 'dashed', width: 1 },
            label: { show: false },
            data: [{ xAxis: months[splitIndex] }]
          }
        } : {})
      })
    ]
  }
})

const levelText = { danger: '严重', warn: '警告', info: '提示' }
const alertFilters = computed(() => [
  { key: 'all', label: '全部', count: alerts.value.length },
  { key: 'danger', label: '严重', count: alerts.value.filter(a => a.level === 'danger').length },
  { key: 'warn', label: '警告', count: alerts.value.filter(a => a.level === 'warn').length },
  { key: 'info', label: '提示', count: alerts.value.filter(a => a.level === 'info').length }
])
const visibleAlerts = computed(() => alertFilter.value === 'all'
  ? alerts.value
  : alerts.value.filter(a => a.level === alertFilter.value))

/** 根据后端 link 或预警分类映射目标路由 */
function alertTargetRoute(targetOrCategory) {
  const isObj = targetOrCategory && typeof targetOrCategory === 'object'
  const rawLink = isObj ? String(targetOrCategory.link || '').trim().replace(/^\/+/, '') : ''
  const linkMap = {
    business: { view: 'business', query: { range: '30d', days: 30 } },
    pay: { view: 'pay', query: { range: '30d', days: 30 } },
    channel: { view: 'channel', query: { range: '30d', days: 30 } },
    silent_merchants: { view: 'silent_merchants', query: { level: 'danger' } },
    subscription: { view: 'subscription', query: {} },
    targets: { action: 'focus_target' }
  }
  if (rawLink && linkMap[rawLink]) return linkMap[rawLink]
  const cat = String(isObj ? targetOrCategory.category || '' : targetOrCategory || '')
  if (/销售|GMV|订单/i.test(cat)) return linkMap.business
  if (/转化|支付/i.test(cat)) return linkMap.pay
  if (/退款|渠道/i.test(cat)) return linkMap.channel
  if (/沉默|商户/i.test(cat)) return linkMap.silent_merchants
  if (/续订/i.test(cat)) return linkMap.subscription
  if (/目标/i.test(cat)) return linkMap.targets
  return null
}

/** 跳转到预警对应的分析页面或聚焦目标进度卡 */
function jumpToAlert(alert) {
  const dest = alertTargetRoute(alert)
  if (!dest) return
  if (dest.action === 'focus_target') {
    const el = targetCardRef.value
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
    if (el && typeof el.focus === 'function') {
      try { el.focus({ preventScroll: true }) } catch (_) { el.focus() }
    }
    return
  }
  navigateTo(dest.view, dest.query)
}
</script>

<template>
  <div class="analytics-page">
    <Transition name="slide-down">
      <div v-if="error" class="error-banner dash-error-banner" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="btn-mini" @click="loadAll">重试</button>
      </div>
    </Transition>
    <Transition name="slide-down">
      <div v-if="notice" class="ok-banner">{{ notice }}</div>
    </Transition>

    <Transition name="panel-reveal" mode="out-in" @enter="onPanelEnter" @before-leave="onPanelBeforeLeave">
      <SkeletonBlock v-if="loading && !target" key="ta-skel" preset="charts8_4" height="180px" />

      <div v-else-if="target" key="ta-body" class="page-stack">
        <div ref="targetCardRef" class="card stagger-in" style="--i: 0" tabindex="-1">
          <div class="chart-head">
            <div class="card-title">
              <Icon name="target" :size="16" />月度目标进度 · {{ target.month }}
            </div>
            <div class="target-head-right">
              <span class="meta-right mono">时间进度 {{ pct(target.time_progress) }}（{{ target.elapsed_days }}/{{ target.days_in_month }} 天）</span>
              <button v-if="isOps" type="button" class="btn-outline" @click="openEditModal">调整目标</button>
            </div>
          </div>
          <div class="two-col">
            <div v-for="(it, idx) in targetItems" :key="it.key" class="sub-panel target-panel stagger-in" :style="{ '--i': idx + 1 }">
              <div class="kpi-top">
                <span class="kpi-label">{{ it.label }}</span>
                <span v-if="!it.has_target" class="kpi-badge badge-neutral">未设置</span>
                <span v-else class="kpi-badge" :class="isAhead(it, target.time_progress) ? 'badge-ok' : 'badge-warn'">
                  {{ isAhead(it, target.time_progress) ? '预计超额' : '存在缺口' }}
                </span>
              </div>
              <div class="kpi-value">
                {{ actualDisplay(it) }}
              </div>
              <div v-if="it.has_target" class="kpi-caption">
                目标 <span class="mono">{{ it.key === 'gmv' ? '¥' + fmtMoney(it.target) : fmtNum(it.target) + ' 笔' }}</span>
                · 完成 <b class="growth" :class="isAhead(it, target.time_progress) ? 'up' : 'down'">{{ completionDisplay(it) }}</b>
              </div>
              <div v-else class="kpi-caption">未设置目标</div>
              <div class="kpi-caption mono projected">{{ projectedCaption(it) }}</div>
              <div v-if="it.has_target" class="target-track">
                <div
                  class="target-fill"
                  :style="{ transform: 'scaleX(' + (barReady ? Math.max(0, Math.min(1, Number(it.completion || 0) / 100)) : 0) + ')', background: isAhead(it, target.time_progress) ? 'var(--primary)' : 'var(--status-warn)' }"
                ></div>
                <div class="target-mark" :style="{ left: `clamp(0px, calc(${Math.min(100, Math.max(0, target.time_progress || 0))}% - 1px), calc(100% - 2px))` }" :title="`时间进度 ${fmtPct(target.time_progress)}`"></div>
              </div>
              <div v-if="it.has_target" class="target-scale"><span>0%</span><span>时间进度 {{ pct(target.time_progress) }}</span><span>100%</span></div>
            </div>
          </div>
          <div v-if="target.gmv?.updated_by || target.orders?.updated_by" class="target-meta mono">
            当前目标由 {{ target.gmv?.updated_by || target.orders?.updated_by }} 于 {{ target.gmv?.updated_at || target.orders?.updated_at || '' }} 设置
          </div>
        </div>

        <div ref="alertsCardRef" class="card stagger-in" style="--i: 2" tabindex="-1">
          <div class="chart-head">
            <div class="card-title"><Icon name="alert" :size="16" />智能预警中心</div>
            <span class="meta-right">GMV 波动 · 转化率 · 退款 · 沉默商户 · 续订率 · 目标进度（10 分钟刷新）</span>
          </div>
          <div class="seg-track alert-filters" role="group" aria-label="预警严重度筛选">
            <button
              v-for="f in alertFilters"
              :key="f.key"
              type="button"
              class="seg-btn"
              :class="{ active: alertFilter === f.key }"
              :aria-pressed="alertFilter === f.key"
              @click="alertFilter = f.key"
            >{{ f.label }} <span class="filter-count">{{ f.count }}</span></button>
          </div>
          <EmptyState v-if="!visibleAlerts.length" compact title="当前筛选条件下无预警" description="各项指标正常" />
          <div v-else class="alert-list">
            <div v-for="a in visibleAlerts" :key="`${a.category}:${a.level}:${a.title}:${a.detail || ''}`" class="alert-item" :class="'lv-' + a.level">
              <span class="alert-level">{{ levelText[a.level] || a.level }}</span>
              <div class="alert-body">
                <b>{{ a.title }}</b>
                <span class="meta">{{ a.detail }}</span>
              </div>
              <div class="alert-meta-col">
                <span class="alert-cat">{{ a.category }}</span>
                <button v-if="alertTargetRoute(a)" class="alert-jump" type="button" @click="jumpToAlert(a)">
                  {{ alertTargetRoute(a)?.action === 'focus_target' ? '查看目标 →' : '查看详情 →' }}
                </button>
              </div>
            </div>
          </div>
        </div>

        <div v-if="forecast" class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" :size="16" />销量预测（未来 {{ (forecast.forecast || []).length }} 个月）</div>
            <span class="meta-right mono">{{ forecast.method }} · 订单同比 {{ fmtGrowth(forecast.yoy_orders_pct) }} · GMV 同比 {{ fmtGrowth(forecast.yoy_gmv_pct) }}</span>
          </div>
          <EChart :option="forecastOption" :empty="!forecastHasData" empty-title="暂无销量预测数据" empty-description="历史数据不足，暂无法生成预测" height="300px" mobile-height="240px" name="目标预警-销量预测" />
        </div>
      </div>
      <EmptyState v-else key="ta-empty" tone="error" title="目标与预警数据加载失败" :description="error || '请检查网络后重试'" retry @retry="loadAll" />
    </Transition>

    <Teleport to="body">
      <Transition name="modal-scale">
        <div v-if="editOpen" class="tm-mask" @mousedown="onMaskMouseDown" @click="onMaskClick">
          <div ref="editDialogRef" class="tm-dialog card modal-panel" role="dialog" aria-modal="true" aria-label="调整月度目标">
            <div class="chart-head">
              <div class="card-title"><Icon name="target" :size="16" />调整月度目标</div>
              <button class="btn-mini" type="button" aria-label="关闭" :disabled="saving" @click="closeEditModal()">关闭</button>
            </div>
            <Transition name="slide-down">
              <div v-if="modalError" class="error-banner" role="alert">{{ modalError }}</div>
            </Transition>
            <form class="tm-form" @submit.prevent="saveTarget">
              <label class="tm-field">
                <span>目标月份</span>
                <input ref="editMonthInputRef" v-model="editMonth" class="ipt mono" type="month" />
              </label>
              <label class="tm-field">
                <span>订单数目标（笔）</span>
                <input v-model="editOrders" class="ipt mono" type="number" min="1" step="1" placeholder="留空表示不修改" />
              </label>
              <label class="tm-field">
                <span>GMV 目标（元）</span>
                <input v-model="editGmv" class="ipt mono" type="number" min="1" step="1" placeholder="留空表示不修改" />
              </label>
              <div class="tm-foot">
                <span class="kpi-caption">至少填写一项正数目标，保存后留审计记录</span>
                <div class="tm-actions">
                  <button class="btn-outline" type="button" :disabled="saving" @click="closeEditModal()">取消</button>
                  <button class="btn-primary" type="submit" :disabled="saving">
                    <Icon v-if="saving" name="spin" :size="14" class="spin-icon" />
                    {{ saving ? '保存中…' : '保存目标' }}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.target-head-right { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.target-panel { position: relative; }
.kpi-badge {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 500;
  padding: 2px 7px;
  border-radius: var(--radius-pill);
}
.badge-ok { background: var(--status-ok-bg); color: var(--status-ok); }
.badge-warn { background: var(--status-warn-bg); color: var(--status-warn); }
.badge-neutral { background: var(--surface-hover); color: var(--text-sub); }
.projected { margin-top: 2px; }
.target-track { position: relative; height: 8px; background: var(--border); border-radius: var(--radius-pill); margin-top: 12px; overflow: visible; }
.target-fill { width: 100%; height: 100%; border-radius: var(--radius-pill); transform-origin: left center; transition: transform 380ms var(--ease-out-expo); }
.target-mark { position: absolute; top: -3px; width: 2px; height: 14px; background: var(--text-main); border-radius: var(--radius-pill); }
.target-scale { display: flex; justify-content: space-between; font-size: 11px; color: var(--text-muted); margin-top: 5px; font-family: var(--font-mono); }
.target-meta { font-size: 12px; color: var(--text-muted); margin-top: 12px; }
.alert-filters { margin: 0 0 12px; }
.filter-count { font-family: var(--font-mono); font-size: 11px; opacity: 0.72; margin-left: 3px; }
.alert-list { display: flex; flex-direction: column; gap: 8px; }
.alert-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  border: 1px solid var(--border);
  box-shadow: inset 3px 0 0 var(--primary);
  border-radius: var(--radius-control);
  padding: 12px 14px;
  font-size: 12px;
}
.alert-item.lv-danger { border-color: var(--status-err-border); box-shadow: inset 3px 0 0 var(--status-err); background: var(--status-err-bg); }
.alert-item.lv-warn { border-color: var(--status-warn-border); box-shadow: inset 3px 0 0 var(--status-warn); background: var(--status-warn-bg); }
.alert-item.lv-info { border-color: var(--primary-border); box-shadow: inset 3px 0 0 var(--primary); background: var(--primary-soft); }
.alert-level {
  flex: none;
  font-weight: 600;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--card-bg);
}
.lv-danger .alert-level { color: var(--status-err); }
.lv-warn .alert-level { color: var(--status-warn); }
.lv-info .alert-level { color: var(--primary); }
.alert-body { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.alert-body b { font-weight: 600; color: var(--text-main); }
.alert-cat { flex: none; color: var(--text-muted); font-size: 11px; }
.alert-meta-col { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex: none; }
.alert-jump { border: none; background: transparent; padding: 0; font-size: 11px; color: var(--primary); cursor: pointer; white-space: nowrap; }
.alert-jump:hover { text-decoration: underline; }

.tm-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  background: var(--overlay-bg);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.tm-dialog { width: min(460px, 100%); padding: 20px; box-shadow: var(--shadow-modal); }
.tm-form { display: flex; flex-direction: column; gap: 14px; margin: 18px 0; }
.tm-field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-sub); font-weight: 500; }
.tm-field .ipt { width: 100%; height: var(--control-h-md); border: 1px solid var(--border); border-radius: var(--radius-control); padding: 0 12px; font-size: 13px; color: var(--text-main); outline: none; }
.tm-field .ipt:focus-visible { border-color: var(--primary); box-shadow: var(--focus-ring); }
.tm-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.tm-actions { display: flex; gap: 8px; margin-left: auto; }
@media (max-width: 768px) {
  .two-col { grid-template-columns: 1fr; }
  .target-head-right { width: 100%; justify-content: space-between; }
  .alert-item { flex-wrap: wrap; }
  .alert-body { flex-basis: calc(100% - 60px); }
  .alert-meta-col { margin-left: auto; flex-direction: row; align-items: center; gap: 10px; }
  .tm-foot { flex-direction: column; align-items: stretch; }
  .tm-actions .btn-primary, .tm-actions .btn-outline { flex: 1; justify-content: center; }
  .tm-mask { align-items: flex-end; padding: 0; }
  .tm-dialog { width: 100%; border-radius: var(--radius-modal) var(--radius-modal) 0 0; padding-bottom: calc(20px + env(safe-area-inset-bottom)); }
}
</style>
