<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import { showToast } from '../store'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import { fmtNum, fmtMoney, fmtGrowth, growthClass, fmtPct, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend,
  cartesianGrid, barSeries, lineSeries
} from '../utils/chartTheme'

const data = ref(null)
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
let reqSeq = 0
let activeCtrl = null

async function load() {
  const mySeq = ++reqSeq
  if (activeCtrl) { try { activeCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  activeCtrl = ctrl
  loading.value = true
  error.value = ''
  try {
    const r = await api.getAnnualAnalytics(ctrl?.signal)
    if (mySeq !== reqSeq) return
    data.value = r.data
  } catch (e) {
    if (mySeq !== reqSeq || e?.name === 'AbortError') return
    error.value = e.message || '加载失败'
  } finally {
    if (mySeq === reqSeq) {
      if (activeCtrl === ctrl) activeCtrl = null
      loading.value = false
    }
  }
}
async function exportExcel() {
  if (exporting.value) return
  exporting.value = true
  try {
    await api.downloadExport('annual')
  } catch (e) {
    showToast(e.message || '导出失败', 'error')
  } finally {
    exporting.value = false
  }
}
onMounted(load)
onUnmounted(() => {
  reqSeq += 1
  if (activeCtrl) { try { activeCtrl.abort() } catch (_) {} activeCtrl = null }
})

const years = computed(() => data.value?.years || [])
const yearRows = computed(() => years.value.map(r => ({
  ...r,
  period_short: String(r.period || '').replace(/^\d{4}-/, '').replace(/ ~ \d{4}-/, ' ~ '),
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
      numericValue: Number(((y.gmv || 0) / 10000).toFixed(1)),
      prefix: '¥', unit: '万', decimals: 1,
      caption: [['同比', yoy.gmv]],
    },
    {
      label: `${y.year || ''}年累计订单`,
      numericValue: y.orders || 0,
      unit: '笔',
      caption: [['同比', yoy.orders]],
    },
    {
      label: `${y.year || ''}年单均金额`,
      numericValue: Number(y.avg_order_value || 0),
      prefix: '¥', decimals: 2,
      caption: [['同比', yoy.avg_order_value]],
    },
    {
      label: `${lm.year || ''}年${lm.month || ''}月 GMV`,
      numericValue: Number(((lm.gmv || 0) / 10000).toFixed(1)),
      prefix: '¥', unit: '万', decimals: 1,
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
        return `${escapeHtml(r.year)} 年（${r.complete ? '全年' : '截至今日'}）<br/>` +
          `订单数：${fmtNum(r.orders)} 笔<br/>` +
          `GMV：¥${Number(r.gmv || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}<br/>` +
          `订单同比：${fmtGrowth(yoy.orders)}　GMV 同比：${fmtGrowth(yoy.gmv)}`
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
    emphasis: { focus: 'series' },
    series: list.map((item, i) => lineSeries(item.year + '年', item.months.map(m => m.gmv), {
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: i === n - 1 ? 2.5 : 1.8, color: colors[i], type: i === n - 1 ? 'solid' : 'dashed' },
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
        return `${m.m}月<br/>GMV 同比：${fmtGrowth(m.gmv_yoy)}<br/>订单同比：${fmtGrowth(m.orders_yoy)}`
      },
    },
    legend: topLegend(['GMV 同比', '订单同比']),
    grid: cartesianGrid(46, 20),
    xAxis: categoryAxis(ms.map(m => m.m + '月')),
    yAxis: valueAxis({ formatter: v => (v > 0 ? '+' : '') + v + '%' }),
    series: [
      barSeries('GMV 同比', ms.map(m => ({
        value: m.gmv_yoy,
        itemStyle: { color: (m.gmv_yoy || 0) >= 0 ? CHART_COLORS.success : CHART_COLORS.danger, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      })), {
        barMaxWidth: 16,
        markLine: {
          silent: true, symbol: 'none',
          lineStyle: { color: CHART_COLORS.slateMid, type: 'dashed', width: 1 },
          label: { show: false },
          data: [{ yAxis: 0 }]
        }
      }),
      barSeries('订单同比', ms.map(m => m.orders_yoy), { color: CHART_COLORS.slateLight, barMaxWidth: 16 }),
    ],
  }
})

const yearProgress = computed(() => {
  const y = data.value?.ytd?.year
  if (!y || !data.value?.as_of) return ''
  const asOf = new Date(String(data.value.as_of).slice(0, 10) + 'T12:00:00')
  if (Number.isNaN(asOf.getTime())) return ''
  const start = new Date(y, 0, 1, 0, 0, 0)
  const end = new Date(y, 11, 31, 23, 59, 59)
  const pct = Math.max(0, Math.min(100, Math.round(((asOf - start) / (end - start)) * 100)))
  return `年度时间进度 ${pct}% · 截至 ${data.value.as_of}`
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
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="load">重试</button>
    </div>

    <div v-if="data" class="card range-bar">
      <span class="rl">年度对比</span>
      <span class="range-period">
        数据区间 {{ data.data_start }} ~ {{ data.as_of }} · 同比：往年比上一年全年，当年比去年同期 · 环比：较上月
      </span>
      <div class="range-actions">
        <button type="button" class="btn-outline" :disabled="loading" @click="load">
          <Icon name="refresh" :size="13" :class="{ 'spin-icon': loading }" />{{ loading ? '刷新中…' : '刷新' }}
        </button>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出年度汇总 Excel' }}</button>
      </div>
    </div>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="loading && !data" key="ann-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="4" />
        <SkeletonBlock preset="chart" height="300px" />
        <SkeletonBlock preset="charts2" height="280px" />
      </div>
      <EmptyState v-else-if="!loading && !data" key="ann-empty" tone="error" title="年度对比数据加载失败" :description="error || '请检查网络后重试'" retry @retry="load" />
      <div v-else-if="data" key="ann-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid">
        <KpiCard
          v-for="(k, idx) in kpis" :key="k.label"
          :label="k.label" :value="k.numericValue" :prefix="k.prefix || ''"
          :unit="k.unit || ''" :decimals="k.decimals || 0"
          :caption="idx === 0 ? yearProgress : ''"
          :stagger-index="idx"
        >
          <div class="kpi-caption">
            <template v-for="(c, i) in k.caption" :key="c[0]">
              <span v-if="i"> · </span>{{ c[0] }}
              <span class="growth" :class="growthClass(c[1])">{{ fmtGrowth(c[1]) }}</span>
            </template>
          </div>
        </KpiCard>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="chart" :size="16" />年度订单与 GMV 对比</div>
        <EChart :option="annualOption" :empty="!yearRows.length" height="300px" mobile-height="230px" name="年度对比-年度趋势" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="calendar" :size="16" />各年逐月 GMV 对比</div>
          <EChart :option="monthOption" :empty="!(data.monthly || []).length" :not-merge="true" height="280px" mobile-height="220px" name="年度对比-逐月GMV" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" :size="16" />{{ data.ytd?.year }}年各月 GMV / 订单同比</div>
          <EChart :option="growthOption" :empty="!monthlyRows.length" height="280px" mobile-height="220px" name="年度对比-同比环比" />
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
                <th class="num">单均金额</th>
                <th class="num">退款率</th>
                <th class="num">订单同比</th>
                <th class="num num-pad">GMV 同比</th>
                <th>同比口径</th>
                <th>备注</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in yearRows" :key="r.year" :class="{ 'row-current': r.year === data.ytd?.year }">
                <td>
                  <b>{{ r.year }}年</b>
                  <span v-if="!r.complete" class="kpi-tag annual-tag">截至今日</span>
                </td>
                <td class="muted mono annual-period">{{ r.period_short }}</td>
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
              <tr v-if="!yearRows.length"><td colspan="10" class="annual-empty">暂无年度汇总数据</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <Icon name="calendar" :size="16" />{{ data.ytd?.year }}年逐月明细（对比 {{ data.ytd?.year ? data.ytd.year - 1 : '' }} 年同月）
        </div>
        <div class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th>月份</th>
                <th class="num">{{ data.ytd?.year }} 年订单</th>
                <th class="num">{{ data.ytd?.year }} 年 GMV</th>
                <th class="num">{{ data.ytd?.year ? data.ytd.year - 1 : '' }} 年订单</th>
                <th class="num">{{ data.ytd?.year ? data.ytd.year - 1 : '' }} 年 GMV</th>
                <th class="num">订单同比</th>
                <th class="num">GMV 同比</th>
                <th class="num">GMV 环比</th>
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
              <tr v-if="!monthlyRows.length"><td colspan="8" class="annual-empty">暂无当年逐月明细数据</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.annual-text-col { max-width: 220px; white-space: normal; line-height: 1.45; }
.annual-tag { margin-left: 6px; }
.annual-period { white-space: nowrap; }
.annual-empty { text-align: center; color: var(--text-muted); padding: 24px 12px; }
.data-table tbody tr.row-current td { background: var(--row-current-bg); }
@media (max-width: 768px) {
  .annual-text-col { white-space: normal !important; min-width: 140px; max-width: 220px; }
}
</style>
