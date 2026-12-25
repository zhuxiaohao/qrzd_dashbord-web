<script setup>
import { computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'channel',
  (days, start, end) => api.getChannelAnalytics(days, start, end)
)

const summary = computed(() => {
  const ch = data.value?.channels || []
  const rs = data.value?.refund_summary || {}
  const orders = rs.orders || ch.reduce((a, b) => a + b.orders, 0)
  const gmv = ch.reduce((a, b) => a + b.gmv, 0)
  return {
    orders,
    gmv,
    refund_orders: rs.refund_orders || 0,
    refund_amount: rs.refund_amount || 0,
    refund_rate: rs.refund_rate || 0,
    aov: orders ? gmv / orders : 0
  }
})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '订单数', value: fmtNum(s.orders), unit: '笔' },
    { label: 'GMV', value: '¥' + fmtMoney(s.gmv), unit: '' },
    { label: '客单价', value: '¥' + Number(s.aov || 0).toFixed(2), unit: '' },
    { label: '退款订单', value: fmtNum(s.refund_orders), unit: '笔' },
    { label: '退款金额', value: '¥' + fmtMoney(s.refund_amount), unit: '' },
    { label: '退款率', value: Number(s.refund_rate || 0).toFixed(2), unit: '%' }
  ]
})

const pieOption = computed(() => {
  const ch = data.value?.channels || []
  return donutOption(
    ch.map(x => ({ name: x.name, value: x.orders })),
    { tooltipFormatter: '{b}: {c} 单 ({d}%)' }
  )
})

const refundTrendOption = computed(() => {
  const t = data.value?.refund_trend || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    legend: topLegend(['退款金额', '退款率']),
    grid: cartesianGrid(36),
    xAxis: categoryAxis(t.map(x => x.date.slice(5))),
    yAxis: [
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
      valueAxis({ percent: true, splitLine: false })
    ],
    series: [
      barSeries('退款金额', t.map(x => x.refund_amount), { color: CHART_COLORS.dangerSoft, barMaxWidth: 12 }),
      lineSeries('退款率', t.map(x => x.refund_rate), {
        color: CHART_COLORS.danger, yAxisIndex: 1, connectNulls: true
      })
    ]
  }
})

const channelBarOption = computed(() => {
  const ch = data.value?.channels || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    grid: cartesianGrid(28),
    xAxis: categoryAxis(ch.map(x => x.name), { axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 } }),
    yAxis: valueAxis(),
    series: [{
      name: '订单数', type: 'bar', data: ch.map(x => x.orders), barMaxWidth: 36,
      labelLayout: { hideOverlap: true },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [2, 2, 0, 0] },
      label: {
        show: true, position: 'top', color: CHART_COLORS.slate,
        fontSize: 10, fontFamily: MONO_FONT, formatter: p => fmtMoney(p.value)
      }
    }]
  }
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
      </div>
    </div>
    <div v-else-if="loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="chart-grid">
        <div class="card chart-card span2">
          <div class="card-title"><Icon name="chart" />退款趋势（金额 / 退款率）</div>
          <EChart :option="refundTrendOption" height="300px" mobile-height="230px" name="渠道质量-退款趋势" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="wallet" />渠道订单占比</div>
          <EChart :option="pieOption" height="300px" mobile-height="230px" name="渠道质量-渠道占比" />
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />渠道订单数对比</div>
          <EChart :option="channelBarOption" height="260px" mobile-height="220px" name="渠道质量-渠道对比" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="receipt" />渠道明细</div>
          <div class="table-scroll table-sticky-first">
            <table class="data-table">
              <thead>
                <tr>
                  <th>渠道</th><th class="num">订单数</th><th class="num">订单占比</th><th class="num">GMV</th><th class="num">GMV占比</th><th class="num">客单价</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in data.channels" :key="c.channel">
                  <td>{{ c.name }}</td>
                  <td class="num">{{ fmtNum(c.orders) }}</td>
                  <td class="num">{{ c.share_orders }}%</td>
                  <td class="num">¥{{ fmtMoney(c.gmv) }}</td>
                  <td class="num">{{ c.share_gmv }}%</td>
                  <td class="num">¥{{ Number(c.aov || 0).toFixed(2) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
