<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtPct, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, SERIES_PALETTE, cartesianGrid,
  categoryAxis, valueAxis, topLegend, lineSeries, donutOption, hbarRankOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'own_magazines',
  (days, start, end, signal) => api.getOwnMagazinesAnalytics(days, start, end, signal)
)

const salesRankOption = computed(() => hbarRankOption(
  (data.value?.items || []).map(x => ({ name: x.label, value: x.quantity })),
  { seriesName: '销量（册）', valueFmt: fmtNum, rightPad: 82 }
))

const gmvDonutOption = computed(() => donutOption(
  (data.value?.items || []).filter(x => x.gmv > 0).map(x => ({ name: x.label, value: x.gmv })),
  {
    tooltipFormatter: p => `${escapeHtml(p.name)}: ¥${fmtMoney(p.value)} (${p.percent ?? 0}%)`,
    colors: SERIES_PALETTE,
    radius: ['52%', '72%'],
    center: ['50%', '44%'],
    centerTitle: '总 GMV',
    centerValue: '¥' + fmtMoney(data.value?.total?.gmv || 0)
  }
))

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: ps => ps?.length ? `${escapeHtml(ps[0].axisValue)}<br/>销量：${fmtNum(ps[0].value)} 册` : ''
    },
    legend: topLegend(['销量（册）']),
    grid: cartesianGrid(46, 20),
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.date)), {
      axisLabel: { color: CHART_COLORS.slate, fontSize: 11, hideOverlap: true }
    }),
    yAxis: valueAxis({ formatter: fmtNum }),
    series: [lineSeries('销量（册）', t.map(x => x.quantity), { color: CHART_COLORS.primary })]
  }
})

const GROUP_LABELS = computed(() => {
  const m = {}
  for (const it of data.value?.items || []) m[it.key] = it.label
  return m
})

const COLS = [
  { key: 'label', label: '自研杂志系列' },
  { key: 'quantity', label: '销量（册）', align: 'right', mono: true, format: fmtNum },
  { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
  { key: 'order_share', label: '销量占比', align: 'right', mono: true, format: v => fmtPct(v) },
  { key: 'gmv_share', label: 'GMV 占比', align: 'right', mono: true, format: v => fmtPct(v) },
  { key: 'name_count', label: '商品名数', align: 'right', mono: true, format: fmtNum }
]

const tableRows = computed(() => (data.value?.items || []).map((x, idx) => ({
  ...x,
  name_count: (x.names || []).length,
  color: SERIES_PALETTE[idx % SERIES_PALETTE.length]
})))

const drawer = ref({ open: false, group: '', loading: false, rows: [], total: 0, page: 1, pageSize: 20, q: '' })
const drawerCols = [
  { key: 'name', label: '订单明细商品名称' },
  { key: 'quantity', label: '销量（册）', align: 'right', mono: true, format: fmtNum },
  { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum },
  { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }
]
const drawerTitle = computed(() => `${GROUP_LABELS.value[drawer.value.group] || ''} · 商品名明细`)

function reloadDrawer() {
  const all = (data.value?.breakdown || []).filter(x => x.group === drawer.value.group)
  const kw = (drawer.value.q || '').trim().toLowerCase()
  const filtered = kw ? all.filter(x => (x.name || '').toLowerCase().includes(kw)) : all
  drawer.value.total = filtered.length
  const start = (drawer.value.page - 1) * drawer.value.pageSize
  drawer.value.rows = filtered.slice(start, start + drawer.value.pageSize)
}
function openNames(group) {
  drawer.value.group = group
  drawer.value.q = ''
  drawer.value.page = 1
  drawer.value.open = true
  reloadDrawer()
}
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
  barSeq += 1
  cancelBarRaf()
})
watch(data, (d) => {
  if (!drawer.value.open) return
  if (!(d?.items || []).some(x => x.key === drawer.value.group)) {
    drawer.value.open = false
    return
  }
  drawer.value.page = 1
  reloadDrawer()
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出自研报表 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in" @after-enter="onPanelAfterEnter" @before-leave="onPanelBeforeLeave">
      <div v-if="loading && !data" key="own-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="4" />
        <SkeletonBlock preset="charts2" height="320px" />
        <SkeletonBlock preset="chart" height="280px" />
        <SkeletonBlock preset="table" :count="6" />
      </div>
      <div v-else-if="data" key="own-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid">
        <KpiCard label="自研杂志总销量" icon="book" :value="data.total?.quantity || 0" unit="册"
          :caption="`${fmtNum(data.total?.orders || 0)} 条明细 · ${data.total?.group_count || 0} 个系列`" :stagger-index="0" />
        <KpiCard label="自研杂志 GMV" icon="wallet" :value="data.total?.gmv || 0" prefix="¥"
          caption="订单明细口径" :stagger-index="1" />
        <KpiCard label="覆盖系列" icon="layers" :value="data.total?.group_count || 0" unit="个"
          caption="公司自研杂志" :stagger-index="2" />
        <KpiCard label="库内商品名" icon="box" :value="data.total?.name_count || 0" unit="种"
          caption="含各期号与版本" :stagger-index="3" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="chart" :size="16" />各系列销量排行（册）</div></div>
          <EChart :option="salesRankOption" :empty="!(data.items || []).length" height="320px" mobile-height="260px" name="自研杂志-销量排行" />
        </div>
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="file" :size="16" />各系列 GMV 占比</div></div>
          <EChart :option="gmvDonutOption" :empty="!(data.items || []).filter(x => x.gmv > 0).length" height="320px" mobile-height="230px" name="自研杂志-GMV占比" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-head"><div class="card-title"><Icon name="clock" :size="16" />每日销量趋势（册）</div></div>
        <EChart :option="trendOption" :empty="!(data.trend || []).length" height="280px" mobile-height="220px" name="自研杂志-趋势" />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="receipt" :size="16" />自研杂志销量明细 <span class="meta">{{ data.range?.start }} ~ {{ data.range?.end }}</span></div>
        </div>
        <div class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th v-for="c in COLS" :key="c.key" :class="[c.align === 'right' ? 'num' : '', c.key === 'name_count' ? 'num-pad' : '']">{{ c.label }}</th>
                <th class="num">商品明细</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in tableRows" :key="r.key" class="row-click" @click="openNames(r.key)">
                <td><span class="series-dot" :style="{ background: r.color }"></span><b>{{ r.label }}</b></td>
                <td class="num">{{ fmtNum(r.quantity) }}</td>
                <td class="num">¥{{ fmtMoney(r.gmv) }}</td>
                <td class="num">
                  <span class="share-cell"><span class="inline-bar-track"><span class="inline-bar-fill" :style="{ transform: 'scaleX(' + (barReady ? Math.max(0, Math.min(1, Number(r.order_share || 0) / 100)) : 0) + ')', background: r.color }"></span></span>{{ fmtPct(r.order_share) }}</span>
                </td>
                <td class="num">
                  <span class="share-cell"><span class="inline-bar-track"><span class="inline-bar-fill" :style="{ transform: 'scaleX(' + (barReady ? Math.max(0, Math.min(1, Number(r.gmv_share || 0) / 100)) : 0) + ')', background: r.color }"></span></span>{{ fmtPct(r.gmv_share) }}</span>
                </td>
                <td class="num num-pad">{{ r.name_count }}</td>
                <td class="num"><button class="btn-mini" type="button" @click.stop="openNames(r.key)">查看明细</button></td>
              </tr>
              <tr v-if="!tableRows.length"><td colspan="7" class="table-empty">暂无自研杂志数据</td></tr>
            </tbody>
          </table>
        </div>
        <p class="name-note">{{ data.note }}</p>
      </div>
    </div>
      <EmptyState v-else key="own-empty" tone="error" title="自研杂志数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>

    <DataDrawer
      :open="drawer.open"
      :title="drawerTitle"
      subtitle="按订单明细中的商品名称展示该系列的全部品种 / 版本"
      :columns="drawerCols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      search-placeholder="搜索商品名称"
      @close="drawer.open = false"
      @update:page="p => { drawer.page = p; reloadDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; reloadDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; reloadDrawer() }"
    />
  </div>
</template>

<style scoped>
.name-note { margin: 12px 0 0; font-size: 12px; color: var(--text-muted); line-height: 1.6; }
.series-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 7px; vertical-align: middle; }
.share-cell { display: inline-flex; align-items: center; justify-content: flex-end; gap: 6px; }
.share-cell .inline-bar-track { width: 46px; }
.table-empty { text-align: center; color: var(--text-muted); padding: 24px 12px; }
</style>
