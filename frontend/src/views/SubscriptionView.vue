<script setup>
import { ref, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import FollowupModal from '../components/FollowupModal.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { useStore } from '../store'

const { state } = useStore()
const canFollowup = computed(() => ['admin', 'ops'].includes(state.user?.role))
const followupMap = ref({})
const followupModal = ref({ open: false, key: '', name: '', record: null })
const FOLLOWUP_LABELS = { pending: '待跟进', following: '跟进中', recovered: '已恢复', churned: '确认流失' }
function unrenewedKey(r) {
  return `${selectedMonth.value}:${r.school_name || ''}:${r.mobile || ''}`.slice(0, 128)
}
async function loadUnrenewedFollowups(rows) {
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(unrenewedKey).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('unrenewed_user', keys)
    followupMap.value = res.data || {}
  } catch (_) {}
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
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}
import { fmtNum, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const monthOptions = computed(() => (data.value?.monthly || []).filter(m => m.expired_users > 0))
const selectedMonth = ref('')
const unrenewed = ref(null)
const unrenewedLoading = ref(false)

const schoolDrawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let schoolDrawerReqSeq = 0
const schoolDrawerCols = [
  { key: 'rank', label: '#', align: 'right', mono: true },
  { key: 'school_name', label: '学校' },
  { key: 'province_name', label: '省份' },
  { key: 'city_name', label: '城市' },
  { key: 'expired_users', label: '到期账号', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'renewed_users', label: '续订账号', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'renewal_rate', label: '续订率', align: 'right', mono: true, format: v => v + '%' }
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
  { key: 'expire_end', label: '到期日', mono: true },
  { key: 'mobile', label: '手机号（脱敏）', mono: true },
  { key: 'uid', label: '账号 UID', align: 'right', mono: true }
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

const { range, data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics('subscription',
  (days, start, end) => api.getSubscriptionAnalytics(days, start, end),
  {
    days: 365,
    onLoaded: (d) => {
      const opts = (d.monthly || []).filter(m => m.expired_users > 0)
      const mature = opts.filter(m => m.mature)
      const pick = mature.length ? mature[mature.length - 1] : opts[opts.length - 1]
      if (pick) {
        selectedMonth.value = pick.month
        loadUnrenewed()
      } else {
        selectedMonth.value = ''
        unrenewed.value = null
      }
    }
  })

async function loadUnrenewed() {
  if (!selectedMonth.value) return
  unrenewedLoading.value = true
  try {
    const res = await api.getUnrenewedAccounts(selectedMonth.value, 200)
    unrenewed.value = res.data
    loadUnrenewedFollowups(res.data?.rows || [])
  } catch (e) {
    error.value = e.message || '未续订名单加载失败'
  } finally {
    unrenewedLoading.value = false
  }
}

async function exportUnrenewed() {
  if (!selectedMonth.value) return
  try {
    await api.downloadExport('unrenewed', range.value.days, range.value.start, range.value.end,
      '&month=' + encodeURIComponent(selectedMonth.value))
  } catch (e) {
    error.value = e.message || '导出失败'
  }
}

const summary = computed(() => data.value?.summary || {})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '到期账号数', value: fmtNum(s.expired_users), unit: '户', sub: `共 ${(data.value?.monthly || []).length} 个到期批次` },
    { label: '续订账号数', value: fmtNum(s.renewed_users), unit: '户', sub: '到期后 90 天内再下单' },
    { label: '续订率（全部批次）', value: Number(s.renewal_rate || 0).toFixed(2), unit: '%', sub: '含窗口未走完的批次' },
    { label: '已成熟批次续订率', value: Number(s.mature_renewal_rate || 0).toFixed(2), unit: '%', sub: `${s.mature_month_count || 0} 个批次已走完窗口` },
    { label: '到期未续订账号', value: fmtNum((s.expired_users || 0) - (s.renewed_users || 0)), unit: '户', sub: `${s.immature_month_count || 0} 个批次窗口尚未走完` },
    { label: '续订判定窗口', value: data.value?.window_days || 90, unit: '天', sub: '到期日后 90 天内再次下单' }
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
        return `${escapeHtml(m.month)}（${escapeHtml(m.term)}）${m.mature ? '' : ' · 窗口未走完'}<br/>`
          + `到期 ${fmtNum(m.expired_users)} 户<br/>续订 ${fmtNum(m.renewed_users)} 户<br/>续订率 ${m.renewal_rate}%`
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
      { name: '已续订', type: 'bar', stack: 'u', data: ms.map(m => m.renewed_users), barMaxWidth: 24, itemStyle: { color: CHART_COLORS.primary } },
      { name: '未续订', type: 'bar', stack: 'u', data: ms.map(m => Math.max(0, m.expired_users - m.renewed_users)), barMaxWidth: 24, itemStyle: { color: CHART_COLORS.slateLight, borderRadius: [2, 2, 0, 0] } },
      lineSeries('续订率', ms.map(m => m.renewal_rate), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, showSymbol: true, symbol: 'circle', symbolSize: 5,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', distance: 6, formatter: '{c}%', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slateDark }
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
        return `${escapeHtml(t.label)}<br/>续订 ${fmtNum(t.users)} 户 · 占比 ${t.share}%`
      }
    },
    grid: { left: 8, right: 108, bottom: 16, top: 28, containLabel: true },
    xAxis: valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v, type: 'value' }),
    yAxis: {
      type: 'category', data: ts.map(t => t.label),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: ts.map(t => t.users), barMaxWidth: 16,
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 2, 2, 0] },
      label: { show: true, position: 'right', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate, formatter: (p) => `${fmtNum(p.value)}（${ts[p.dataIndex].share}%）` }
    }]
  }
})

const gradeOption = computed(() => {
  const gs = [...(data.value?.by_grade || [])].sort((a, b) => a.expired_users - b.expired_users)
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      confine: true,
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const g = gs[ps[0].dataIndex]
        if (!g) return ''
        return `${escapeHtml(g.grade_name)}<br/>到期 ${fmtNum(g.expired_users)} 户<br/>续订 ${fmtNum(g.renewed_users)} 户<br/>续订率 ${g.renewal_rate}%`
      }
    },
    grid: { left: 8, right: 56, bottom: 12, top: 28, containLabel: true },
    xAxis: valueAxis({ percent: true }),
    yAxis: {
      type: 'category', data: gs.map(g => g.grade_name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, hideOverlap: true },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } }
    },
    series: [{
      type: 'bar', data: gs.map(g => g.renewal_rate), barMaxWidth: 16,
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 2, 2, 0] },
      label: { show: true, position: 'right', formatter: '{c}%', fontSize: 10, fontFamily: MONO_FONT, color: CHART_COLORS.slate }
    }]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="365" initial-key="365d" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出续订分析 Excel</button>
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

      <div class="card chart-card">
        <div class="card-title"><Icon name="chart" />月度续订率（到期账号 / 续订账号 / 续订率）</div>
        <div class="kpi-caption" style="margin-bottom:8px">
          口径：账号（uid）维度；到期 = 订阅服务期在当月结束；续订 = 到期前下单之后、且不晚于到期日 + 90 天内再次下单。
          近 3 个月到期批次的窗口尚未走完，续订率仍会继续上升。
        </div>
        <EChart :option="monthlyOption" height="320px" mobile-height="240px" name="订阅续订-月度续订率" />
      </div>

      <div class="card chart-card" v-if="timingOption">
        <div class="card-title"><Icon name="refresh" />续订时效分布（续订发生时间距到期日）</div>
        <div class="kpi-caption" style="margin-bottom:8px">
          口径：区间内全部续订账号按「下单时间相对服务期到期日」分桶。
        </div>
        <EChart :option="timingOption" height="230px" mobile-height="210px" name="订阅续订-时效分布" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />各年级续订率</div>
          <EChart
            v-if="(data.by_grade || []).length"
            :option="gradeOption"
            :height="`${Math.max(420, (data.by_grade || []).length * 32 + 60)}px`"
            :mobile-height="`${Math.max(360, (data.by_grade || []).length * 28 + 60)}px`"
            preserve-landscape-height
            name="订阅续订-年级续订率"
          />
          <div v-else class="chart-empty">暂无数据</div>
        </div>
        <div class="card chart-card">
          <div class="card-title">
            <Icon name="database" />到期账号 TOP15 学校
            <button class="btn-more" @click="schoolDrawer.open = true; schoolDrawer.page = 1; loadSubSchoolDrawer()">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <div class="table-scroll table-scroll-y table-sticky-first" style="--table-max-h:460px">
            <table class="data-table">
              <thead>
                <tr><th>学校</th><th>省 / 市</th><th class="num">到期账号</th><th class="num">续订账号</th><th class="num">续订率</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in data.by_school" :key="s.school_id">
                  <td>{{ s.school_name }}</td>
                  <td>{{ s.province_name }} {{ s.city_name }}</td>
                  <td class="num">{{ fmtNum(s.expired_users) }}</td>
                  <td class="num">{{ fmtNum(s.renewed_users) }}</td>
                  <td class="num"><b :class="s.renewal_rate >= 30 ? 'growth up' : 'growth down'">{{ Number(s.renewal_rate || 0).toFixed(2) }}%</b></td>
                </tr>
                <tr v-if="!data.by_school || !data.by_school.length"><td colspan="5" style="color:var(--text-muted)">暂无数据</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-title" style="flex-wrap:wrap">
          <Icon name="receipt" />到期未续订名单
          <select class="btn-mini sub-month-select" v-model="selectedMonth" @change="loadUnrenewed">
            <option v-for="m in monthOptions" :key="m.month" :value="m.month">
              {{ m.month }}（{{ m.term }}{{ m.mature ? '' : ' · 窗口未走完' }}）
            </option>
          </select>
          <div class="sub-head-actions">
            <button class="btn-more" :disabled="!selectedMonth" @click="unrenewedDrawer.open = true; unrenewedDrawer.page = 1; loadUnrenewedDrawer()">查看更多 <Icon name="chevron" :size="13" /></button>
            <button class="btn-outline" @click="exportUnrenewed">导出名单 Excel</button>
          </div>
        </div>
        <div class="kpi-caption" style="margin-bottom:10px">
          展示按到期日排序的前 200 条（导出前 2000 条），手机号已脱敏。
        </div>
        <div v-if="unrenewedLoading" class="chart-empty" style="height:120px">加载中...</div>
        <template v-else-if="unrenewed">
          <div v-if="unrenewed.count === 0" class="chart-empty" style="height:120px">该批次暂无未续订账号</div>
          <div v-else class="table-scroll table-scroll-y table-sticky-first" style="--table-max-h:440px">
            <table class="data-table">
              <thead>
                <tr><th>学校</th><th>省 / 市</th><th>年级</th><th>到期日</th><th>手机号（脱敏）</th><th class="num">账号 UID</th><th v-if="canFollowup">跟进状态</th></tr>
              </thead>
              <tbody>
                <tr v-for="r in unrenewed.rows" :key="r.uid">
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
        </template>
      </div>
    </template>

    <DataDrawer
      :open="schoolDrawer.open"
      title="到期账号学校排行（全量）"
      subtitle="按到期账号数降序"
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
      :title="`到期未续订名单 · ${selectedMonth}`"
      subtitle="最多检索前 5000 条，手机号已脱敏"
      width="920px"
      :columns="unrenewedDrawerCols"
      :rows="unrenewedDrawer.rows"
      :total="unrenewedDrawer.total"
      :page="unrenewedDrawer.page"
      :page-size="unrenewedDrawer.pageSize"
      :loading="unrenewedDrawer.loading"
      :error="unrenewedDrawer.error"
      search-placeholder="搜索学校、年级或 UID"
      @close="unrenewedDrawer.open = false"
      @update:page="p => { unrenewedDrawer.page = p; loadUnrenewedDrawer() }"
      @update:page-size="s => { unrenewedDrawer.pageSize = s; unrenewedDrawer.page = 1; loadUnrenewedDrawer() }"
      @search="kw => { unrenewedDrawer.q = kw; unrenewedDrawer.page = 1; loadUnrenewedDrawer() }"
    >
      <template #tools>
        <button class="btn-mini" @click="exportUnrenewed">导出 Excel</button>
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
.fu-cell { white-space: nowrap; }
.fu-cell .btn-mini { margin-left: 6px; }
.fu-badge { display: inline-block; padding: 2px 7px; border-radius: 10px; font-size: 11px; white-space: nowrap; }
.fu-pending { background: var(--border-subtle); color: var(--text-muted); }
.fu-following { background: var(--primary-soft); color: var(--primary); }
.fu-recovered { background: var(--status-ok-bg); color: var(--status-ok); }
.fu-churned { background: var(--status-err-bg); color: var(--status-err); }
.sub-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
@media (max-width: 768px) {
  .sub-month-select {
    width: 100%;
    flex: 1 1 100%;
    min-height: 34px;
  }
  .sub-head-actions {
    margin-left: 0;
    width: 100%;
  }
  .sub-head-actions .btn-more {
    margin-left: 0;
  }
  .sub-head-actions .btn-outline {
    flex: 1 1 auto;
    justify-content: center;
  }
}
</style>
