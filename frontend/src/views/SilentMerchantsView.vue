<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import FollowupModal from '../components/FollowupModal.vue'
import { fmtNum, fmtMoney } from '../utils/format'
import { useStore, showToast, hasPage } from '../store'
import { useRouteState } from '../composables/useRouteState'
import { FOLLOWUP_LABELS } from '../utils/constants'

const { state } = useStore()
const { routeQuery, patchQuery, navigateTo } = useRouteState()
const canDetail = computed(() => hasPage('detail'))
const canFollowup = computed(() => hasPage('silent_merchants'))
const followupMap = ref({})
const followupError = ref('')
const followupModal = ref({ open: false, key: '', name: '', record: null })
const seasonTipOpen = ref(false)

let followupReqSeq = 0
async function loadFollowups(rows) {
  const mySeq = ++followupReqSeq
  followupError.value = ''
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(r => r.merchant_no).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('silent_merchant', keys)
    if (mySeq !== followupReqSeq) return
    followupMap.value = res.data || {}
  } catch (e) {
    if (mySeq !== followupReqSeq) return
    followupError.value = '跟进状态加载失败：' + (e.message || '未知错误')
  }
}
function openFollowup(row) {
  followupModal.value = {
    open: true,
    key: row.merchant_no,
    name: row.name,
    record: followupMap.value[row.merchant_no] || null
  }
}
function onFollowupSaved(rec) {
  followupReqSeq += 1
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}

const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const data = ref(null)
const baselineSummary = ref(null)
const baselineMinDays = ref(30)
const q = ref('')
const appliedQ = ref('')
const channel = ref('')
const level = ref('')
const minDays = ref(30)
const page = ref(1)
const pageSize = ref(20)

const levelOptions = [
  { value: '', label: '全部等级' },
  { value: 'warn', label: '提醒 30-59天' },
  { value: 'high', label: '重点关注 60-89天' },
  { value: 'danger', label: '高风险 ≥90天' }
]
const channelOptions = [
  { value: '', label: '全部渠道' },
  { value: 'abc', label: '农行' },
  { value: 'llpay', label: '连连' }
]

let reqSeq = 0
let baselineReqSeq = 0

async function loadBaselineSummary(daysVal) {
  const mySeq = ++baselineReqSeq
  try {
    const r = await api.getSilentMerchants(1, 1, '', '', '', daysVal)
    if (mySeq !== baselineReqSeq) return
    if (r.data?.summary) {
      baselineSummary.value = r.data.summary
      baselineMinDays.value = daysVal
    }
  } catch (_) {
    // 基线汇总补拉失败时保留当前 summary 回退展示
  }
}

async function load() {
  const mySeq = ++reqSeq
  loading.value = true
  error.value = ''
  try {
    const r = await api.getSilentMerchants(page.value, pageSize.value, appliedQ.value, channel.value, level.value, minDays.value)
    if (mySeq !== reqSeq) return
    data.value = r.data
    if (!level.value && !appliedQ.value && !channel.value) {
      ++baselineReqSeq
      baselineSummary.value = r.data?.summary || null
      baselineMinDays.value = minDays.value
    } else if (baselineSummary.value === null || baselineMinDays.value !== minDays.value) {
      loadBaselineSummary(minDays.value)
    }
    loadFollowups(r.data?.rows || [])
  } catch (e) {
    if (mySeq !== reqSeq) return
    error.value = e.message || '加载失败'
  } finally {
    if (mySeq === reqSeq) loading.value = false
  }
}
function syncQuery() {
  patchQuery({
    q: appliedQ.value,
    channel: channel.value,
    level: level.value,
    min_days: minDays.value !== 30 ? minDays.value : '',
    page: page.value > 1 ? page.value : ''
  })
}
function onFilter() { appliedQ.value = q.value.trim(); page.value = 1; syncQuery(); load() }
function clearFilters() {
  q.value = ''
  appliedQ.value = ''
  channel.value = ''
  level.value = ''
  minDays.value = 30
  page.value = 1
  syncQuery()
  load()
}
function onPage(p) { page.value = p; syncQuery(); load() }
function onPageSize(e) { pageSize.value = Number(e.target.value); page.value = 1; syncQuery(); load() }
function goMerchantDetail(row) { navigateTo('detail', { merchant: row.name }) }

function selectTriage(nextLevel) {
  if (level.value === nextLevel && (nextLevel !== 'danger' || minDays.value === 90)) {
    level.value = ''
    minDays.value = 30
  } else {
    level.value = nextLevel
    if (nextLevel === 'danger' && minDays.value < 90) minDays.value = 90
    else if (nextLevel !== 'danger') minDays.value = 30
  }
  page.value = 1
  syncQuery()
  load()
}

const hasFilter = computed(() => Boolean(appliedQ.value || channel.value || level.value || minDays.value !== 30))

async function exportExcel() {
  if (exporting.value) return
  exporting.value = true
  try {
    const parts = [`min_days=${encodeURIComponent(minDays.value)}`]
    if (appliedQ.value) parts.push(`q=${encodeURIComponent(appliedQ.value)}`)
    if (channel.value) parts.push(`channel=${encodeURIComponent(channel.value)}`)
    if (level.value) parts.push(`level=${encodeURIComponent(level.value)}`)
    await api.downloadExport('silent_merchants', 90, null, null, '&' + parts.join('&'))
    showToast(hasFilter.value ? '已按当前筛选条件导出沉默商户明细' : `已导出全部沉默商户（≥${minDays.value} 天）明细`, 'success')
  } catch (e) {
    showToast(e.message || '导出失败', 'error')
  } finally {
    exporting.value = false
  }
}

const triageSummary = computed(() => baselineSummary.value || data.value?.summary || { total: 0, warn: 0, high: 0, danger: 0, max_days: 0 })
const triageCards = computed(() => {
  const s = triageSummary.value
  return [
    { key: '', label: '沉默商户总数', value: s.total || 0, icon: 'users', caption: `≥ ${baselineMinDays.value} 天无订单`, tone: 'neutral' },
    { key: 'warn', label: '提醒 30-59天', value: s.warn || 0, icon: 'clock', caption: '需关注', tone: 'warn' },
    { key: 'high', label: '重点关注 60-89天', value: s.high || 0, icon: 'alert', caption: '建议跟进', tone: 'warn' },
    { key: 'danger', label: '高风险 ≥90天', value: s.danger || 0, icon: 'alert', caption: `最长 ${s.max_days || 0} 天 · 点击分诊`, tone: 'err', pulse: true }
  ]
})

const totalPages = computed(() => data.value ? Math.ceil(data.value.total / pageSize.value) : 0)
const pages = computed(() => {
  const t = totalPages.value
  const cur = page.value
  const nums = []
  for (let i = 1; i <= t; i++) {
    if (i === 1 || i === t || Math.abs(i - cur) <= 2) nums.push(i)
  }
  const out = []
  for (let idx = 0; idx < nums.length; idx++) {
    if (idx > 0 && nums[idx] - nums[idx - 1] > 1) out.push('…')
    out.push(nums[idx])
  }
  return out
})
function fmtDate(s) { return s || '—' }

function currentFilterSig() {
  return `${appliedQ.value}|${channel.value}|${level.value}|${minDays.value}|${page.value}`
}
function applyQueryToState(rq) {
  const r = rq || {}
  const nextQ = r.q ? String(r.q) : ''
  const nextAppliedQ = nextQ.trim()
  const nextChannel = (r.channel && ['abc', 'llpay'].includes(r.channel)) ? r.channel : ''
  const nextLevel = (r.level && ['warn', 'high', 'danger'].includes(r.level)) ? r.level : ''
  const md = Number(r.min_days)
  const nextMinDays = [30, 60, 90, 180].includes(md) ? md : 30
  const pg = Number(r.page)
  const nextPage = (Number.isFinite(pg) && pg >= 1) ? Math.floor(pg) : 1
  const nextSig = `${nextAppliedQ}|${nextChannel}|${nextLevel}|${nextMinDays}|${nextPage}`
  if (nextSig === currentFilterSig()) return false
  q.value = nextQ
  appliedQ.value = nextAppliedQ
  channel.value = nextChannel
  level.value = nextLevel
  minDays.value = nextMinDays
  page.value = nextPage
  return true
}

watch(routeQuery, (rq) => {
  if (applyQueryToState(rq)) load()
})

onMounted(() => {
  applyQueryToState(routeQuery.value)
  load()
})

onUnmounted(() => {
  reqSeq += 1
  baselineReqSeq += 1
  followupReqSeq += 1
})
</script>

<template>
  <div class="analytics-page">
    <Transition name="slide-down">
      <div v-if="error" class="error-banner dash-error-banner" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="btn-mini" @click="load">重试</button>
      </div>
    </Transition>

    <div class="card">
      <div class="chart-head silent-head">
        <div class="silent-title-group">
          <div class="card-title"><Icon name="alert" />沉默商户监控</div>
          <button class="season-pill" type="button" :aria-expanded="seasonTipOpen" @click="seasonTipOpen = !seasonTipOpen">
            <Icon name="info" :size="13" />
            寒暑假 / 非征订季说明
            <Icon name="chevron" :size="12" :class="{ 'chevron-open': seasonTipOpen }" />
          </button>
        </div>
        <button type="button" class="btn-outline export-btn" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : (hasFilter ? '导出筛选明细 Excel' : '导出明细 Excel') }}</button>
      </div>
      <div class="season-collapse" :class="{ open: seasonTipOpen }" :inert="!seasonTipOpen">
        <div class="season-collapse-inner">
          <p class="desc season-desc">
            商户长期无订单可能被渠道暂停交易。按最后有订单日期分级：提醒 30-59 天、重点关注 60-89 天、高风险 ≥90 天。
            杂志按学期征订，寒暑假及非征订季（1–2 月、7–8 月）订单自然回落，建议优先关注「高风险 ≥90 天」或「跨学期 ≥180 天」无订单商户。
          </p>
        </div>
      </div>
      <div class="filters">
        <div class="ipt-clear-wrap">
          <input v-model="q" class="ipt" aria-label="搜索沉默商户名称或商户号" placeholder="搜索商户名称 / 商户号" @keyup.enter="onFilter" />
          <button v-if="q" type="button" class="ipt-clear-btn" aria-label="清空关键词" @click="q = ''; onFilter()">×</button>
        </div>
        <select v-model="channel" class="ipt" aria-label="按渠道筛选" @change="onFilter">
          <option v-for="o in channelOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <select v-model="level" class="ipt" aria-label="按风险等级筛选" @change="onFilter">
          <option v-for="o in levelOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <select v-model.number="minDays" class="ipt" aria-label="按沉默天数筛选" @change="onFilter">
          <option :value="30">≥ 30 天无订单</option>
          <option :value="60">≥ 60 天无订单</option>
          <option :value="90">≥ 90 天无订单</option>
          <option :value="180">≥ 180 天（跨学期）无订单</option>
        </select>
        <button type="button" class="btn-primary" @click="onFilter">筛选</button>
      </div>
    </div>

    <Transition name="panel-reveal" mode="out-in">
      <SkeletonBlock v-if="!data && loading" key="sm-skel" preset="kpi" :count="4" />

      <div v-else-if="data" key="sm-body" class="page-stack">
      <div class="kpi-grid triage-grid">
        <KpiCard
          v-for="(c, i) in triageCards"
          :key="c.label"
          :label="c.label"
          :value="c.value"
          :icon="c.icon"
          :caption="c.caption"
          :danger="c.tone === 'err'"
          :pulse="c.pulse"
          interactive
          :active="Boolean(level) && level === c.key"
          :stagger-index="i"
          @click="selectTriage(c.key)"
        />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="users" />商户列表 <span class="meta">共 {{ data.total }} 家</span></div>
          <span v-if="level" class="triage-tag">分诊中：{{ levelOptions.find(o => o.value === level)?.label }}</span>
        </div>
        <Transition name="slide-down">
          <div v-if="followupError" class="error-banner" role="alert">{{ followupError }}</div>
        </Transition>
        <EmptyState
          v-if="!data.rows.length"
          compact
          title="当前筛选条件下无沉默商户"
          description="可点击上方分诊卡或调整筛选条件"
          :retry="hasFilter"
          retry-text="清空筛选"
          @retry="clearFilters"
        />
        <div v-else class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th>商户名称</th>
                <th>渠道</th>
                <th>最后下单</th>
                <th class="num">沉默天数</th>
                <th>风险等级</th>
                <th class="num">近 90 天订单数</th>
                <th class="num">近 90 天 GMV（元）</th>
                <th class="num">累计 GMV（元）</th>
                <th v-if="canFollowup">跟进状态</th>
                <th v-if="canDetail">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="r in data.rows"
                :key="r.merchant_no"
                :class="{ 'row-danger': r.level === 'danger' }"
              >
                <td class="merchant-col" :title="`${r.name} (${r.merchant_no})`">
                  <b class="merchant-name">{{ r.name }}</b>
                  <span class="mono sub merchant-no">{{ r.merchant_no }}</span>
                </td>
                <td>{{ r.channel_label }}</td>
                <td class="mono">{{ fmtDate(r.last_order_date) }}</td>
                <td class="num mono">{{ r.silent_days }} 天</td>
                <td><span class="badge-level" :class="'lv-' + r.level">{{ r.level_label }}</span></td>
                <td class="num mono">{{ fmtNum(r.orders90) }}</td>
                <td class="num mono">¥{{ fmtMoney(r.gmv90) }}</td>
                <td class="num mono">¥{{ fmtMoney(r.gmv_all) }}</td>
                <td v-if="canFollowup" class="fu-cell">
                  <span class="fu-badge" :class="'fu-' + (followupMap[r.merchant_no]?.status || 'pending')">{{ FOLLOWUP_LABELS[followupMap[r.merchant_no]?.status || 'pending'] }}</span>
                  <button class="btn-mini" type="button" @click="openFollowup(r)">跟进</button>
                </td>
                <td v-if="canDetail"><button class="btn-mini" type="button" @click="goMerchantDetail(r)">去对账</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="pager">
          <span>每页
            <select class="ipt-small" aria-label="每页显示条数" :value="pageSize" @change="onPageSize">
              <option :value="20">20</option><option :value="50">50</option><option :value="100">100</option>
            </select> 条
          </span>
          <div class="pager-btns">
            <button type="button" class="btn-mini" :disabled="page <= 1" @click="onPage(page - 1)">上一页</button>
            <template v-for="(p, idx) in pages" :key="typeof p === 'number' ? p : `dots-${idx}`">
              <span v-if="p === '…'" class="pager-dots">…</span>
              <button v-else type="button" class="btn-mini pager-num" :class="{ active: p === page }" @click="onPage(p)">{{ p }}</button>
            </template>
            <span class="pager-compact mono">{{ page }} / {{ totalPages }}</span>
            <button type="button" class="btn-mini" :disabled="page >= totalPages" @click="onPage(page + 1)">下一页</button>
          </div>
        </div>
        </div>
      </div>
      <EmptyState v-else key="sm-empty" tone="error" title="沉默商户数据加载失败" :description="error || '请检查网络后重试'" retry @retry="load" />
    </Transition>

    <FollowupModal
      :open="followupModal.open"
      entity-type="silent_merchant"
      :entity-key="followupModal.key"
      :entity-name="followupModal.name"
      :initial-record="followupModal.record"
      @close="followupModal.open = false"
      @saved="onFollowupSaved"
    />
  </div>
</template>

<style scoped>
.triage-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.silent-head { margin-bottom: 12px; gap: 10px; align-items: center; }
.silent-title-group { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; min-width: 0; }
.silent-title-group .card-title { margin-bottom: 0; }
.season-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border);
  background: var(--surface-subtle);
  color: var(--text-sub);
  font-size: 11px;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 150ms var(--ease-out-expo), color 150ms var(--ease-out-expo);
}
.season-pill:hover { border-color: var(--primary-border); color: var(--primary); }
.season-pill svg:last-child { transition: transform 180ms var(--ease-out-expo); }
.chevron-open { transform: rotate(90deg); }
.season-collapse {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows 220ms var(--ease-out-expo), opacity 180ms var(--ease-out-expo);
}
.season-collapse.open {
  grid-template-rows: 1fr;
  opacity: 1;
}
.season-collapse-inner { min-height: 0; overflow: hidden; }
.season-desc { margin: 0 0 12px; padding: 8px 12px; background: var(--surface-subtle); border-radius: var(--radius-control); border: 1px solid var(--border-subtle); }
.desc { font-size: 12px; color: var(--text-muted); line-height: 1.6; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.filters .ipt { min-width: 148px; }
.filters .btn-primary { height: var(--control-h-md); padding: 0 18px; }
.ipt-clear-wrap { position: relative; display: inline-flex; align-items: center; flex: 0 1 240px; min-width: 180px; }
.ipt-clear-wrap .ipt { width: 100%; padding-right: 30px; }
.ipt-clear-btn {
  position: absolute;
  right: 6px;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  line-height: 1;
}
.ipt-clear-btn:hover { background: var(--surface-hover); color: var(--text-main); }
.badge-level { display: inline-block; padding: 2px 8px; border-radius: var(--radius-pill); font-size: 11px; white-space: nowrap; }
.lv-warn { background: var(--status-warn-bg); color: var(--status-warn); }
.lv-high { background: var(--status-orange-bg); color: var(--status-orange); font-weight: 600; }
.lv-danger { background: var(--status-err-bg); color: var(--status-err-text); font-weight: 600; }
.triage-tag {
  font-size: 11px;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--status-err-bg);
  color: var(--status-err-text);
  font-weight: 500;
}
.row-danger td { background: var(--row-danger-bg); }
.row-danger td:first-child { border-left: 3px solid var(--status-err); }
.row-danger:hover td { background: var(--row-danger-hover-bg); }
.sub { font-size: 11px; color: var(--text-muted); }
.merchant-col { max-width: 220px; }
.merchant-name, .merchant-no { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pager { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 14px; font-size: 12px; color: var(--text-sub); }
.pager-btns { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.pager-dots { padding: 0 4px; color: var(--text-muted); }
.pager-compact { display: none; padding: 0 8px; font-size: 12px; color: var(--text-sub); }
.btn-mini.active { background: var(--primary); color: var(--text-on-primary); border-color: var(--primary); }
.export-btn { margin-left: auto; }
@media (max-width: 1024px) {
  .triage-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .merchant-col { max-width: 148px; }
  .export-btn { margin-left: 0; width: 100%; justify-content: center; }
  .filters { gap: 8px; }
  .filters .ipt { flex: 1 1 calc(50% - 4px); min-width: 0; height: var(--control-h-md); }
  .ipt-clear-wrap { flex: 1 1 100%; min-width: 0; }
  .filters .btn-primary { width: 100%; justify-content: center; }
  .pager { justify-content: center; }
}
@media (max-width: 480px) {
  .pager-num, .pager-dots { display: none; }
  .pager-compact { display: inline-block; }
}
@media (max-width: 420px) {
  .filters .btn-primary { width: 100%; justify-content: center; }
}
</style>
