<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import FollowupModal from '../components/FollowupModal.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { useStore, showToast, hasPage } from '../store'
import { fmtNum, fmtMoney, fmtMoneyFull, fmtPct, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { FOLLOWUP_LABELS, FOLLOWUP_FILTERS } from '../utils/constants'

const { state } = useStore()
const canFollowup = computed(() => hasPage('pay'))
const followupMap = ref({})
let followupReqSeq = 0
const followupError = ref('')
const followupModal = ref({ open: false, key: '', name: '', record: null })
const followupFilter = ref('all')

async function loadUnpaidFollowups(rows) {
  const mySeq = ++followupReqSeq
  followupError.value = ''
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(r => r.order_no).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('unpaid_order', keys)
    if (mySeq !== followupReqSeq) return
    followupMap.value = res.data || {}
  } catch (e) {
    if (mySeq !== followupReqSeq) return
    followupError.value = '跟进状态加载失败：' + (e.message || '未知错误')
  }
}
function openUnpaidFollowup(r) {
  followupModal.value = {
    open: true,
    key: r.order_no,
    name: `${r.order_no} · ${r.school_name || ''}`,
    record: followupMap.value[r.order_no] || null
  }
}
function onFollowupSaved(rec) {
  followupReqSeq += 1
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}

const unpaid = ref(null)
const unpaidLoading = ref(false)
const unpaidError = ref('')
const exportingUnpaid = ref(false)
let unpaidReqSeq = 0

const drawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = [
  { key: 'created_at', label: '下单时间', mono: true },
  { key: 'order_no', label: '订单号', mono: true },
  { key: 'amount', label: '金额', align: 'right', mono: true, format: v => fmtMoneyFull(v) },
  { key: 'channel', label: '渠道' },
  { key: 'school_name', label: '学校' },
  { key: 'grade_name', label: '年级' },
  { key: 'pack_title', label: '套餐' },
  { key: 'mobile', label: '手机号（脱敏）', mono: true }
]
async function loadUnpaidDrawer() {
  const mySeq = ++drawerReqSeq
  drawer.value.loading = true
  drawer.value.error = ''
  try {
    const r = await api.getUnpaidOrdersPage(range.value.days, range.value.start, range.value.end, drawer.value.page, drawer.value.pageSize, drawer.value.q)
    if (mySeq !== drawerReqSeq) return
    drawer.value.rows = r.data.rows || []
    drawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== drawerReqSeq) return
    drawer.value.rows = []
    drawer.value.total = 0
    drawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === drawerReqSeq) drawer.value.loading = false
  }
}
function openUnpaidDrawer() {
  drawer.value.q = ''
  drawer.value.open = true
  drawer.value.page = 1
  loadUnpaidDrawer()
}

async function loadUnpaid(r = range.value) {
  const mySeq = ++unpaidReqSeq
  unpaidLoading.value = true
  unpaidError.value = ''
  try {
    const targetRange = r || range.value
    const un = await api.getUnpaidOrders(targetRange.days, targetRange.start, targetRange.end, 20)
    if (mySeq !== unpaidReqSeq) return
    unpaid.value = un.data
    loadUnpaidFollowups(un.data?.rows || [])
  } catch (e) {
    if (mySeq !== unpaidReqSeq) return
    unpaid.value = null
    followupMap.value = {}
    unpaidError.value = e.message || '未支付名单加载失败'
  } finally {
    if (mySeq === unpaidReqSeq) unpaidLoading.value = false
  }
}

function resetPaySecondary(refreshDrawer = false) {
  unpaidReqSeq += 1
  followupReqSeq += 1
  unpaid.value = null
  followupMap.value = {}
  followupFilter.value = 'all'
  if (refreshDrawer && drawer.value.open) {
    drawer.value.page = 1
    loadUnpaidDrawer()
  }
}

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics('pay',
  (days, start, end, signal) => api.getPayAnalytics(days, start, end, signal),
  { onLoaded: (_d, r) => loadUnpaid(r), onRangeSync: () => resetPaySecondary(true) })

function onPayRangeChange(r) {
  resetPaySecondary()
  onRangeChange(r)
  if (drawer.value.open) {
    drawer.value.page = 1
    loadUnpaidDrawer()
  }
}

async function exportUnpaid() {
  if (exportingUnpaid.value) return
  exportingUnpaid.value = true
  try {
    await api.downloadExport('unpaid', range.value.days, range.value.start, range.value.end)
  } catch (e) {
    showToast(e.message || '导出失败', 'error')
  } finally {
    exportingUnpaid.value = false
  }
}

function fmtAvgPay(m) {
  if (m === null || m === undefined) return '—'
  const v = Number(m)
  if (!Number.isFinite(v)) return '—'
  if (v < 1) return Math.round(v * 60) + ' 秒'
  return v.toFixed(1) + ' 分钟'
}

const summary = computed(() => data.value?.summary || {})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '下单总数', value: s.orders_total || 0, unit: '笔', icon: 'receipt', caption: '全部有效订单（含未支付）', decimals: 0 },
    { label: '已支付', value: s.orders_paid || 0, unit: '笔', icon: 'check', caption: '已完成支付订单', decimals: 0 },
    { label: '未支付待挽回', value: s.orders_unpaid || 0, unit: '笔', icon: 'alert', caption: '待支付订单（可挽回）', badge: '待跟进', badgeTone: 'warn', danger: true, decimals: 0 },
    { label: '支付转化率', value: Number(s.conv_rate || 0), unit: '%', icon: 'target', caption: '已支付 / 下单总数', badge: '目标 95%', badgeTone: Number(s.conv_rate || 0) >= 95 ? 'ok' : 'info', decimals: 2 },
    { label: '已支付 GMV', value: s.gmv_paid || 0, prefix: '¥', icon: 'wallet', caption: '按已支付订单统计', decimals: 0 },
    { label: '平均支付耗时', value: fmtAvgPay(s.avg_pay_minutes), icon: 'clock', caption: '下单 → 支付成功', decimals: 0 }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const r = t[ps[0].dataIndex]
        if (!r) return ''
        return `${escapeHtml(r.date)}<br/>下单 ${fmtNum(r.orders_total)} 笔<br/>已支付 ${fmtNum(r.orders_paid)} 笔<br/>未支付 ${fmtNum(r.orders_unpaid)} 笔<br/>转化率 ${fmtPct(r.conv_rate)}`
      }
    },
    legend: topLegend(['未支付订单数', '支付转化率']),
    grid: cartesianGrid(66, 24),
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.date))),
    yAxis: [
      valueAxis({ name: '笔', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 } }),
      valueAxis({
        percent: true,
        splitLine: false,
        min: v => (Number.isFinite(v?.min) ? Math.max(0, Math.floor(v.min - 5)) : 0),
        max: 100,
        name: '转化率',
        nameGap: 10,
        nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 }
      })
    ],
    series: [
      barSeries('未支付订单数', t.map(x => x.orders_unpaid), {
        color: CHART_COLORS.unpaidBar, barMaxWidth: 12
      }),
      lineSeries('支付转化率', t.map(x => x.conv_rate), {
        yAxisIndex: 1,
        connectNulls: true,
        showSymbol: true,
        symbol: 'circle',
        symbolSize: 5,
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: CHART_COLORS.warnLine, type: 'dashed', width: 1.2 },
          label: { formatter: '95% 达标线', position: 'insideEndTop', color: CHART_COLORS.warnText, fontSize: 10 },
          data: [{ yAxis: 95 }]
        }
      })
    ]
  }
})

const channelOption = computed(() => {
  const ch = [...(data.value?.channels || [])].reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const c = ch[ps[0].dataIndex]
        if (!c) return ''
        return `${escapeHtml(c.name)}<br/>下单 ${fmtNum(c.orders_total)} 笔<br/>已支付 ${fmtNum(c.orders_paid)} 笔<br/>未支付 ${fmtNum(c.orders_unpaid)} 笔<br/>转化率 ${fmtPct(c.conv_rate)}<br/>已支付 GMV ¥${fmtMoney(c.gmv_paid)}`
      }
    },
    grid: { left: 8, right: 56, top: 24, bottom: 16, containLabel: true },
    xAxis: valueAxis({ percent: true, max: 100 }),
    yAxis: {
      type: 'category',
      data: ch.map(x => x.name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 12, width: 120, overflow: 'truncate' },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } },
      axisTick: { show: false }
    },
    series: [{
      name: '支付转化率', type: 'bar', data: ch.map(x => x.conv_rate), barMaxWidth: 20,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: { show: true, position: 'right', color: CHART_COLORS.slateDark, fontSize: 11, fontFamily: MONO_FONT, formatter: p => (p.value == null ? '' : `${p.value}%`) }
    }]
  }
})

const barReady = ref(false)
let barRaf1 = 0
let barRaf2 = 0
let barSeq = 0
let hasAnimatedBars = false
let barPanelMounted = false
function cancelBarRaf() {
  if (barRaf1) { cancelAnimationFrame(barRaf1); barRaf1 = 0 }
  if (barRaf2) { cancelAnimationFrame(barRaf2); barRaf2 = 0 }
}
function triggerBarAnim() {
  if (hasAnimatedBars || !data.value || !barPanelMounted) return
  hasAnimatedBars = true
  const mySeq = ++barSeq
  cancelBarRaf()
  barReady.value = false
  barRaf1 = requestAnimationFrame(() => {
    barRaf1 = 0
    barRaf2 = requestAnimationFrame(() => {
      barRaf2 = 0
      if (mySeq === barSeq && data.value && barPanelMounted) barReady.value = true
    })
  })
}
function onPanelAfterEnter(el) {
  if (el?.classList?.contains('analytics-body')) {
    barPanelMounted = true
    triggerBarAnim()
  }
}
function onPanelBeforeLeave(el) {
  if (el?.classList?.contains('analytics-body')) {
    barPanelMounted = false
    barSeq += 1
    cancelBarRaf()
    hasAnimatedBars = false
    barReady.value = false
  }
}
watch(() => data.value, (val) => {
  if (!val) {
    barSeq += 1
    cancelBarRaf()
    hasAnimatedBars = false
    barReady.value = false
  }
})
onMounted(() => {
  if (data.value) nextTick(() => {
    barPanelMounted = true
    triggerBarAnim()
  })
})
onUnmounted(() => {
  unpaidReqSeq += 1
  followupReqSeq += 1
  barSeq += 1
  cancelBarRaf()
})
const filteredUnpaid = computed(() => {
  const rows = unpaid.value?.rows || []
  if (!canFollowup.value || followupFilter.value === 'all') return rows
  return rows.filter(r => (followupMap.value[r.order_no]?.status || 'pending') === followupFilter.value)
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onPayRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出转化汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in" @after-enter="onPanelAfterEnter" @before-leave="onPanelBeforeLeave">
      <SkeletonBlock v-if="!data && loading" key="pay-skel" preset="kpi" :count="6" />
      <div v-else-if="data" key="pay-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid six">
        <KpiCard
          v-for="(k, i) in kpis"
          :key="k.label"
          :label="k.label"
          :value="k.value"
          :prefix="k.prefix"
          :unit="k.unit"
          :decimals="k.decimals"
          :icon="k.icon"
          :caption="k.caption"
          :badge="k.badge"
          :badge-tone="k.badgeTone"
          :danger="k.danger"
          :stagger-index="i"
        />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="chart" />支付转化趋势（未支付订单数 / 转化率）</div>
          <span class="pay-axis-note">虚线为 95% 达标线</span>
        </div>
        <div class="kpi-caption sub-note">
          口径：下单口径（全部有效订单）；含已完成支付与待支付订单。当日数据每 30 分钟刷新。
        </div>
        <EChart :option="trendOption" :empty="!(data.trend || []).length" height="300px" mobile-height="230px" name="支付转化-趋势" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="wallet" />分渠道支付转化率</div>
          </div>
          <EChart
            v-if="(data.channels || []).length"
            :option="channelOption"
            :height="`${Math.max(180, (data.channels || []).length * 44 + 68)}px`"
            :mobile-height="`${Math.max(190, (data.channels || []).length * 40 + 68)}px`"
            name="支付转化-渠道对比"
          />
          <EmptyState v-else compact title="暂无渠道转化数据" />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="receipt" />渠道明细</div>
          </div>
          <div class="table-scroll table-sticky-first">
            <table class="data-table">
              <thead>
                <tr><th>渠道</th><th class="num">下单总数</th><th class="num">已支付</th><th class="num">未支付</th><th class="num">转化率</th><th class="num">已支付 GMV</th><th class="num">下单占比</th></tr>
              </thead>
              <tbody>
                <tr v-for="c in data.channels" :key="c.channel">
                  <td>{{ c.name }}</td>
                  <td class="num">{{ fmtNum(c.orders_total) }}</td>
                  <td class="num">{{ fmtNum(c.orders_paid) }}</td>
                  <td class="num">{{ fmtNum(c.orders_unpaid) }}</td>
                  <td class="num">
                    <div class="conv-cell">
                      <div class="inline-bar-track"><div class="inline-bar-fill" :style="{ transform: 'scaleX(' + (barReady ? Math.max(0, Math.min(1, Number(c.conv_rate || 0) / 100)) : 0) + ')' }"></div></div>
                      <b class="mono">{{ fmtPct(c.conv_rate) }}</b>
                    </div>
                  </td>
                  <td class="num">¥{{ fmtMoney(c.gmv_paid) }}</td>
                  <td class="num">{{ fmtPct(c.share_orders) }}</td>
                </tr>
                <tr v-if="!data.channels || !data.channels.length"><td colspan="7" class="table-empty">暂无数据</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="chart-head">
          <div class="card-title"><Icon name="receipt" />未支付订单名单</div>
          <div class="pay-head-actions">
            <button type="button" class="btn-more" @click="openUnpaidDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
            <button type="button" class="btn-outline" :disabled="exportingUnpaid" @click="exportUnpaid">{{ exportingUnpaid ? '导出中…' : '导出未支付名单 Excel' }}</button>
          </div>
        </div>
        <div class="kpi-caption sub-note">按时间倒序展示最近 20 条（导出前 2000 条），手机号已脱敏。</div>
        <div v-if="canFollowup" class="seg-track followup-filters" role="group" aria-label="跟进状态筛选">
          <button
            v-for="f in FOLLOWUP_FILTERS"
            :key="f.key"
            type="button"
            class="seg-btn"
            :class="{ active: followupFilter === f.key }"
            :aria-pressed="followupFilter === f.key"
            @click="followupFilter = f.key"
          >{{ f.label }}</button>
        </div>
        <div v-if="followupError" class="error-banner" role="alert">{{ followupError }}</div>

        <Transition name="panel-reveal" mode="out-in">
          <SkeletonBlock v-if="unpaidLoading && !unpaid" key="unpaid-skel" preset="table" :count="5" />
          <EmptyState
            v-else-if="unpaidError"
            key="unpaid-err"
            tone="error"
            title="未支付名单加载失败"
            :description="unpaidError"
            retry
            @retry="loadUnpaid"
          />
          <EmptyState
            v-else-if="!filteredUnpaid.length"
            key="unpaid-empty"
            compact
            title="当前区间暂无符合条件的未支付订单"
          />
          <div v-else key="unpaid-data" class="table-scroll table-sticky-first" :class="{ 'is-refetching': unpaidLoading && unpaid }">
          <table class="data-table">
            <thead>
              <tr><th>下单时间</th><th>订单号</th><th class="num num-pad">金额</th><th>渠道</th><th>学校</th><th>年级</th><th>套餐</th><th>手机号（脱敏）</th><th v-if="canFollowup">跟进状态</th></tr>
            </thead>
            <tbody>
              <tr v-for="r in filteredUnpaid" :key="r.order_no">
                <td class="mono">{{ r.created_at }}</td>
                <td class="mono col-ellipsis" :title="r.order_no">{{ r.order_no }}</td>
                <td class="num num-pad">{{ fmtMoneyFull(r.amount) }}</td>
                <td>{{ r.channel }}</td>
                <td class="col-ellipsis" :title="r.school_name">{{ r.school_name }}</td>
                <td>{{ r.grade_name }}</td>
                <td class="col-ellipsis" :title="r.pack_title">{{ r.pack_title }}</td>
                <td class="mono">{{ r.mobile }}</td>
                <td v-if="canFollowup" class="fu-cell">
                  <span class="fu-badge" :class="'fu-' + (followupMap[r.order_no]?.status || 'pending')">{{ FOLLOWUP_LABELS[followupMap[r.order_no]?.status || 'pending'] }}</span>
                  <button class="btn-mini" type="button" @click="openUnpaidFollowup(r)">跟进</button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
        </Transition>
      </div>
      </div>
      <EmptyState v-else key="pay-empty" tone="error" title="支付转化数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>

    <DataDrawer
      :open="drawer.open"
      title="未支付订单名单（分页查看）"
      subtitle="按时间倒序排列，手机号已脱敏"
      width="960px"
      :columns="drawerCols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      :error="drawer.error"
      search-placeholder="搜索订单号、学校或套餐"
      @close="drawer.open = false"
      @update:page="p => { drawer.page = p; loadUnpaidDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; loadUnpaidDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; loadUnpaidDrawer() }"
    >
      <template #tools>
        <button type="button" class="btn-mini" :disabled="exportingUnpaid" @click="exportUnpaid">{{ exportingUnpaid ? '导出中…' : '导出未支付名单 Excel' }}</button>
      </template>
    </DataDrawer>

    <FollowupModal
      :open="followupModal.open"
      entity-type="unpaid_order"
      :entity-key="followupModal.key"
      :entity-name="followupModal.name"
      :initial-record="followupModal.record"
      @close="followupModal.open = false"
      @saved="onFollowupSaved"
    />
  </div>
</template>

<style scoped>
.sub-note { margin-bottom: 10px; line-height: 1.6; }
.pay-axis-note { font-size: 11px; color: var(--text-muted); }
.conv-cell { display: flex; align-items: center; justify-content: flex-end; gap: 8px; min-width: 120px; }
.conv-cell .inline-bar-track { flex: 0 0 56px; max-width: 56px; }
.conv-cell b { font-size: 11px; color: var(--text-main); font-weight: 600; min-width: 48px; text-align: right; }
.table-empty { text-align: center; color: var(--text-muted); padding: 24px 12px !important; }
.col-ellipsis { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pay-head-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }
.followup-filters { margin: 0 0 12px; }
@media (max-width: 768px) {
  .col-ellipsis { max-width: 140px; }
  .pay-head-actions { margin-left: 0; width: 100%; flex-wrap: wrap; gap: 8px; }
  .pay-head-actions .btn-more { margin-left: 0; flex: 1 1 auto; justify-content: center; min-height: var(--control-h-md); }
  .pay-head-actions .btn-outline { flex: 1 1 auto; justify-content: center; min-height: var(--control-h-md); }
}
</style>
