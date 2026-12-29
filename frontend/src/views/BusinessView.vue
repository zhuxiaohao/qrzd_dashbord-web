<script setup>
import { ref, computed, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtCompactNum, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, columnOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'business',
  (days, start, end, signal) => api.getBusinessAnalytics(days, start, end, signal)
)

const kpis = computed(() => {
  const d = data.value
  if (!d) return []
  const s = d?.summary || {}
  const c = d?.compare || {}
  return [
    { label: '订单数', value: s.orders, unit: '笔', growth: c.orders },
    { label: '区间 GMV', value: s.gmv, prefix: '¥', growth: c.gmv },
    { label: '下单用户', value: s.users, unit: '人', growth: c.users },
    { label: '单均金额', value: Number(s.avg_order_value || 0), prefix: '¥', decimals: 2, growth: c.avg_order_value },
    { label: '人均订单', value: Number(s.orders_per_user || 0), unit: '笔', decimals: 2, growth: c.orders_per_user },
    { label: '退款率', value: Number(s.refund_rate || 0), unit: '%', decimals: 2, growth: c.refund_rate }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.trend_daily || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: ps => {
        if (!ps || !ps.length) return ''
        const lines = [escapeHtml(ps[0].axisValue)]
        for (const p of ps) {
          const val = p.seriesName === 'GMV' ? '¥' + fmtMoney(p.value) : fmtNum(p.value) + ' 笔'
          lines.push(`${p.marker}${escapeHtml(p.seriesName)}：${val}`)
        }
        return lines.join('<br/>')
      }
    },
    legend: topLegend(['订单数', 'GMV']),
    grid: cartesianGrid(36),
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.label))),
    yAxis: [
      valueAxis(),
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false })
    ],
    series: [
      lineSeries('订单数', t.map(x => x.orders), { area: true }),
      barSeries('GMV', t.map(x => x.gmv), { color: CHART_COLORS.slateLight, yAxisIndex: 1, barMaxWidth: 12 })
    ]
  }
})

const heat = computed(() => {
  const rows = data.value?.monthly_heatmap || []
  const years = [...new Set(rows.map(r => r.y))].sort()
  const max = Math.max(1, ...rows.map(r => Number.isFinite(Number(r.orders)) ? Number(r.orders) : 0))
  const map = {}
  rows.forEach(r => { map[`${r.y}-${r.m}`] = r })
  return { years, max, map }
})
const HEAT_STEPS = CHART_COLORS.heatSteps
function heatStyle(y, m) {
  const r = heat.value.map[`${y}-${m}`]
  if (!r) return { background: 'var(--surface-subtle)', color: CHART_COLORS.slateLight }
  const ratio = Number(r.orders || 0) / heat.value.max
  const step = ratio > 0.75 ? 4 : ratio > 0.55 ? 3 : ratio > 0.35 ? 2 : ratio > 0.15 ? 1 : 0
  return {
    background: HEAT_STEPS[step],
    color: step >= 3 ? CHART_COLORS.white : CHART_COLORS.heatLowText
  }
}
function heatVal(y, m) {
  const r = heat.value.map[`${y}-${m}`]
  return r ? fmtCompactNum(r.orders) : ''
}
const heatTip = ref(null)
let heatTipRaf = 0
function showHeatTip(e, y, m) {
  const el = e.currentTarget
  const cx = e.clientX
  const cy = e.clientY
  if (heatTipRaf) cancelAnimationFrame(heatTipRaf)
  heatTipRaf = requestAnimationFrame(() => {
    heatTipRaf = 0
    const r = heat.value.map[`${y}-${m}`]
    const rect = el?.getBoundingClientRect?.()
    const estW = 240
    const baseX = rect ? rect.left + rect.width / 2 - estW / 2 : (cx !== undefined ? cx + 12 : 16)
    const clampedX = Math.max(8, Math.min(baseX, window.innerWidth - estW - 12))
    const yPos = rect ? rect.top - 42 : (cy !== undefined ? cy - 56 : 16)
    heatTip.value = {
      x: clampedX,
      y: Math.max(8, yPos),
      text: r ? `${y}年${m}月：${fmtNum(r.orders)} 笔 / ¥${fmtMoney(r.gmv)}` : `${y}年${m}月：无数据`
    }
  })
}
function hideHeatTip() {
  if (heatTipRaf) { cancelAnimationFrame(heatTipRaf); heatTipRaf = 0 }
  heatTip.value = null
}
onUnmounted(hideHeatTip)

const quarterlyOption = computed(() => {
  const q = data.value?.quarterly || []
  return columnOption(q.map(x => `${x.y}Q${x.q}`), q.map(x => x.orders),
    { barMaxWidth: 24, top: 16, showLabel: false })
})

const semesterOption = computed(() => {
  const s = data.value?.semester || []
  return columnOption(s.map(x => x.semester), s.map(x => x.orders),
    { barMaxWidth: 28, top: 16, showLabel: false })
})

const weekdayOption = computed(() => {
  const w = data.value?.weekday || []
  return columnOption(w.map(x => x.label), w.map(x => x.orders),
    { color: CHART_COLORS.slateDark, barMaxWidth: 28, top: 16, showLabel: false })
})

const hourlyOption = computed(() => {
  const h = data.value?.hourly || []
  return columnOption(h.map(x => x.hour + '时'), h.map(x => x.orders),
    { barMaxWidth: 16, top: 16, showLabel: false, xInterval: 3 })
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange
      :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''"
      @change="onRangeChange" @refresh="refresh"
    >
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">
          <Icon v-if="exporting" name="spin" :size="13" class="spin-icon" />{{ exporting ? '导出中…' : '导出经营汇总 Excel' }}
        </button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="loading && !data" key="biz-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="6" />
        <SkeletonBlock preset="chart" height="300px" />
        <SkeletonBlock preset="chart" height="280px" />
        <SkeletonBlock preset="charts2" height="250px" />
      </div>
      <div v-else-if="data" key="biz-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid six">
        <KpiCard
          v-for="(k, idx) in kpis" :key="k.label"
          :label="k.label" :value="k.value" :prefix="k.prefix || ''" :unit="k.unit || ''"
          :decimals="k.decimals || 0" :delta="k.growth" delta-label="较上期"
          :invert-delta="k.label === '退款率'"
          :badge="k.label === '退款率' ? '关注' : ''"
          :badge-tone="k.label === '退款率' ? 'warn' : 'neutral'"
          :stagger-index="idx"
        />
      </div>

      <div class="card chart-card">
        <div class="chart-head"><div class="card-title"><Icon name="chart" :size="16" />订单与 GMV 趋势</div></div>
        <EChart :option="trendOption" :empty="!(data.trend_daily || []).length" height="300px" mobile-height="230px" name="经营分析-趋势" />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div>
            <div class="card-title"><Icon name="calendar" :size="16" />月度销售热力（年 × 月）</div>
            <div class="card-desc">按月对比历年订单分布，直观呈现春秋开学季峰值</div>
          </div>
          <div class="hm-legend">
            <span>低</span>
            <span class="hm-legend-scale">
              <i v-for="(c, i) in HEAT_STEPS" :key="i" :style="{ background: c }"></i>
            </span>
            <span>高</span>
          </div>
        </div>
        <div class="heatmap" role="grid" aria-label="月度销售热力图">
          <div class="hm-row hm-head" role="row">
            <span class="hm-label" role="columnheader"></span>
            <span v-for="m in 12" :key="m" class="hm-col" role="columnheader">{{ m }}月</span>
          </div>
          <div v-for="(y, yi) in heat.years" :key="y" class="hm-row" role="row" :style="{ '--row-i': yi }">
            <span class="hm-label" role="rowheader">{{ y }}</span>
            <span
              v-for="m in 12" :key="m" class="hm-cell"
              :style="heatStyle(y, m)"
              tabindex="0"
              role="gridcell"
              :aria-label="heat.map[`${y}-${m}`] ? `${y}年${m}月：${fmtNum(heat.map[`${y}-${m}`].orders)} 笔，GMV ¥${fmtMoney(heat.map[`${y}-${m}`].gmv)}` : `${y}年${m}月：无数据`"
              @click="showHeatTip($event, y, m)"
              @mouseenter="showHeatTip($event, y, m)"
              @mousemove="showHeatTip($event, y, m)"
              @mouseleave="hideHeatTip"
              @focus="showHeatTip($event, y, m)"
              @blur="hideHeatTip"
            >{{ heatVal(y, m) }}</span>
          </div>
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="chart" :size="16" />季度销量对比</div></div>
          <EChart :option="quarterlyOption" :empty="!(data.quarterly || []).length" height="250px" mobile-height="210px" name="经营分析-季度" />
        </div>
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="calendar" :size="16" />学期销量<span class="meta">春 2-7 月 / 秋 8-次年 1 月</span></div></div>
          <EChart :option="semesterOption" :empty="!(data.semester || []).length" height="250px" mobile-height="210px" name="经营分析-学期" />
        </div>
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="clock" :size="16" />周内下单分布</div></div>
          <EChart :option="weekdayOption" :empty="!(data.weekday || []).length" height="250px" mobile-height="210px" name="经营分析-周内" />
        </div>
        <div class="card chart-card">
          <div class="chart-head"><div class="card-title"><Icon name="clock" :size="16" />24 小时时段分布（近 {{ range.days }} 天）</div></div>
          <EChart :option="hourlyOption" :empty="!(data.hourly || []).length" height="250px" mobile-height="210px" name="经营分析-时段" />
        </div>
      </div>
    </div>
      <EmptyState v-else key="biz-empty" tone="error" title="经营分析数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>

    <Transition name="fade">
      <div v-if="heatTip" class="hm-tooltip" :style="{ left: heatTip.x + 'px', top: heatTip.y + 'px' }">{{ heatTip.text }}</div>
    </Transition>
  </div>
</template>
