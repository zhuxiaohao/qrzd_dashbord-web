<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { useRouteState } from '../composables/useRouteState'

const { routeQuery, patchQuery } = useRouteState()

const activeSchoolId = ref(null)
const detail = ref(null)
const detailLoading = ref(false)

const drawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = [
  { key: 'rank', label: '#', align: 'right', mono: true },
  { key: 'school_name', label: '学校' },
  { key: 'province_name', label: '省份' },
  { key: 'city_name', label: '城市' },
  { key: 'orders', label: '订单数', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
  { key: 'share_gmv', label: '占比', align: 'right', mono: true, format: v => v + '%' },
  { key: 'refund_rate', label: '退款率', align: 'right', mono: true, format: v => v + '%' }
]
async function loadSchoolDrawer() {
  const mySeq = ++drawerReqSeq
  drawer.value.loading = true
  drawer.value.error = ''
  try {
    const r = await api.getSchoolsPage(range.value.days, range.value.start, range.value.end, drawer.value.page, drawer.value.pageSize, drawer.value.q)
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
function openSchoolDrawer() {
  drawer.value.open = true
  drawer.value.page = 1
  loadSchoolDrawer()
}

const { range, data, loading, error, load, refresh, exportExcel } = useAnalytics(
  'school',
  (days, start, end) => api.getSchoolAnalytics(days, 20, start, end),
  { autoLoad: false }
)

function onSchoolRangeChange(r) {
  range.value = r
  detail.value = null
  activeSchoolId.value = null
  patchQuery({ school_id: '' })
  load()
}

async function openDetail(s, syncUrl = true) {
  activeSchoolId.value = s.school_id
  if (syncUrl) patchQuery({ school_id: s.school_id })
  detailLoading.value = true
  error.value = ''
  try {
    const res = await api.getSchoolDetail(s.school_id, range.value.days, range.value.start, range.value.end)
    detail.value = res.data
  } catch (e) {
    error.value = e.message || '单校档案加载失败'
    activeSchoolId.value = null
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  detail.value = null
  activeSchoolId.value = null
  patchQuery({ school_id: '' })
}

onMounted(async () => {
  await load()
  // 支持 #/school?school_id=<id> 或 ?school=<id> 直达单校档案
  const sid = Number(routeQuery.value.school_id || new URLSearchParams(window.location.search).get('school') || 0)
  if (sid > 0) openDetail({ school_id: sid }, false)
})

const summary = computed(() => data.value?.summary || {})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '有单学校数', value: fmtNum(s.schools_with_orders), unit: '所', sub: '统计区间内有有效订单' },
    { label: '学校覆盖率', value: Number(s.coverage_rate || 0).toFixed(2), unit: '%', sub: `历史覆盖 ${fmtNum(s.total_schools)} 所` },
    { label: '区间订单数', value: fmtNum(s.orders), unit: '笔', sub: '有效交易' },
    { label: '区间 GMV', value: '¥' + fmtMoney(s.gmv), unit: '', sub: '有效交易金额' },
    { label: '校均 GMV', value: '¥' + fmtMoney(s.avg_gmv_per_school), unit: '', sub: '按有单学校数平均' },
    { label: '退款率', value: Number(s.refund_rate || 0).toFixed(2), unit: '%', sub: `${fmtNum(s.refund_orders)} 笔退款` }
  ]
})

const rankOption = computed(() => {
  const list = [...(data.value?.schools || [])].slice(0, 10).reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const s = list[ps[0].dataIndex]
        if (!s) return ''
        return `${escapeHtml(s.school_name)}<br/>${escapeHtml(s.province_name)} ${escapeHtml(s.city_name)}<br/>订单 ${fmtNum(s.orders)} 笔<br/>GMV ¥${fmtMoney(s.gmv)}<br/>占比 ${s.share_gmv}%`
      }
    },
    grid: { left: 8, right: 64, bottom: 4, top: 8, containLabel: true },
    xAxis: valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
    yAxis: {
      type: 'category', data: list.map(s => s.school_name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, width: 140, overflow: 'truncate' },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: list.map(s => s.gmv), barMaxWidth: 16,
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 2, 2, 0] },
      label: { show: true, position: 'right', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate, formatter: p => '¥' + fmtMoney(p.value) }
    }]
  }
})

const detailTrendOption = computed(() => {
  const t = detail.value?.trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const r = t[ps[0].dataIndex]
        if (!r) return ''
        return `${escapeHtml(r.date)}<br/>订单 ${fmtNum(r.orders)} 笔<br/>GMV ¥${fmtMoney(r.gmv)}`
      }
    },
    legend: topLegend(['订单数', 'GMV']),
    grid: cartesianGrid(36),
    xAxis: categoryAxis(t.map(x => x.date.slice(5))),
    yAxis: [
      valueAxis(),
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false })
    ],
    series: [
      barSeries('订单数', t.map(x => x.orders), { color: CHART_COLORS.slateLight, barMaxWidth: 12 }),
      lineSeries('GMV', t.map(x => x.gmv), { yAxisIndex: 1 })
    ]
  }
})

const detailGradeOption = computed(() => {
  const gs = [...(detail.value?.grades || [])].sort((a, b) => a.orders - b.orders)
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const g = gs[ps[0].dataIndex]
        if (!g) return ''
        return `${escapeHtml(g.grade_name)}<br/>订单 ${fmtNum(g.orders)} 笔<br/>GMV ¥${fmtMoney(g.gmv)}<br/>账号 ${fmtNum(g.accounts)}`
      }
    },
    grid: { left: 8, right: 56, bottom: 12, top: 24, containLabel: true },
    xAxis: valueAxis(),
    yAxis: {
      type: 'category', data: gs.map(g => g.grade_name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: gs.map(g => g.orders), barMaxWidth: 16,
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 2, 2, 0] },
      label: { show: true, position: 'right', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate }
    }]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onSchoolRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出学校分析 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="loading && !data" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="kpi-grid six">
        <div v-for="k in kpis" :key="k.label" class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">{{ k.label }}</span></div>
          <div class="kpi-value">{{ k.value }}<span class="kpi-unit">{{ k.unit }}</span></div>
          <div class="kpi-caption">{{ k.sub }}</div>
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />学校 GMV TOP10</div>
          <EChart v-if="(data.schools || []).length" :option="rankOption" height="340px" mobile-height="280px" name="学校分析-GMV排行" />
          <div v-else class="chart-empty">暂无数据</div>
        </div>
        <div class="card chart-card">
          <div class="card-title">
            <Icon name="building" />学校排行 TOP20 <span class="meta">点击行查看档案</span>
            <button class="btn-more" @click="openSchoolDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <div class="table-scroll table-scroll-y table-sticky-first" style="--table-max-h:340px">
            <table class="data-table">
              <thead>
                <tr><th>学校</th><th>省 / 市</th><th class="num">订单</th><th class="num">GMV</th><th class="num">占比</th><th class="num">退款率</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in data.schools" :key="s.school_id" class="row-click" :class="{ 'row-active': activeSchoolId === s.school_id }" @click="openDetail(s)">
                  <td class="school-cell">
                    <div class="school-cell-inner">
                      <span class="rank-badge mono">{{ s.rank }}</span>
                      <span class="school-name" :title="s.school_name">{{ s.school_name }}</span>
                    </div>
                  </td>
                  <td>{{ s.province_name }} {{ s.city_name }}</td>
                  <td class="num">{{ fmtNum(s.orders) }}</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ s.share_gmv }}%</td>
                  <td class="num">{{ s.refund_rate }}%</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div v-if="detailLoading" class="card" style="color:var(--text-muted)">单校档案加载中...</div>

      <div v-else-if="detail" class="card page-stack">
        <div class="card-title detail-head" style="margin-bottom:0">
          <Icon name="building" style="flex-shrink:0" />
          <div class="detail-head-text">
            <span>{{ detail.school.school_name }}</span>
            <span class="meta">{{ detail.school.province_name }} {{ detail.school.city_name }} {{ detail.school.region_name }}</span>
          </div>
          <button class="btn-mini detail-close-btn" @click="closeDetail">关闭</button>
        </div>

        <div class="kpi-grid six">
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">订单数</span></div><div class="kpi-value">{{ fmtNum(detail.summary.orders) }}<span class="kpi-unit">笔</span></div></div>
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">GMV</span></div><div class="kpi-value">¥{{ fmtMoney(detail.summary.gmv) }}</div></div>
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">下单账号数</span></div><div class="kpi-value">{{ fmtNum(detail.summary.accounts) }}<span class="kpi-unit">个</span></div></div>
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">客单价</span></div><div class="kpi-value">¥{{ detail.summary.aov }}</div></div>
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">退款订单</span></div><div class="kpi-value">{{ fmtNum(detail.summary.refund_orders) }}<span class="kpi-unit">笔</span></div></div>
          <div class="kpi-card"><div class="kpi-top"><span class="kpi-label">退款率</span></div><div class="kpi-value">{{ detail.summary.refund_rate }}<span class="kpi-unit">%</span></div></div>
        </div>

        <div class="chart-grid-2">
          <div class="sub-panel">
            <div class="card-title"><Icon name="chart" />订单与 GMV 趋势</div>
            <EChart v-if="(detail.trend || []).length" :option="detailTrendOption" height="280px" mobile-height="220px" name="单校档案-趋势" />
            <div v-else class="chart-empty">暂无数据</div>
          </div>
          <div class="sub-panel">
            <div class="card-title"><Icon name="file" />年级结构</div>
            <EChart v-if="(detail.grades || []).length" :option="detailGradeOption" height="280px" mobile-height="220px" name="单校档案-年级结构" />
            <div v-else class="chart-empty">暂无数据</div>
          </div>
        </div>
      </div>
    </template>

    <DataDrawer
      :open="drawer.open"
      title="全部学校排行"
      subtitle="点击任意学校行查看单校档案"
      :columns="drawerCols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      :error="drawer.error"
      search-placeholder="搜索学校、省份或城市"
      row-clickable
      @close="drawer.open = false"
      @row-click="s => { drawer.open = false; openDetail(s) }"
      @update:page="p => { drawer.page = p; loadSchoolDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; loadSchoolDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; loadSchoolDrawer() }"
    />
  </div>
</template>

<style scoped>
.school-cell { max-width: 180px; }
.school-cell-inner { display: flex; align-items: center; gap: 6px; min-width: 0; }
.rank-badge { font-size: 11px; color: var(--text-muted); min-width: 18px; flex-shrink: 0; }
.school-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.detail-head { align-items: flex-start; flex-wrap: nowrap; }
.detail-head-text { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; flex: 1; min-width: 0; word-break: break-word; }
.detail-head-text .meta { min-width: 0; word-break: break-word; margin-left: 0; }
.detail-close-btn { margin-left: auto; flex-shrink: 0; }
@media (max-width: 768px) {
  .school-cell { max-width: 140px; }
}
</style>
