<script setup>
import { ref, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney } from '../utils/format'
import { CHART_COLORS, BASE_TOOLTIP, cartesianGrid, categoryAxis, valueAxis, topLegend, lineSeries, donutOption, hbarRankOption } from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, error, onRangeChange, exportExcel } = useAnalytics(
  'own_magazines',
  (days, start, end) => api.getOwnMagazinesAnalytics(days, start, end)
)

const ordersRankOption = computed(() => hbarRankOption(
  (data.value?.items || []).map(x => ({ name: x.label, value: x.quantity })),
  { seriesName: '销量(册)', valueFmt: fmtNum, rightPad: 82 }
))

const gmvDonutOption = computed(() => donutOption(
  (data.value?.items || []).filter(x => x.gmv > 0).map(x => ({ name: x.label, value: x.gmv })),
  {
    tooltipFormatter: p => `${p.name}: ¥${fmtMoney(p.value)} (${p.percent}%)`,
    colors: [
      CHART_COLORS.primary, CHART_COLORS.primaryDark, CHART_COLORS.primaryMuted,
      CHART_COLORS.slateDark, CHART_COLORS.slate, CHART_COLORS.slateMid,
      CHART_COLORS.slateLight, '#E2E8F0'
    ],
    radius: ['46%', '68%']
  }
))

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    legend: topLegend(['销量(册)']),
    grid: cartesianGrid(46, 20),
    xAxis: categoryAxis(t.map(x => x.date.slice(5)), {
      axisLabel: { color: CHART_COLORS.slate, fontSize: 11, hideOverlap: true }
    }),
    yAxis: valueAxis({ formatter: fmtNum }),
    series: [lineSeries('销量(册)', t.map(x => x.quantity), { color: CHART_COLORS.primary })]
  }
})

const GROUP_LABELS = computed(() => {
  const m = {}
  for (const it of data.value?.items || []) m[it.key] = it.label
  return m
})

const COLS = [
  { key: 'label', label: '自研杂志系列' },
  { key: 'quantity', label: '销量(册)', align: 'right', mono: true, format: fmtNum },
  { key: 'gmv', label: '销售额', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
  { key: 'order_share', label: '销量占比', align: 'right', mono: true, format: v => v + '%' },
  { key: 'gmv_share', label: '销售额占比', align: 'right', mono: true, format: v => v + '%' },
  { key: 'name_count', label: '商品名数', align: 'right', mono: true, format: fmtNum }
]

const tableRows = computed(() => (data.value?.items || []).map(x => ({ ...x, name_count: (x.names || []).length })))

const drawer = ref({ open: false, group: '', loading: false, rows: [], total: 0, page: 1, pageSize: 20, q: '' })
const drawerCols = [
  { key: 'name', label: '订单明细商品名称' },
  { key: 'quantity', label: '销量(册)', align: 'right', mono: true, format: fmtNum },
  { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum },
  { key: 'gmv', label: '销售额', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }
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
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRangeChange">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="!data && loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">自研杂志总销量</div>
          <div class="kpi-value">{{ fmtNum(data.total.quantity) }} <span style="font-size:13px;font-weight:400">册</span></div>
          <div class="kpi-split">{{ fmtNum(data.total.orders) }} 条明细 · 8 个系列</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">自研杂志销售额</div>
          <div class="kpi-value">¥{{ fmtMoney(data.total.gmv) }}</div>
          <div class="kpi-split">订单明细口径</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">覆盖系列</div>
          <div class="kpi-value">{{ data.total.group_count }} <span style="font-size:13px;font-weight:400">个</span></div>
          <div class="kpi-split">公司自研杂志</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">库内商品名</div>
          <div class="kpi-value">{{ fmtNum(data.total.name_count) }} <span style="font-size:13px;font-weight:400">种</span></div>
          <div class="kpi-split">含各期号与版本</div>
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />各系列销量排行（册）</div>
          <EChart :option="ordersRankOption" height="320px" mobile-height="260px" name="自研杂志-订单排行" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="file" />各系列 GMV 占比</div>
          <EChart :option="gmvDonutOption" height="320px" mobile-height="230px" name="自研杂志-GMV占比" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="clock" />每日销量趋势（册）</div>
        <EChart :option="trendOption" height="280px" mobile-height="220px" name="自研杂志-趋势" />
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="receipt" />自研杂志销量明细 <span class="meta">{{ data.range.start }} ~ {{ data.range.end }}</span></div>
        <div class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th v-for="c in COLS" :key="c.key" :class="[c.align === 'right' ? 'num' : '', c.key === 'name_count' ? 'num-pad' : '']">{{ c.label }}</th>
                <th>商品名</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in tableRows" :key="r.key">
                <td><b>{{ r.label }}</b></td>
                <td class="num">{{ fmtNum(r.quantity) }}</td>
                <td class="num">¥{{ fmtMoney(r.gmv) }}</td>
                <td class="num">{{ r.order_share }}%</td>
                <td class="num">{{ r.gmv_share }}%</td>
                <td class="num num-pad">{{ r.name_count }}</td>
                <td><button class="btn-mini" @click="openNames(r.key)">查看明细</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="name-note">{{ data.note }}</p>
      </div>
    </template>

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
</style>
