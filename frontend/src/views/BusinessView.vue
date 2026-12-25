<script setup>
import { computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtGrowth, growthClass } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, columnOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'business',
  (days, start, end) => api.getBusinessAnalytics(days, start, end)
)

const kpis = computed(() => {
  const d = data.value
  if (!d) return []
  const s = d.summary
  const c = d.compare || {}
  return [
    { label: '订单数', value: fmtNum(s.orders), unit: '笔', growth: c.orders },
    { label: 'GMV', value: '¥' + fmtMoney(s.gmv), unit: '', growth: c.gmv },
    { label: '下单用户', value: fmtNum(s.users), unit: '人', growth: c.users },
    { label: '客单价', value: '¥' + Number(s.avg_order_value || 0).toFixed(2), unit: '', growth: c.avg_order_value },
    { label: '人均订单', value: Number(s.orders_per_user || 0).toFixed(2), unit: '单', growth: c.orders_per_user },
    { label: '退款率', value: Number(s.refund_rate || 0).toFixed(2), unit: '%', growth: c.refund_rate }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.trend_daily || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    legend: topLegend(['订单量', 'GMV']),
    grid: cartesianGrid(36),
    xAxis: categoryAxis(t.map(x => x.label.slice(5))),
    yAxis: [
      valueAxis(),
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false })
    ],
    series: [
      lineSeries('订单量', t.map(x => x.orders), { area: true }),
      barSeries('GMV', t.map(x => x.gmv), { color: CHART_COLORS.slateLight, yAxisIndex: 1, barMaxWidth: 12 })
    ]
  }
})

const heat = computed(() => {
  const rows = data.value?.monthly_heatmap || []
  const years = [...new Set(rows.map(r => r.y))].sort()
  const max = Math.max(1, ...rows.map(r => r.orders))
  const map = {}
  rows.forEach(r => { map[`${r.y}-${r.m}`] = r })
  return { years, max, map }
})
function heatStyle(y, m) {
  const r = heat.value.map[`${y}-${m}`]
  if (!r) return { background: '#F8FAFC', color: '#CBD5E1' }
  const ratio = r.orders / heat.value.max
  const alpha = 0.12 + ratio * 0.8
  return {
    background: `rgba(37,99,235,${alpha.toFixed(2)})`,
    color: ratio > 0.45 ? '#fff' : '#1E3A8A'
  }
}
function heatVal(y, m) {
  const r = heat.value.map[`${y}-${m}`]
  return r ? fmtMoney(r.orders) : ''
}
function heatTitle(y, m) {
  const r = heat.value.map[`${y}-${m}`]
  return r ? `${y}年${m}月：${fmtNum(r.orders)} 单 / ¥${fmtMoney(r.gmv)}` : `${y}年${m}月：无数据`
}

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
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出明细 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="data" class="kpi-grid six">
      <div v-for="k in kpis" :key="k.label" class="kpi-card">
        <div class="kpi-top"><span class="kpi-label">{{ k.label }}</span></div>
        <div class="kpi-value">{{ k.value }}<span class="kpi-unit">{{ k.unit }}</span></div>
        <div class="kpi-caption">
          较上期
          <span class="growth" :class="growthClass(k.growth)">{{ fmtGrowth(k.growth) }}</span>
        </div>
      </div>
    </div>
    <div v-else-if="loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="card chart-card">
        <div class="card-title"><Icon name="chart" />订单与 GMV 趋势</div>
        <EChart :option="trendOption" height="300px" mobile-height="230px" name="经营分析-趋势" />
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="calendar" />月度销售热力（年 × 月）</div>
        <div class="heatmap">
          <div class="hm-row hm-head">
            <span class="hm-label"></span>
            <span v-for="m in 12" :key="m" class="hm-col">{{ m }}月</span>
          </div>
          <div v-for="y in heat.years" :key="y" class="hm-row">
            <span class="hm-label">{{ y }}</span>
            <span
              v-for="m in 12" :key="m" class="hm-cell"
              :style="heatStyle(y, m)" :title="heatTitle(y, m)"
            >{{ heatVal(y, m) }}</span>
          </div>
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />季度销量对比</div>
          <EChart :option="quarterlyOption" height="250px" mobile-height="210px" name="经营分析-季度" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="calendar" />学期销量<span class="meta">春 2-7 月 / 秋 8-次年 1 月</span></div>
          <EChart :option="semesterOption" height="250px" mobile-height="210px" name="经营分析-学期" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="clock" />周内下单分布</div>
          <EChart :option="weekdayOption" height="250px" mobile-height="210px" name="经营分析-周内" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="clock" />24 小时时段分布（近 90 天）</div>
          <EChart :option="hourlyOption" height="250px" mobile-height="210px" name="经营分析-时段" />
        </div>
      </div>
    </template>
  </div>
</template>
