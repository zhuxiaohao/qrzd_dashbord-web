<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import FollowupModal from '../components/FollowupModal.vue'
import { fmtNum, fmtMoney } from '../utils/format'
import { useStore } from '../store'
import { useRouteState } from '../composables/useRouteState'

const { state } = useStore()
const { routeQuery, patchQuery, navigateTo } = useRouteState()
const canDetail = computed(() => state.user?.role === 'admin')
const canFollowup = computed(() => ['admin', 'ops'].includes(state.user?.role))
const followupMap = ref({})
const followupModal = ref({ open: false, key: '', name: '', record: null })
const FOLLOWUP_LABELS = { pending: '待跟进', following: '跟进中', recovered: '已恢复', churned: '确认流失' }

async function loadFollowups(rows) {
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(r => r.merchant_no).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('silent_merchant', keys)
    followupMap.value = res.data || {}
  } catch (_) {}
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
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}

const loading = ref(false)
const error = ref('')
const data = ref(null)
const q = ref('')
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
const levelText = { warn: '提醒', high: '重点关注', danger: '高风险' }

let reqSeq = 0

async function load() {
  const mySeq = ++reqSeq
  loading.value = true
  error.value = ''
  try {
    const r = await api.getSilentMerchants(page.value, pageSize.value, q.value, channel.value, level.value, minDays.value)
    if (mySeq !== reqSeq) return
    data.value = r.data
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
    q: q.value.trim(),
    channel: channel.value,
    level: level.value,
    min_days: minDays.value !== 30 ? minDays.value : '',
    page: page.value > 1 ? page.value : ''
  })
}
function onFilter() { page.value = 1; syncQuery(); load() }
function onPage(p) { page.value = p; syncQuery(); load() }
function onPageSize(e) { pageSize.value = Number(e.target.value); page.value = 1; load() }
function goMerchantDetail(row) { navigateTo('detail', { merchant: row.name }) }

async function exportExcel() {
  try {
    await api.downloadExport('silent_merchants', 90)
  } catch (e) {
    error.value = e.message || '导出失败'
  }
}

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

onMounted(() => {
  const rq = routeQuery.value || {}
  if (rq.q) q.value = rq.q
  if (rq.channel && ['abc', 'llpay'].includes(rq.channel)) channel.value = rq.channel
  if (rq.level && ['warn', 'high', 'danger'].includes(rq.level)) level.value = rq.level
  const md = Number(rq.min_days)
  if ([30, 60, 90, 180].includes(md)) minDays.value = md
  const pg = Number(rq.page)
  if (Number.isFinite(pg) && pg >= 1) page.value = Math.floor(pg)
  load()
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <div class="card">
      <div class="card-title">
        <Icon name="alert" />沉默商户监控
        <button class="btn-outline export-btn" @click="exportExcel">导出 Excel</button>
      </div>
      <p class="desc">商户长期无订单可能被渠道暂停交易。按最后有订单日期分级：提醒 30-59 天、重点关注 60-89 天、高风险 ≥90 天。<br/>提示：杂志按学期征订，寒暑假及非征订季（1–2 月、7–8 月）订单自然回落，建议优先关注「高风险 ≥90 天」或「跨学期 ≥180 天」无订单商户。</p>
      <div class="filters">
        <input v-model="q" class="ipt" placeholder="搜索商户名称 / 商户号" @keyup.enter="onFilter" />
        <select v-model="channel" class="ipt" @change="onFilter">
          <option v-for="o in channelOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <select v-model="level" class="ipt" @change="onFilter">
          <option v-for="o in levelOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <select v-model.number="minDays" class="ipt" @change="onFilter">
          <option :value="30">≥30天无订单</option>
          <option :value="60">≥60天无订单</option>
          <option :value="90">≥90天无订单</option>
          <option :value="180">≥180天（跨学期）无订单</option>
        </select>
        <button class="btn-primary" @click="onFilter">筛选</button>
      </div>
    </div>

    <div v-if="!data && loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">沉默商户总数</div>
          <div class="kpi-value">{{ fmtNum(data.summary.total) }}</div>
          <div class="kpi-split">≥ {{ minDays }} 天无订单</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">提醒 30-59天</div>
          <div class="kpi-value">{{ fmtNum(data.summary.warn) }}</div>
          <div class="kpi-split">需关注</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">重点关注 60-89天</div>
          <div class="kpi-value">{{ fmtNum(data.summary.high) }}</div>
          <div class="kpi-split">建议跟进</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">高风险 ≥90天</div>
          <div class="kpi-value danger-text">{{ fmtNum(data.summary.danger) }}</div>
          <div class="kpi-split">最长 {{ data.summary.max_days }} 天</div>
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="users" />商户列表 <span class="meta">共 {{ data.total }} 家</span></div>
        <div v-if="!data.rows.length" class="chart-empty" style="height:120px">当前筛选条件下无沉默商户。</div>
        <div v-else class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr>
                <th>商户名称</th>
                <th>渠道</th>
                <th>最后下单</th>
                <th class="num">沉默天数</th>
                <th>风险等级</th>
                <th class="num">近90天订单</th>
                <th class="num">近90天GMV</th>
                <th class="num">累计GMV</th>
                <th v-if="canFollowup">跟进状态</th>
                <th v-if="canDetail">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in data.rows" :key="r.merchant_no">
                <td class="merchant-col" :title="`${r.name} (${r.merchant_no})`">
                  <b class="merchant-name">{{ r.name }}</b>
                  <span class="mono sub merchant-no">{{ r.merchant_no }}</span>
                </td>
                <td>{{ r.channel_label }}</td>
                <td class="mono">{{ fmtDate(r.last_order_date) }}</td>
                <td class="num mono">{{ r.silent_days }}</td>
                <td><span class="badge-level" :class="'lv-' + r.level">{{ r.level_label }}</span></td>
                <td class="num mono">{{ fmtNum(r.orders90) }}</td>
                <td class="num mono">¥{{ fmtMoney(r.gmv90) }}</td>
                <td class="num mono">¥{{ fmtMoney(r.gmv_all) }}</td>
                <td v-if="canFollowup" class="fu-cell">
                  <span class="fu-badge" :class="'fu-' + (followupMap[r.merchant_no]?.status || 'pending')">{{ FOLLOWUP_LABELS[followupMap[r.merchant_no]?.status || 'pending'] }}</span>
                  <button class="btn-mini" type="button" @click="openFollowup(r)">跟进</button>
                </td>
                <td v-if="canDetail"><button class="btn-mini" type="button" @click="goMerchantDetail(r)">对账</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="pager">
          <span>每页
            <select class="ipt-small" :value="pageSize" @change="onPageSize">
              <option :value="20">20</option><option :value="50">50</option><option :value="100">100</option>
            </select> 条
          </span>
          <div class="pager-btns">
            <button class="btn-mini" :disabled="page <= 1" @click="onPage(page - 1)">上一页</button>
            <template v-for="(p, idx) in pages" :key="typeof p === 'number' ? p : `dots-${idx}`">
              <span v-if="p === '…'" class="pager-dots">…</span>
              <button v-else class="btn-mini pager-num" :class="{ active: p === page }" @click="onPage(p)">{{ p }}</button>
            </template>
            <span class="pager-compact mono">{{ page }} / {{ totalPages }}</span>
            <button class="btn-mini" :disabled="page >= totalPages" @click="onPage(page + 1)">下一页</button>
          </div>
        </div>
      </div>
    </template>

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
.desc { font-size: 12px; color: var(--text-muted); margin: 8px 0 14px; line-height: 1.6; }
.filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.filters .ipt { min-width: 140px; }
.danger-text { color: var(--status-err); }
.badge-level { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; white-space: nowrap; }
.lv-warn { background: var(--status-warn-bg); color: var(--status-warn); }
.lv-high { background: #FEF3C7; color: #B45309; }
.lv-danger { background: var(--status-err-bg); color: var(--status-err); }
.fu-cell { display: table-cell; white-space: nowrap; }
.fu-cell .btn-mini { margin-left: 6px; }
.fu-badge { display: inline-block; padding: 2px 7px; border-radius: 10px; font-size: 11px; white-space: nowrap; }
.fu-pending { background: var(--border-subtle); color: var(--text-muted); }
.fu-following { background: var(--primary-soft); color: var(--primary); }
.fu-recovered { background: var(--status-ok-bg); color: var(--status-ok); }
.fu-churned { background: var(--status-err-bg); color: var(--status-err); }
.sub { font-size: 11px; color: var(--text-muted); }
.merchant-col { max-width: 220px; }
.merchant-name, .merchant-no { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pager { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 14px; font-size: 12px; color: var(--text-sub); }
.pager-btns { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.pager-dots { padding: 0 4px; color: var(--text-muted); }
.pager-compact { display: none; padding: 0 8px; font-size: 12px; color: var(--text-sub); }
.btn-mini.active { background: var(--primary); color: #fff; border-color: var(--primary); }
.export-btn { margin-left: auto; }
@media (max-width: 768px) {
  .merchant-col { max-width: 148px; }
  .export-btn { margin-left: 0; width: 100%; justify-content: center; }
  .filters .ipt { flex: 1 1 45%; min-width: 0; }
  .pager { justify-content: center; }
}
@media (max-width: 480px) {
  .pager-num, .pager-dots { display: none; }
  .pager-compact { display: inline-block; }
}
@media (max-width: 420px) {
  .filters input.ipt { flex: 1 1 100%; }
  .filters .btn-primary { width: 100%; justify-content: center; }
}
</style>
