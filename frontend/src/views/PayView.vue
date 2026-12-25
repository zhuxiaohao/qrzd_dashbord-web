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

async function loadUnpaidFollowups(rows) {
  if (!canFollowup.value || !rows || !rows.length) { followupMap.value = {}; return }
  const keys = rows.map(r => r.order_no).filter(Boolean).slice(0, 200)
  if (!keys.length) return
  try {
    const res = await api.getFollowups('unpaid_order', keys)
    followupMap.value = res.data || {}
  } catch (_) {}
}
function openUnpaidFollowup(r) {
  followupModal.value = {
    open: true,
    key: r.order_no,
    name: `${r.order_no} · ${r.school_name || ''}`,
    record: followupMap.value[r.order_no] || null
  }
}
function onFollowupSaved(rec) {
  followupMap.value = { ...followupMap.value, [rec.entity_key]: rec }
}
import { fmtNum, fmtMoney, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const unpaid = ref(null)

const drawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = [
  { key: 'created_at', label: '下单时间', mono: true },
  { key: 'order_no', label: '订单号', mono: true },
  { key: 'amount', label: '金额', align: 'right', mono: true, format: v => '¥' + v },
  { key: 'channel', label: '渠道' },
  { key: 'school_name', label: '学校' },
  { key: 'grade_name', label: '年级' },
  { key: 'pack_title', label: '套餐' },
  { key: 'mobile', label: '手机号（脱敏）', mono: true }
]
async function loadUnpaidDrawer() {
  const mySeq = ++drawerReqSeq
  drawer.value.loading = true
  drawer.value.error = ''
  try {
    const r = await api.getUnpaidOrdersPage(range.value.days, range.value.start, range.value.end, drawer.value.page, drawer.value.pageSize, drawer.value.q)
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
function openUnpaidDrawer() {
  drawer.value.open = true
  drawer.value.page = 1
  loadUnpaidDrawer()
}

const { range, data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics('pay',
  async (days, start, end) => {
    const [res, un] = await Promise.all([
      api.getPayAnalytics(days, start, end),
      api.getUnpaidOrders(days, start, end, 20)
    ])
    unpaid.value = un.data
    loadUnpaidFollowups(un.data?.rows || [])
    return res
  })

async function exportUnpaid() {
  try { await api.downloadExport('unpaid', range.value.days, range.value.start, range.value.end) }
  catch (e) { error.value = e.message || '导出失败' }
}

function fmtAvgPay(m) {
  if (m === null || m === undefined) return '—'
  const v = Number(m)
  if (v < 1) return Math.round(v * 60) + ' 秒'
  return v.toFixed(1) + ' 分钟'
}

const summary = computed(() => data.value?.summary || {})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '下单总数', value: fmtNum(s.orders_total), unit: '笔', sub: 'status=0 全部订单（含未支付）' },
    { label: '已支付', value: fmtNum(s.orders_paid), unit: '笔', sub: 'pay_status = 2' },
    { label: '未支付', value: fmtNum(s.orders_unpaid), unit: '笔', sub: 'pay_status = 1（可挽回）' },
    { label: '支付转化率', value: Number(s.conv_rate || 0).toFixed(2), unit: '%', sub: '已支付 / 下单总数' },
    { label: '已支付 GMV', value: '¥' + fmtMoney(s.gmv_paid), unit: '', sub: '按已支付订单统计' },
    { label: '平均支付耗时', value: fmtAvgPay(s.avg_pay_minutes), unit: '', sub: '下单 → 支付成功' }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const r = t[ps[0].dataIndex]
        if (!r) return ''
        return `${escapeHtml(r.date)}<br/>下单 ${fmtNum(r.orders_total)} 笔<br/>已支付 ${fmtNum(r.orders_paid)} 笔<br/>未支付 ${fmtNum(r.orders_unpaid)} 笔<br/>转化率 ${r.conv_rate}%`
      }
    },
    legend: topLegend(['未支付单量', '支付转化率']),
    grid: cartesianGrid(66, 24),
    xAxis: categoryAxis(t.map(x => x.date.slice(5))),
    yAxis: [
      valueAxis({ name: '笔', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 } }),
      valueAxis({ percent: true, splitLine: false, min: 80, max: 100, name: '转化率', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 } })
    ],
    series: [
      barSeries('未支付单量', t.map(x => x.orders_unpaid), { color: CHART_COLORS.dangerSoft, barMaxWidth: 12 }),
      lineSeries('支付转化率', t.map(x => x.conv_rate), { yAxisIndex: 1, connectNulls: true })
    ]
  }
})

const channelOption = computed(() => {
  const ch = [...(data.value?.channels || [])].reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      confine: true,
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const c = ch[ps[0].dataIndex]
        if (!c) return ''
        return `${escapeHtml(c.name)}<br/>下单 ${fmtNum(c.orders_total)} 笔<br/>已支付 ${fmtNum(c.orders_paid)} 笔<br/>未支付 ${fmtNum(c.orders_unpaid)} 笔<br/>转化率 ${c.conv_rate}%<br/>已支付GMV ¥${fmtMoney(c.gmv_paid)}`
      }
    },
    grid: { left: 8, right: 56, top: 24, bottom: 16, containLabel: true },
    xAxis: valueAxis({ percent: true, max: 100 }),
    yAxis: {
      type: 'category',
      data: ch.map(x => x.name),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 12 },
      axisLine: { lineStyle: { color: CHART_COLORS.axisLine } },
      axisTick: { show: false }
    },
    series: [{
      name: '支付转化率', type: 'bar', data: ch.map(x => x.conv_rate), barMaxWidth: 20,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, 3, 3, 0] },
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 3, 3, 0] },
      label: { show: true, position: 'right', color: CHART_COLORS.slateDark, fontSize: 11, fontFamily: MONO_FONT, formatter: '{c}%' }
    }]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出支付转化 Excel</button>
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
        <div class="card-title"><Icon name="chart" />支付转化趋势（未支付单量 / 转化率）</div>
        <div class="kpi-caption" style="margin-bottom:8px">
          口径：下单口径（status=0 全部订单）；已支付 = pay_status 2，未支付 = pay_status 1。当日数据每 30 分钟刷新。
        </div>
        <EChart :option="trendOption" height="300px" mobile-height="230px" name="支付转化-趋势" />
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="wallet" />分渠道支付转化率</div>
          <EChart
            v-if="(data.channels || []).length"
            :option="channelOption"
            :height="`${Math.max(180, (data.channels || []).length * 44 + 68)}px`"
            :mobile-height="`${Math.max(190, (data.channels || []).length * 40 + 68)}px`"
            name="支付转化-渠道对比"
          />
          <div v-else class="chart-empty">暂无数据</div>
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="receipt" />渠道明细</div>
          <div class="table-scroll table-sticky-first">
            <table class="data-table">
              <thead>
                <tr><th>渠道</th><th class="num">下单</th><th class="num">已支付</th><th class="num">未支付</th><th class="num">转化率</th><th class="num">已支付 GMV</th><th class="num">下单占比</th></tr>
              </thead>
              <tbody>
                <tr v-for="c in data.channels" :key="c.channel">
                  <td>{{ c.name }}</td>
                  <td class="num">{{ fmtNum(c.orders_total) }}</td>
                  <td class="num">{{ fmtNum(c.orders_paid) }}</td>
                  <td class="num">{{ fmtNum(c.orders_unpaid) }}</td>
                  <td class="num"><b>{{ c.conv_rate }}%</b></td>
                  <td class="num">¥{{ fmtMoney(c.gmv_paid) }}</td>
                  <td class="num">{{ c.share_orders }}%</td>
                </tr>
                <tr v-if="!data.channels || !data.channels.length"><td colspan="7" style="color:var(--text-muted)">暂无数据</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-title" style="flex-wrap:wrap">
          <Icon name="receipt" />未支付订单名单
          <div class="pay-head-actions">
            <button class="btn-more" @click="openUnpaidDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
            <button class="btn-outline" @click="exportUnpaid">导出名单 Excel</button>
          </div>
        </div>
        <div class="kpi-caption" style="margin-bottom:10px">
          按时间倒序展示最近 20 条（导出前 2000 条），手机号已脱敏。
        </div>
        <div v-if="unpaid && unpaid.rows && unpaid.rows.length" class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr><th>下单时间</th><th>订单号</th><th class="num num-pad">金额</th><th>渠道</th><th>学校</th><th>年级</th><th>套餐</th><th>手机号（脱敏）</th><th v-if="canFollowup">跟进状态</th></tr>
            </thead>
            <tbody>
              <tr v-for="r in unpaid.rows" :key="r.order_no">
                <td class="mono">{{ r.created_at }}</td>
                <td class="mono col-ellipsis" :title="r.order_no">{{ r.order_no }}</td>
                <td class="num num-pad">¥{{ r.amount }}</td>
                <td>{{ r.channel }}</td>
                <td class="col-ellipsis" :title="r.school_name">{{ r.school_name }}</td>
                <td>{{ r.grade_name }}</td>
                <td class="col-ellipsis" :title="r.pack_title">{{ r.pack_title }}</td>
                <td class="mono">{{ r.mobile }}</td>
                <td v-if="canFollowup" class="fu-cell">
                  <span class="fu-badge" :class="'fu-' + (followupMap[r.order_no]?.status || 'pending')">{{ FOLLOWUP_LABELS[followupMap[r.order_no]?.status || 'pending'] }}</span>
                  <button class="btn-mini" type="button" @click="openUnpaidFollowup(r)">跟进</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="chart-empty" style="height:120px">当前区间暂无未支付订单</div>
      </div>
    </template>

    <DataDrawer
      :open="drawer.open"
      title="未支付订单名单（全量）"
      subtitle="按时间倒序排列，手机号已脱敏"
      width="960px"
      :columns="drawerCols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      :error="drawer.error"
      search-placeholder="搜索订单号、学校或套餐"
      @close="drawer.open = false"
      @update:page="p => { drawer.page = p; loadUnpaidDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; loadUnpaidDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; loadUnpaidDrawer() }"
    >
      <template #tools>
        <button class="btn-mini" @click="exportUnpaid">导出 Excel</button>
      </template>
    </DataDrawer>

    <FollowupModal
      :open="followupModal.open"
      entity-type="unpaid_order"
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
.col-ellipsis { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pay-head-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }
@media (max-width: 768px) {
  .col-ellipsis { max-width: 140px; }
  .pay-head-actions { margin-left: 0; width: 100%; }
  .pay-head-actions .btn-more { margin-left: 0; }
  .pay-head-actions .btn-outline { flex: 1 1 auto; justify-content: center; }
}
</style>
