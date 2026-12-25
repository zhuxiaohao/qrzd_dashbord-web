<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import { fmtNum, fmtMoney, fmtGrowth, growthClass, fmtPct } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, barSeries, lineSeries
} from '../utils/chartTheme'

const data = ref(null)
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const r = await api.getAnnualAnalytics()
    data.value = r.data
  } catch (e) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}
async function exportExcel() {
  try {
    await api.downloadExport('annual')
  } catch (e) {
    error.value = e.message || '导出失败'
  }
}
onMounted(load)

const years = computed(() => data.value?.years || [])
const yearRows = computed(() => years.value.map(r => ({
  ...r,
  period_short: r.period.replace(/^\d{4}-/, '').replace(/ ~ \d{4}-/, ' ~ '),
})))

const kpis = computed(() => {
  const d = data.value
  if (!d) return []
  const y = d.ytd || {}
  const yoy = y.yoy || {}
  const lm = d.latest_month || {}
  return [
    {
      label: `${y.year || ''}年累计 GMV`,
      value: '¥' + fmtMoney(y.gmv),
      caption: [['同比', yoy.gmv]],
    },
    {
      label: `${y.year || ''}年累计订单`,
      value: fmtNum(y.orders),
      unit: '笔',
      caption: [['同比', yoy.orders]],
    },
    {
      label: `${y.year || ''}年客单价`,
      value: '¥' + Number(y.avg_order_value || 0).toFixed(2),
      caption: [['同比', yoy.avg_order_value]],
    },
    {
      label: `${lm.year || ''}年${lm.month || ''}月 GMV`,
      value: '¥' + fmtMoney(lm.gmv),
      caption: [['环比', lm.gmv_mom], ['同比', lm.gmv_yoy]],
    },
  ]
})

function fmtYuan(v) {
  return '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

// 图表一：年度订单（柱）+ GMV（线）
const annualOption = computed(() => {
  const rows = years.value
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const r = rows[ps[0].dataIndex] || {}
        const yoy = r.yoy || {}
        return `${r.year} 年（${r.complete ? '全年' : '截至今日'}）<br/>` +
          `订单数：${fmtNum(r.orders)} 笔<br/>` +
          `GMV：¥${Number(r.gmv || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}<br/>` +
          `订单同比：${fmtGrowth(yoy.orders)}　GMV同比：${fmtGrowth(yoy.gmv)}`
      },
    },
    legend: topLegend(['订单数', 'GMV']),
    grid: cartesianGrid(48, 24),
    xAxis: categoryAxis(rows.map(r => r.year + '年')),
    yAxis: [
      valueAxis({ formatter: v => fmtNum(v) }),
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false }),
    ],
    series: [
      barSeries('订单数', rows.map(r => r.orders), { barMaxWidth: 48 }),
      lineSeries('GMV', rows.map(r => r.gmv), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, showSymbol: true, symbolSize: 6,
      }),
    ],
  }
})

// 图表二：各年逐月 GMV 对比（每年一条线）
const monthOption = computed(() => {
  const list = data.value?.monthly || []
  const n = list.length
  const colors = list.map((_, i) => {
    if (i === n - 1) return CHART_COLORS.primary
    const age = n - 1 - i
    if (age === 1) return CHART_COLORS.primaryMuted
    if (age === 2) return CHART_COLORS.slate
    return CHART_COLORS.slateMid
  })
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      valueFormatter: v => (v == null ? '—' : '¥' + fmtMoney(v)),
    },
    legend: topLegend(list.map(x => x.year + '年')),
    grid: cartesianGrid(46, 20),
    xAxis: categoryAxis(Array.from({ length: 12 }, (_, i) => (i + 1) + '月')),
    yAxis: valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
    series: list.map((item, i) => lineSeries(item.year + '年', item.months.map(m => m.gmv), {
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: i === n - 1 ? 2.5 : 1.8, color: colors[i] },
      itemStyle: { color: colors[i] },
    })),
  }
})

// 图表三：当年各月 GMV / 订单 同比（%）
const curMonths = computed(() => {
  const d = data.value
  if (!d) return []
  const cur = (d.monthly || []).find(x => x.year === (d.ytd?.year))
  return cur ? cur.months.filter(m => m.orders !== null) : []
})
const growthOption = computed(() => {
  const ms = curMonths.value
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const m = ms[ps[0].dataIndex] || {}
        return `${m.m}月<br/>GMV同比：${fmtGrowth(m.gmv_yoy)}<br/>订单同比：${fmtGrowth(m.orders_yoy)}`
      },
    },
    legend: topLegend(['GMV同比', '订单同比']),
    grid: cartesianGrid(46, 20),
    xAxis: categoryAxis(ms.map(m => m.m + '月')),
    yAxis: valueAxis({ formatter: v => (v > 0 ? '+' : '') + v + '%' }),
    series: [
      barSeries('GMV同比', ms.map(m => m.gmv_yoy), { barMaxWidth: 16 }),
      barSeries('订单同比', ms.map(m => m.orders_yoy), { color: CHART_COLORS.slateLight, barMaxWidth: 16 }),
    ],
  }
})

// 月度明细表：当年 vs 去年同月 + 同比/环比
const monthlyRows = computed(() => {
  const d = data.value
  if (!d) return []
  const curYear = d.ytd?.year
  const cur = (d.monthly || []).find(x => x.year === curYear)
  const prev = (d.monthly || []).find(x => x.year === curYear - 1)
  if (!cur) return []
  return cur.months.filter(m => m.orders !== null).map(m => {
    const p = prev ? prev.months[m.m - 1] : null
    return {
      m: m.m,
      orders: m.orders,
      gmv: m.gmv,
      prev_orders: p && p.orders !== null ? p.orders : null,
      prev_gmv: p && p.gmv !== null ? p.gmv : null,
      orders_yoy: m.orders_yoy,
      gmv_yoy: m.gmv_yoy,
      gmv_mom: m.gmv_mom,
    }
  })
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <div v-if="data" class="card range-bar">
      <span class="rl">年度对比</span>
      <span class="range-period">
        数据区间 {{ data.data_start }} ~ {{ data.as_of }} · 同比：往年比上一年全年，当年比去年同期 · 环比：较上月
      </span>
      <div class="range-actions">
        <button class="btn-outline" :disabled="loading" @click="load">{{ loading ? '刷新中...' : '刷新' }}</button>
        <button class="btn-outline" @click="exportExcel">导出 Excel</button>
      </div>
    </div>

    <div v-if="!data && loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="kpi-grid">
        <div v-for="k in kpis" :key="k.label" class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">{{ k.label }}</span></div>
          <div class="kpi-value">{{ k.value }}<span v-if="k.unit" class="kpi-unit">{{ k.unit }}</span></div>
          <div class="kpi-caption">
            <template v-for="(c, i) in k.caption" :key="c[0]">
              <span v-if="i"> · </span>{{ c[0] }}
              <span class="growth" :class="growthClass(c[1])">{{ fmtGrowth(c[1]) }}</span>
            </template>
          </div>
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="chart" :size="16" />年度订单与 GMV 对比</div>
        <EChart :option="annualOption" height="300px" mobile-height="230px" name="年度对比-年度趋势" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="calendar" :size="16" />各年逐月 GMV 对比</div>
          <EChart :option="monthOption" height="280px" mobile-height="220px" name="年度对比-逐月GMV" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" :size="16" />{{ data.ytd.year }}年各月 GMV / 订单同比</div>
          <EChart :option="growthOption" height="280px" mobile-height="220px" name="年度对比-同比环比" />
        </div>
      </div>

      <div class="card">
        <div class="card-title"><Icon name="calendar" :size="16" />年度汇总</div>
        <div class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th>年份</th>
                <th>统计区间</th>
                <th class="num">订单数</th>
                <th class="num">GMV</th>
                <th class="num">客单价</th>
                <th class="num">退款率</th>
                <th class="num">订单同比</th>
                <th class="num num-pad">GMV同比</th>
                <th>同比口径</th>
                <th>备注</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in yearRows" :key="r.year">
                <td>
                  <b>{{ r.year }}年</b>
                  <span v-if="!r.complete" class="kpi-tag" style="margin-left:6px">截至今日</span>
                </td>
                <td class="muted mono" style="white-space:nowrap">{{ r.period_short }}</td>
                <td class="num">{{ fmtNum(r.orders) }}</td>
                <td class="num">{{ fmtYuan(r.gmv) }}</td>
                <td class="num">¥{{ Number(r.avg_order_value || 0).toFixed(2) }}</td>
                <td class="num">{{ fmtPct(r.refund_rate) }}</td>
                <td class="num">
                  <span class="growth" :class="growthClass(r.yoy?.orders)">{{ fmtGrowth(r.yoy?.orders) }}</span>
                </td>
                <td class="num num-pad">
                  <span class="growth" :class="growthClass(r.yoy?.gmv)">{{ fmtGrowth(r.yoy?.gmv) }}</span>
                </td>
                <td class="muted annual-text-col">{{ r.yoy_label || '—' }}</td>
                <td class="muted annual-text-col">{{ r.note || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <Icon name="calendar" :size="16" />{{ data.ytd.year }}年逐月明细（对比 {{ data.ytd.year - 1 }} 年同月）
        </div>
        <div class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th>月份</th>
                <th class="num">{{ data.ytd.year }}年订单</th>
                <th class="num">{{ data.ytd.year }}年GMV</th>
                <th class="num">{{ data.ytd.year - 1 }}年订单</th>
                <th class="num">{{ data.ytd.year - 1 }}年GMV</th>
                <th class="num">订单同比</th>
                <th class="num">GMV同比</th>
                <th class="num">GMV环比</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in monthlyRows" :key="r.m">
                <td>{{ r.m }}月</td>
                <td class="num">{{ fmtNum(r.orders) }}</td>
                <td class="num">{{ fmtYuan(r.gmv) }}</td>
                <td class="num">{{ r.prev_orders == null ? '—' : fmtNum(r.prev_orders) }}</td>
                <td class="num">{{ r.prev_gmv == null ? '—' : fmtYuan(r.prev_gmv) }}</td>
                <td class="num">
                  <span class="growth" :class="growthClass(r.orders_yoy)">{{ fmtGrowth(r.orders_yoy) }}</span>
                </td>
                <td class="num">
                  <span class="growth" :class="growthClass(r.gmv_yoy)">{{ fmtGrowth(r.gmv_yoy) }}</span>
                </td>
                <td class="num">
                  <span class="growth" :class="growthClass(r.gmv_mom)">{{ fmtGrowth(r.gmv_mom) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.annual-text-col { max-width: 220px; white-space: normal; line-height: 1.45; }
@media (max-width: 768px) {
  .annual-text-col { white-space: normal !important; min-width: 140px; max-width: 220px; }
}
</style>
