<script setup>
import { ref, computed } from 'vue'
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
import { fmtNum, fmtPct, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { FOLLOWUP_LABELS, FOLLOWUP_FILTERS } from '../utils/constants'

const { state } = useStore()
const canFollowup = computed(() => hasPage('subscription'))
const followupMap = ref({})
const followupModal = ref({ open: false, key: '', name: '', record: null })
const followupFilter = ref('all')
const followupError = ref('')

function unrenewedKey(r) {
  if (r && r.uid != null && String(r.uid).trim() !== '') {
    return `${selectedMonth.value}:${String(r.uid).trim()}`.slice(0, 128)
  }
  return `${selectedMonth.value}:${r.school_name || ''}:${r.mobile || ''}`.slice(0, 128)
}
async function loadUnrenewedFollowups(rows) {
  const mySeq = ++followupReqSeq
  followupError.value = ''
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(unrenewedKey).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('unrenewed_user', keys)
    if (mySeq !== followupReqSeq) return
    followupMap.value = res.data || {}
  } catch (e) {
    if (mySeq !== followupReqSeq) return
    followupError.value = '跟进状态加载失败：' + (e.message || '未知错误')
  }
}
function openUnrenewedFollowup(r) {
  const key = unrenewedKey(r)
  followupModal.value = {
    open: true,
    key,
    name: `${r.school_name || ''} · ${r.mobile || ''}`,
    record: followupMap.value[key] || null
  }
}
function onFollowupSaved(rec) {
  followupReqSeq += 1
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}

const monthOptions = computed(() => (data.value?.monthly || []).filter(m => m.expired_users > 0))
const selectedMonth = ref('')
const unrenewed = ref(null)
const unrenewedLoading = ref(false)
const unrenewedError = ref('')
let unrenewedReqSeq = 0
let followupReqSeq = 0

const schoolDrawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let schoolDrawerReqSeq = 0
const schoolDrawerCols = [
  { key: 'rank', label: '#', align: 'right', mono: true },
  { key: 'school_name', label: '学校' },
  { key: 'province_name', label: '省份' },
  { key: 'city_name', label: '城市' },
  { key: 'expired_users', label: '期满用户', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'renewed_users', label: '续订用户', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'renewal_rate', label: '续订率', align: 'right', mono: true, format: fmtPct }
]
async function loadSubSchoolDrawer() {
  const mySeq = ++schoolDrawerReqSeq
  schoolDrawer.value.loading = true
  schoolDrawer.value.error = ''
  try {
    const r = await api.getSubscriptionSchoolsPage(range.value.days, range.value.start, range.value.end, schoolDrawer.value.page, schoolDrawer.value.pageSize, schoolDrawer.value.q)
    if (mySeq !== schoolDrawerReqSeq) return
    schoolDrawer.value.rows = r.data.rows || []
    schoolDrawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== schoolDrawerReqSeq) return
    schoolDrawer.value.rows = []
    schoolDrawer.value.total = 0
    schoolDrawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === schoolDrawerReqSeq) schoolDrawer.value.loading = false
  }
}

const unrenewedDrawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let unrenewedDrawerReqSeq = 0
const unrenewedDrawerCols = [
  { key: 'school_name', label: '学校' },
  { key: 'province_name', label: '省份' },
  { key: 'city_name', label: '城市' },
  { key: 'grade_name', label: '年级' },
  { key: 'expire_end', label: '期满日', mono: true },
  { key: 'mobile', label: '手机号（脱敏）', mono: true },
  { key: 'uid', label: '用户编号', align: 'right', mono: true }
]
async function loadUnrenewedDrawer() {
  if (!selectedMonth.value) return
  const mySeq = ++unrenewedDrawerReqSeq
  unrenewedDrawer.value.loading = true
  unrenewedDrawer.value.error = ''
  try {
    const r = await api.getUnrenewedAccountsPage(selectedMonth.value, unrenewedDrawer.value.page, unrenewedDrawer.value.pageSize, unrenewedDrawer.value.q)
    if (mySeq !== unrenewedDrawerReqSeq) return
    unrenewedDrawer.value.rows = r.data.rows || []
    unrenewedDrawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== unrenewedDrawerReqSeq) return
    unrenewedDrawer.value.rows = []
    unrenewedDrawer.value.total = 0
    unrenewedDrawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === unrenewedDrawerReqSeq) unrenewedDrawer.value.loading = false
  }
}

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics('subscription',
  (days, start, end, signal) => api.getSubscriptionAnalytics(days, start, end, signal),
  {
    days: 365,
    onLoaded: (d) => {
      const opts = (d.monthly || []).filter(m => m.expired_users > 0)
      const mature = opts.filter(m => m.mature)
      const pick = mature.length ? mature[mature.length - 1] : opts[opts.length - 1]
      if (pick) {
        // 自动回退/切换月份时同步重置筛选，并刷新已打开的未续订抽屉第 1 页
        const monthChanged = !opts.some(m => m.month === selectedMonth.value)
        if (monthChanged) {
          selectedMonth.value = pick.month
          followupFilter.value = 'all'
          if (unrenewedDrawer.value.open) {
            unrenewedDrawer.value.page = 1
            loadUnrenewedDrawer()
          }
        }
        loadUnrenewed()
      } else {
        selectedMonth.value = ''
        unrenewed.value = null
        followupMap.value = {}
        unrenewedError.value = ''
      }
    }
  })

const exportingUnrenewed = ref(false)

function openSchoolDrawer() {
  schoolDrawer.value.q = ''
  schoolDrawer.value.page = 1
  schoolDrawer.value.open = true
  loadSubSchoolDrawer()
}

function openUnrenewedDrawer() {
  unrenewedDrawer.value.q = ''
  unrenewedDrawer.value.page = 1
  unrenewedDrawer.value.open = true
  loadUnrenewedDrawer()
}

function onMonthChange() {
  followupFilter.value = 'all'
  loadUnrenewed()
  if (unrenewedDrawer.value.open) {
    unrenewedDrawer.value.page = 1
    loadUnrenewedDrawer()
  }
}

async function loadUnrenewed() {
  if (!selectedMonth.value) return
  const mySeq = ++unrenewedReqSeq
  unrenewedLoading.value = true
  unrenewedError.value = ''
  try {
    const res = await api.getUnrenewedAccounts(selectedMonth.value, 200)
    if (mySeq !== unrenewedReqSeq) return
    unrenewed.value = res.data
    loadUnrenewedFollowups(res.data?.rows || [])
  } catch (e) {
    if (mySeq !== unrenewedReqSeq) return
    unrenewed.value = null
    followupMap.value = {}
    unrenewedError.value = e.message || '未续订名单加载失败'
  } finally {
    if (mySeq === unrenewedReqSeq) unrenewedLoading.value = false
  }
}

async function exportUnrenewed() {
  if (!selectedMonth.value || exportingUnrenewed.value) return
  exportingUnrenewed.value = true
  try {
    await api.downloadExport('unrenewed', range.value.days, range.value.start, range.value.end,
      '&month=' + encodeURIComponent(selectedMonth.value))
  } catch (e) {
    showToast(e.message || '导出失败', 'error')
  } finally {
    exportingUnrenewed.value = false
  }
}

const summary = computed(() => data.value?.summary || {})
const immatureCount = computed(() => (data.value?.monthly || []).filter(m => !m.mature).length)

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '期满订阅用户', value: s.expired_users || 0, unit: '人', icon: 'clock', caption: `共 ${(data.value?.monthly || []).length} 个期满月份`, decimals: 0 },
    { label: '已续订用户', value: s.renewed_users || 0, unit: '人', icon: 'users', caption: '期满后 90 天内再下单', decimals: 0 },
    { label: '续订率（全部月份）', value: Number(s.renewal_rate || 0), unit: '%', icon: 'chart', caption: '含观察期未满的月份', decimals: 2 },
    { label: '观察期已满续订率', value: Number(s.mature_renewal_rate || 0), unit: '%', icon: 'target', caption: `${s.mature_month_count || 0} 个月份已满 90 天`, decimals: 2 },
    { label: '期满未续订用户', value: (s.expired_users || 0) - (s.renewed_users || 0), unit: '人', icon: 'alert', caption: `${s.immature_month_count || 0} 个月份观察期未满`, decimals: 0 },
    { label: '续订观察期', value: data.value?.window_days || 90, unit: '天', icon: 'calendar', caption: '期满日后 90 天内再下单', decimals: 0 }
  ]
})

const monthlyOption = computed(() => {
  const ms = data.value?.monthly || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const m = ms[ps[0].dataIndex]
        if (!m) return ''
        return `${escapeHtml(m.month)}（${escapeHtml(m.term)}）${m.mature ? '' : ' · 观察期未满'}<br/>`
          + `期满 ${fmtNum(m.expired_users)} 人<br/>续订 ${fmtNum(m.renewed_users)} 人<br/>续订率 ${fmtPct(m.renewal_rate)}`
      }
    },
    legend: topLegend(['已续订', '未续订', '续订率']),
    grid: cartesianGrid(52, 20),
    xAxis: categoryAxis(ms.map(m => m.month), { interval: 0, rotate: ms.length > 8 ? 30 : 0 }),
    yAxis: [
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
      valueAxis({ percent: true, splitLine: false, max: 100 })
    ],
    series: [
      {
        name: '已续订', type: 'bar', stack: 'u', barMaxWidth: 24,
        data: ms.map(m => ({
          value: m.renewed_users,
          itemStyle: { color: m.mature ? CHART_COLORS.primary : CHART_COLORS.primaryMuted, borderRadius: [0, 0, 0, 0] }
        }))
      },
      {
        name: '未续订', type: 'bar', stack: 'u', barMaxWidth: 24,
        data: ms.map(m => ({
          value: Math.max(0, m.expired_users - m.renewed_users),
          itemStyle: { color: m.mature ? CHART_COLORS.slateLight : CHART_COLORS.axisLine, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
        }))
      },
      lineSeries('续订率', ms.map(m => m.renewal_rate), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, showSymbol: true, symbol: 'circle', symbolSize: 5,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', distance: 6, formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slateDark }
      })
    ]
  }
})

const timingOption = computed(() => {
  const ts = data.value?.timing || []
  if (!ts.length) return null
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const t = ts[ps[0].dataIndex]
        if (!t) return ''
        return `${escapeHtml(t.label)}<br/>续订 ${fmtNum(t.users)} 人 · 占比 ${fmtPct(t.share)}`
      }
    },
    grid: { left: 8, right: 108, bottom: 16, top: 28, containLabel: true },
    xAxis: valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
    yAxis: {
      type: 'category', data: ts.map(t => t.label),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, width: 120, overflow: 'truncate' },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: ts.map(t => t.users), barMaxWidth: 16,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: { show: true, position: 'right', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate, formatter: (p) => `${fmtNum(p.value)}（${ts[p.dataIndex]?.share ?? 0}%）` }
    }]
  }
})

const gradeOption = computed(() => {
  const gs = [...(data.value?.by_grade || [])].sort((a, b) => a.expired_users - b.expired_users)
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const g = gs[ps[0].dataIndex]
        if (!g) return ''
        return `${escapeHtml(g.grade_name)}<br/>期满 ${fmtNum(g.expired_users)} 人<br/>续订 ${fmtNum(g.renewed_users)} 人<br/>续订率 ${fmtPct(g.renewal_rate)}`
      }
    },
    grid: { left: 8, right: 56, bottom: 12, top: 28, containLabel: true },
    xAxis: valueAxis({ percent: true }),
    yAxis: {
      type: 'category', data: gs.map(g => g.grade_name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, hideOverlap: true, width: 120, overflow: 'truncate' },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: gs.map(g => g.renewal_rate), barMaxWidth: 16,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: { show: true, position: 'right', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate }
    }]
  }
})

const filteredUnrenewed = computed(() => {
  const rows = unrenewed.value?.rows || []
  if (!canFollowup.value || followupFilter.value === 'all') return rows
  return rows.filter(r => (followupMap.value[unrenewedKey(r)]?.status || 'pending') === followupFilter.value)
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange :initial-days="365" initial-key="365d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出续订汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <SkeletonBlock v-if="!data && loading" key="sub-skel" preset="kpi" :count="6" />
      <div v-else-if="data" key="sub-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid six">
        <KpiCard
          v-for="(k, i) in kpis"
          :key="k.label"
          :label="k.label"
          :value="k.value"
          :unit="k.unit"
          :decimals="k.decimals"
          :icon="k.icon"
          :caption="k.caption"
          :stagger-index="i"
        />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="chart" />月度续订率（期满用户 / 续订用户 / 续订率）</div>
          <span v-if="immatureCount" class="immature-hint">
            <Icon name="info" :size="13" />近 {{ immatureCount }} 个月观察期未满
          </span>
        </div>
        <div class="kpi-caption sub-note">
          口径：按家长下单账号去重；期满 = 刊物服务期在当月结束；续订 = 当月最后下单之后、且不晚于期满日 + 90 天内再下单（含多孩/补订，跨学期可能错峰）。浅色柱表示观察期未满的月份，续订率仍会继续上升。
        </div>
        <EChart :option="monthlyOption" :empty="!(data.monthly || []).length" height="320px" mobile-height="240px" name="期满续订-月度续订率" />
      </div>

      <div v-if="timingOption" class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="refresh" />续订时效分布（续订下单时间距期满日）</div>
        </div>
        <div class="kpi-caption sub-note">口径：区间内全部续订用户按「下单时间相对服务期满日」分桶。</div>
        <EChart :option="timingOption" height="230px" mobile-height="210px" name="期满续订-时效分布" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" />各年级续订率</div>
          </div>
          <EChart
            v-if="(data.by_grade || []).length"
            :option="gradeOption"
            :height="`${Math.max(420, (data.by_grade || []).length * 32 + 60)}px`"
            :mobile-height="`${Math.max(360, (data.by_grade || []).length * 28 + 60)}px`"
            preserve-landscape-height
            name="期满续订-年级续订率"
          />
          <EmptyState v-else compact title="暂无年级续订数据" />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="database" />期满用户 TOP 15 学校</div>
            <button class="btn-more" type="button" @click="openSchoolDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <div class="table-scroll table-scroll-y table-sticky-first sub-table">
            <table class="data-table">
              <thead>
                <tr><th>学校</th><th>省 / 市</th><th class="num">期满用户</th><th class="num">续订用户</th><th class="num" title="基准 30%">续订率（基准 30%）</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in data.by_school" :key="s.school_id">
                  <td>{{ s.school_name }}</td>
                  <td>{{ s.province_name }} {{ s.city_name }}</td>
                  <td class="num">{{ fmtNum(s.expired_users) }}</td>
                  <td class="num">{{ fmtNum(s.renewed_users) }}</td>
                  <td class="num"><span class="rate-pill" :class="s.renewal_rate >= 30 ? 'rate-above' : 'rate-below'">{{ Number(s.renewal_rate || 0).toFixed(2) }}%</span></td>
                </tr>
                <tr v-if="!data.by_school || !data.by_school.length"><td colspan="5" class="table-empty"><EmptyState compact title="暂无数据" /></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="chart-head">
          <div class="card-title"><Icon name="receipt" />期满未续订名单</div>
          <div class="sub-head-actions">
            <select class="btn-mini sub-month-select" v-model="selectedMonth" @change="onMonthChange">
              <option v-for="m in monthOptions" :key="m.month" :value="m.month">
                {{ m.month }}（{{ m.term }}{{ m.mature ? '' : ' · 观察期未满' }}）
              </option>
            </select>
            <button class="btn-more" type="button" :disabled="!selectedMonth" @click="openUnrenewedDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
            <button type="button" class="btn-outline" :disabled="!selectedMonth || exportingUnrenewed" @click="exportUnrenewed">{{ exportingUnrenewed ? '导出中…' : '导出未续订名单 Excel' }}</button>
          </div>
        </div>
        <div class="kpi-caption sub-note">展示按期满日排序的前 200 条（导出前 2000 条），手机号已脱敏。</div>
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

        <SkeletonBlock v-if="unrenewedLoading" preset="lines" :count="6" />
        <EmptyState
          v-else-if="unrenewedError"
          tone="error"
          title="未续订名单加载失败"
          :description="unrenewedError"
          retry
          @retry="loadUnrenewed"
        />
        <EmptyState
          v-else-if="!unrenewed || unrenewed.count === 0"
          compact
          title="该月份暂无未续订用户"
        />
        <EmptyState
          v-else-if="!filteredUnrenewed.length"
          compact
          title="当前筛选条件下暂无名单"
          description="切换其他跟进状态查看"
          :retry="followupFilter !== 'all'"
          retry-text="查看全部"
          @retry="followupFilter = 'all'"
        />
        <div v-else class="table-scroll table-scroll-y table-sticky-first sub-table">
          <table class="data-table">
            <thead>
              <tr><th>学校</th><th>省 / 市</th><th>年级</th><th>期满日</th><th>手机号（脱敏）</th><th class="num">用户编号</th><th v-if="canFollowup">跟进状态</th></tr>
            </thead>
            <tbody>
              <tr v-for="r in filteredUnrenewed" :key="unrenewedKey(r)">
                <td>{{ r.school_name }}</td>
                <td>{{ r.province_name }} {{ r.city_name }}</td>
                <td>{{ r.grade_name }}</td>
                <td class="mono">{{ r.expire_end }}</td>
                <td class="mono">{{ r.mobile }}</td>
                <td class="num">{{ r.uid }}</td>
                <td v-if="canFollowup" class="fu-cell">
                  <span class="fu-badge" :class="'fu-' + (followupMap[unrenewedKey(r)]?.status || 'pending')">{{ FOLLOWUP_LABELS[followupMap[unrenewedKey(r)]?.status || 'pending'] }}</span>
                  <button class="btn-mini" type="button" @click="openUnrenewedFollowup(r)">跟进</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      </div>
      <EmptyState v-else key="sub-empty" tone="error" title="期满续订数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>

    <DataDrawer
      :open="schoolDrawer.open"
      title="期满用户学校排行（全量）"
      subtitle="按期满用户数降序"
      :columns="schoolDrawerCols"
      :rows="schoolDrawer.rows"
      :total="schoolDrawer.total"
      :page="schoolDrawer.page"
      :page-size="schoolDrawer.pageSize"
      :loading="schoolDrawer.loading"
      :error="schoolDrawer.error"
      search-placeholder="搜索学校、省份或城市"
      @close="schoolDrawer.open = false"
      @update:page="p => { schoolDrawer.page = p; loadSubSchoolDrawer() }"
      @update:page-size="s => { schoolDrawer.pageSize = s; schoolDrawer.page = 1; loadSubSchoolDrawer() }"
      @search="kw => { schoolDrawer.q = kw; schoolDrawer.page = 1; loadSubSchoolDrawer() }"
    />

    <DataDrawer
      :open="unrenewedDrawer.open"
      :title="`期满未续订名单 · ${selectedMonth}`"
      subtitle="全量检索，手机号已脱敏"
      width="920px"
      :columns="unrenewedDrawerCols"
      :rows="unrenewedDrawer.rows"
      :total="unrenewedDrawer.total"
      :page="unrenewedDrawer.page"
      :page-size="unrenewedDrawer.pageSize"
      :loading="unrenewedDrawer.loading"
      :error="unrenewedDrawer.error"
      search-placeholder="搜索学校、年级或用户编号"
      @close="unrenewedDrawer.open = false"
      @update:page="p => { unrenewedDrawer.page = p; loadUnrenewedDrawer() }"
      @update:page-size="s => { unrenewedDrawer.pageSize = s; unrenewedDrawer.page = 1; loadUnrenewedDrawer() }"
      @search="kw => { unrenewedDrawer.q = kw; unrenewedDrawer.page = 1; loadUnrenewedDrawer() }"
    >
      <template #tools>
        <button type="button" class="btn-mini" :disabled="!selectedMonth || exportingUnrenewed" @click="exportUnrenewed">{{ exportingUnrenewed ? '导出中…' : '导出未续订名单 Excel' }}</button>
      </template>
    </DataDrawer>

    <FollowupModal
      :open="followupModal.open"
      entity-type="unrenewed_user"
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
.sub-table { --table-max-h: 460px; }
.table-empty { text-align: center; color: var(--text-muted); padding: 24px 12px !important; }
.immature-hint {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--status-warn-bg);
  color: var(--status-warn);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
}
.sub-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
.followup-filters { margin: 0 0 12px; }
.rate-pill {
  display: inline-block;
  padding: 1px 7px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 600;
  font-family: var(--font-mono);
}
.rate-above { background: var(--status-ok-bg); color: var(--status-ok); }
.rate-below { background: var(--status-orange-bg); color: var(--status-orange); }
@media (max-width: 768px) {
  .sub-month-select {
    width: 100%;
    flex: 1 1 100%;
    min-height: var(--control-h-md);
  }
  .sub-head-actions {
    margin-left: 0;
    width: 100%;
    flex-wrap: wrap;
    gap: 8px;
  }
  .sub-head-actions .btn-more { margin-left: 0; flex: 1 1 auto; justify-content: center; min-height: var(--control-h-md); }
  .sub-head-actions .btn-outline { flex: 1 1 auto; justify-content: center; min-height: var(--control-h-md); }
}
</style>
