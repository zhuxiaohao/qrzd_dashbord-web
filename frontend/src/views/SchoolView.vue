<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { fmtNum, fmtMoney, fmtPct, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { useRouteState } from '../composables/useRouteState'

const { routeQuery, patchQuery } = useRouteState()

const activeSchoolId = ref(null)
const detail = ref(null)
const detailLoading = ref(false)
const detailError = ref('')
let detailReqSeq = 0
const detailPanel = ref(null)

const drawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = [
  { key: 'rank', label: '#', align: 'right', mono: true },
  { key: 'school_name', label: '学校' },
  { key: 'province_name', label: '省份' },
  { key: 'city_name', label: '城市' },
  { key: 'orders', label: '订单数', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
  { key: 'share_gmv', label: '占比', align: 'right', mono: true, format: fmtPct },
  { key: 'refund_rate', label: '退款率', align: 'right', mono: true, format: fmtPct }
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
  drawer.value.q = ''
  drawer.value.open = true
  drawer.value.page = 1
  loadSchoolDrawer()
}

const { range, data, loading, exporting, error, load, refresh, exportExcel } = useAnalytics(
  'school',
  (days, start, end, signal) => api.getSchoolAnalytics(days, 20, start, end, signal),
  { autoLoad: false, onRangeSync: () => clearSchoolDetail() }
)

// 仅清理组件内存态（浏览器前进/后退同步区间时调用，不改写历史记录）
function clearSchoolDetail() {
  ++detailReqSeq
  detail.value = null
  detailError.value = ''
  detailLoading.value = false
  activeSchoolId.value = null
}

function resetSchoolDetail() {
  clearSchoolDetail()
  patchQuery({ school_id: '' })
}

function onSchoolRangeChange(r) {
  range.value = r
  resetSchoolDetail()
  load()
}

async function openDetail(s, syncUrl = true) {
  const mySeq = ++detailReqSeq
  activeSchoolId.value = s.school_id
  if (syncUrl) patchQuery({ school_id: s.school_id })
  detail.value = null
  detailError.value = ''
  detailLoading.value = true
  try {
    const res = await api.getSchoolDetail(s.school_id, range.value.days, range.value.start, range.value.end)
    if (mySeq !== detailReqSeq) return
    detail.value = res.data
    await nextTick()
    if (detailPanel.value) {
      detailPanel.value.scrollIntoView({ behavior: 'smooth', block: syncUrl ? 'nearest' : 'start' })
    }
  } catch (e) {
    if (mySeq !== detailReqSeq) return
    detail.value = null
    detailError.value = e.message || '单校档案加载失败'
  } finally {
    if (mySeq === detailReqSeq) detailLoading.value = false
  }
}

function closeDetail() {
  ++detailReqSeq
  detail.value = null
  detailError.value = ''
  detailLoading.value = false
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
    { label: '有单学校数', value: s.schools_with_orders || 0, unit: '所', icon: 'building', caption: '统计区间内有有效订单', decimals: 0 },
    { label: '学校覆盖率', value: Number(s.coverage_rate || 0), unit: '%', icon: 'target', caption: `历史覆盖 ${fmtNum(s.total_schools)} 所`, decimals: 2 },
    { label: '区间订单数', value: s.orders || 0, unit: '笔', icon: 'receipt', caption: '有效交易', decimals: 0 },
    { label: '区间 GMV', value: s.gmv || 0, prefix: '¥', icon: 'wallet', caption: '有效交易金额', decimals: 0 },
    { label: '校均 GMV', value: s.avg_gmv_per_school || 0, prefix: '¥', icon: 'chart', caption: '按有单学校数平均', decimals: 0 },
    { label: '退款率', value: Number(s.refund_rate || 0), unit: '%', icon: 'alert', caption: `${fmtNum(s.refund_orders)} 笔退款`, decimals: 2 }
  ]
})

const detailKpis = computed(() => {
  const s = detail.value?.summary || {}
  return [
    { label: '订单数', value: s.orders || 0, unit: '笔', icon: 'receipt', decimals: 0 },
    { label: 'GMV', value: s.gmv || 0, prefix: '¥', icon: 'wallet', decimals: 0 },
    { label: '下单用户数', value: s.accounts || 0, unit: '人', icon: 'users', decimals: 0 },
    { label: '单均金额', value: s.aov || 0, prefix: '¥', icon: 'chart', decimals: 2 },
    { label: '退款订单', value: s.refund_orders || 0, unit: '笔', icon: 'close', decimals: 0 },
    { label: '退款率', value: Number(s.refund_rate || 0), unit: '%', icon: 'alert', decimals: 2 }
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
        return `${escapeHtml(s.school_name)}<br/>${escapeHtml(s.province_name)} ${escapeHtml(s.city_name)}<br/>订单 ${fmtNum(s.orders)} 笔<br/>GMV ¥${fmtMoney(s.gmv)}<br/>占比 ${fmtPct(s.share_gmv)}`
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
      type: 'bar',
      barMaxWidth: 16,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      data: list.map(s => ({
        value: s.gmv,
        school_id: s.school_id,
        itemStyle: {
          color: activeSchoolId.value
            ? (s.school_id === activeSchoolId.value ? CHART_COLORS.primary : CHART_COLORS.primaryMuted)
            : CHART_COLORS.primary,
          opacity: activeSchoolId.value && s.school_id !== activeSchoolId.value ? 0.5 : 1,
          borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0]
        }
      })),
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
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.date))),
    yAxis: [
      valueAxis(),
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, splitLine: false })
    ],
    series: [
      barSeries('订单数', t.map(x => x.orders), { color: CHART_COLORS.primaryMuted, barMaxWidth: 12 }),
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
        return `${escapeHtml(g.grade_name)}<br/>订单 ${fmtNum(g.orders)} 笔<br/>GMV ¥${fmtMoney(g.gmv)}<br/>用户 ${fmtNum(g.accounts)} 人`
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
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: { show: true, position: 'right', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate }
    }]
  }
})

function onRankBarClick(params) {
  if (params.componentType !== 'series') return
  const sid = params.data?.school_id
  const s = (data.value?.schools || []).find(x => sid != null ? x.school_id === sid : x.school_name === params.name)
  if (s) openDetail(s)
}

function rankClass(n) {
  return n <= 3 ? 'top-rank rank-' + n : ''
}
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner" role="alert">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onSchoolRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">
          <Icon v-if="exporting" name="spin" :size="13" class="spin-icon" />{{ exporting ? '导出中…' : '导出学校汇总 Excel' }}
        </button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="!data && loading" key="sch-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="6" />
        <SkeletonBlock preset="charts2" height="300px" />
        <SkeletonBlock preset="table" :count="6" />
      </div>
      <div v-else-if="data" key="sch-body" class="analytics-body" :class="{ 'is-refetching': loading }">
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
          :invert-delta="k.invertDelta"
          :stagger-index="i"
        />
      </div>

      <div class="bento-grid">
        <div class="card chart-card span-5">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" />学校 GMV TOP 10</div>
            <span class="school-hint">点击右侧联动</span>
          </div>
          <EChart
            v-if="(data.schools || []).length"
            :option="rankOption"
            height="340px"
            mobile-height="280px"
            name="学校分析-GMV排行"
            @chart-click="onRankBarClick"
          />
          <EmptyState v-else compact title="暂无学校排行数据" />
        </div>

        <div class="card chart-card span-7">
          <div class="chart-head">
            <div class="card-title"><Icon name="building" />学校排行 TOP 20 <span class="meta">点击行查看档案</span></div>
            <button type="button" class="btn-more" @click="openSchoolDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <div class="table-scroll table-scroll-y table-sticky-first school-table">
            <table class="data-table">
              <thead>
                <tr><th>学校</th><th>省 / 市</th><th class="num">订单</th><th class="num">GMV</th><th class="num">占比</th><th class="num">退款率</th></tr>
              </thead>
              <tbody>
                <tr
                  v-for="s in data.schools"
                  :key="s.school_id"
                  class="row-click school-row"
                  :class="{ 'row-active': activeSchoolId === s.school_id }"
                  @click="openDetail(s)"
                >
                  <td class="school-cell">
                    <div class="school-cell-inner">
                      <span class="rank-badge mono" :class="rankClass(s.rank)">{{ s.rank }}</span>
                      <span class="school-name" :title="s.school_name">{{ s.school_name }}</span>
                    </div>
                  </td>
                  <td>{{ s.province_name }} {{ s.city_name }}</td>
                  <td class="num">{{ fmtNum(s.orders) }}</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ fmtPct(s.share_gmv) }}</td>
                  <td class="num">{{ fmtPct(s.refund_rate) }}</td>
                </tr>
                <tr v-if="!data.schools || !data.schools.length"><td colspan="6" class="table-empty"><EmptyState compact title="暂无学校数据" /></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div ref="detailPanel">
        <Transition name="panel-reveal" mode="out-in">
          <SkeletonBlock v-if="detailLoading && !detail" key="sch-det-skel" preset="kpi" :count="6" />
          <EmptyState
            v-else-if="detailError && activeSchoolId"
            key="sch-det-err"
            tone="error"
            title="单校档案加载失败"
            :description="detailError"
            retry
            @retry="openDetail({ school_id: activeSchoolId }, false)"
          />
          <div v-else-if="detail" :key="`sch-det-${detail.school?.school_id ?? activeSchoolId}`" class="card page-stack" :class="{ 'is-refetching': detailLoading }">
            <div class="card-title detail-head">
              <Icon name="building" :size="16" />
              <div class="detail-head-text">
                <span>{{ detail.school?.school_name }}</span>
                <span class="meta">{{ detail.school?.province_name }} {{ detail.school?.city_name }} {{ detail.school?.region_name }}</span>
              </div>
              <button type="button" class="btn-mini detail-close-btn" @click="closeDetail">关闭</button>
            </div>

            <div class="kpi-grid six">
              <KpiCard
                v-for="(k, i) in detailKpis"
                :key="k.label"
                :label="k.label"
                :value="k.value"
                :prefix="k.prefix"
                :unit="k.unit"
                :decimals="k.decimals"
                :icon="k.icon"
                :invert-delta="k.invertDelta"
                :stagger-index="i"
              />
            </div>

            <div class="chart-grid-2">
              <div class="sub-panel">
                <div class="card-title"><Icon name="chart" />订单与 GMV 趋势</div>
                <EChart
                  v-if="(detail.trend || []).length"
                  :option="detailTrendOption"
                  height="280px"
                  mobile-height="220px"
                  name="单校档案-趋势"
                />
                <EmptyState v-else compact title="暂无趋势数据" />
              </div>
              <div class="sub-panel">
                <div class="card-title"><Icon name="file" />年级结构</div>
                <EChart
                  v-if="(detail.grades || []).length"
                  :option="detailGradeOption"
                  height="280px"
                  mobile-height="220px"
                  name="单校档案-年级结构"
                />
                <EmptyState v-else compact title="暂无年级结构数据" />
              </div>
            </div>
          </div>
        </Transition>
      </div>
      </div>
      <EmptyState v-else key="sch-empty" tone="error" title="学校数据加载失败" :description="error || '请检查网络后重试'" retry @retry="load" />
    </Transition>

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
.school-hint { font-size: 11px; color: var(--text-muted); }
.school-table { --table-max-h: 340px; }
.school-cell { max-width: 180px; }
.school-cell-inner { display: flex; align-items: center; gap: 8px; min-width: 0; }
.rank-badge { font-size: 11px; color: var(--text-muted); min-width: 20px; flex-shrink: 0; }
.rank-badge.top-rank {
  display: inline-flex; align-items: center; justify-content: center;
  width: 20px; height: 20px; border-radius: var(--radius-inner); font-weight: 700;
}
.rank-1 { background: var(--rank-gold-bg); color: var(--rank-gold-text); }
.rank-2 { background: var(--rank-silver-bg); color: var(--rank-silver-text); }
.rank-3 { background: var(--rank-bronze-bg); color: var(--rank-bronze-text); }
.school-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.school-row.row-active td:first-child { border-left: 3px solid var(--primary); padding-left: 9px; }
.table-empty { text-align: center; color: var(--text-muted); padding: 24px 12px !important; }
.detail-head { align-items: center; flex-wrap: nowrap; margin-bottom: 0; }
.detail-head-text { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; flex: 1; min-width: 0; word-break: break-word; }
.detail-head-text .meta { min-width: 0; word-break: break-word; margin-left: 0; }
.detail-close-btn { margin-left: auto; flex-shrink: 0; }
@media (max-width: 768px) {
  .school-cell { max-width: 140px; }
  .school-hint { display: none; }
}
</style>
