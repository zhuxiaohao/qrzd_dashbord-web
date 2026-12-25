<script setup>
import { ref, onMounted, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import { escapeHtml } from '../utils/format'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import { CHART_COLORS, MONO_FONT, BASE_TOOLTIP } from '../utils/chartTheme'
import { useStore } from '../store'
import { useRouteState } from '../composables/useRouteState'

const { state } = useStore()
const { navigateTo } = useRouteState()
const canDetail = computed(() => state.user?.role === 'admin')
function goMerchantDetail(row) {
  navigateTo('detail', { merchant: row.name })
}

const overview = ref(null)
const trend = ref([])
const channels = ref([])
const topMerchants = ref([])
const hourly = ref([])
const trendUnit = ref('day')
const trendDays = ref(30)
const loading = ref(true)
const statsError = ref('')

// 「查看更多」商户全量排行抽屉
const merchantDrawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '', channel: '' })
let merchantDrawerReqSeq = 0
const merchantCols = [
  { key: 'rank', label: '#', align: 'right', mono: true },
  { key: 'name', label: '商户名称' },
  { key: 'channel_label', label: '渠道' },
  { key: 'merchant_no', label: '商户号', mono: true },
  { key: 'orders', label: '订单数', align: 'right', mono: true, format: v => fmtNum(v) },
  { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }
]
async function loadMerchantDrawer() {
  const mySeq = ++merchantDrawerReqSeq
  merchantDrawer.value.loading = true
  merchantDrawer.value.error = ''
  try {
    const r = await api.getMerchantsPage(merchantDrawer.value.page, merchantDrawer.value.pageSize, merchantDrawer.value.q, merchantDrawer.value.channel)
    if (mySeq !== merchantDrawerReqSeq) return
    merchantDrawer.value.rows = r.data.rows || []
    merchantDrawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== merchantDrawerReqSeq) return
    merchantDrawer.value.rows = []
    merchantDrawer.value.total = 0
    merchantDrawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === merchantDrawerReqSeq) merchantDrawer.value.loading = false
  }
}
function openMerchantDrawer() {
  merchantDrawer.value.open = true
  merchantDrawer.value.page = 1
  loadMerchantDrawer()
}

async function loadStats() {
  loading.value = true
  statsError.value = ''
  try {
    const [ov, tr, ch, tm, hr] = await Promise.all([
      api.getStatsOverview(),
      api.getStatsTrend(trendDays.value, trendUnit.value),
      api.getStatsChannels(),
      api.getStatsTopMerchants(10),
      api.getStatsHourly()
    ])
    overview.value = ov.data
    trend.value = tr.data
    channels.value = ch.data
    topMerchants.value = tm.data
    hourly.value = hr.data
  } catch (e) {
    statsError.value = '运营数据加载失败：' + (e.message || '未知错误')
  } finally {
    loading.value = false
  }
}

async function onTrendChange() {
  try {
    const res = await api.getStatsTrend(trendDays.value, trendUnit.value)
    trend.value = res.data
  } catch (e) {}
}

onMounted(() => {
  loadStats()
})

function fmtNum(n) {
  if (n === null || n === undefined) return '0'
  return Number(n).toLocaleString('zh-CN')
}
function fmtMoney(n) {
  const v = Number(n || 0)
  if (v >= 100000000) return (v / 100000000).toFixed(2) + '亿'
  if (v >= 10000) return (v / 10000).toFixed(1) + '万'
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

// 统一克制色板：主色 #2563EB + 中性灰阶
const trendOption = computed(() => ({
  tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
  legend: { data: ['订单量', '下单用户', 'GMV'], top: 0, left: 0, right: 36, type: 'scroll', textStyle: { color: CHART_COLORS.slate, fontSize: 11 } },
  grid: { left: 8, right: 16, bottom: 8, top: 40, containLabel: true },
  xAxis: {
    type: 'category',
    data: trend.value.map(d => d.label.slice(5)),
    axisLine: { lineStyle: { color: CHART_COLORS.axisLine } },
    axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, hideOverlap: true }
  },
  yAxis: [
    { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
    { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { show: false } }
  ],
  series: [
    {
      name: '订单量', type: 'line', smooth: false, showSymbol: false, data: trend.value.map(d => d.orders),
      lineStyle: { width: 2, color: CHART_COLORS.primary }, itemStyle: { color: CHART_COLORS.primary },
      areaStyle: { color: CHART_COLORS.primarySoft }
    },
    {
      name: '下单用户', type: 'line', smooth: false, showSymbol: false, data: trend.value.map(d => d.users),
      lineStyle: { width: 1.5, type: 'dashed', color: CHART_COLORS.slateDark }, itemStyle: { color: CHART_COLORS.slateDark }
    },
    {
      name: 'GMV', type: 'bar', yAxisIndex: 1, data: trend.value.map(d => d.gmv), barMaxWidth: 12,
      itemStyle: { color: CHART_COLORS.slateLight, borderRadius: [2, 2, 0, 0] }
    }
  ]
}))

const channelOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 单 ({d}%)', ...BASE_TOOLTIP },
  legend: { bottom: 0, type: 'scroll', textStyle: { color: CHART_COLORS.slate, fontSize: 11 } },
  color: [CHART_COLORS.primary, CHART_COLORS.slateMid, CHART_COLORS.slateLight],
  series: [{
    type: 'pie', radius: ['44%', '62%'], center: ['50%', '44%'],
    avoidLabelOverlap: true,
    itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
    label: { show: false },
    data: channels.value.map(c => ({ name: c.name, value: c.orders }))
  }]
}))

const merchantOption = computed(() => {
  const data = [...topMerchants.value].reverse()
  const axisLabel = m => {
    const raw = m.name || ''
    return raw.length > 14 ? raw.slice(0, 14) + '…' : raw
  }
  return {
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: p => {
        if (!p || !p.length) return ''
        const item = data[p[0].dataIndex] || {}
        const ch = item.channel_label ? `（${escapeHtml(item.channel_label)}）` : ''
        return `${escapeHtml(item.name || p[0].name)}${ch}<br/>GMV: ¥${fmtMoney(p[0].value)}`
      },
      ...BASE_TOOLTIP
    },
    grid: { left: 8, right: 72, bottom: 8, top: 24, containLabel: true },
    xAxis: { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, formatter: v => fmtMoney(v) }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
    yAxis: { type: 'category', data: data.map(axisLabel), axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, overflow: 'truncate', width: 120 }, axisLine: { show: false }, axisTick: { show: false } },
    series: [{
      type: 'bar', data: data.map(m => m.gmv), barWidth: '54%',
      itemStyle: { color: CHART_COLORS.primary, borderRadius: [0, 3, 3, 0] },
      label: { show: true, position: 'right', color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, formatter: p => fmtMoney(p.value) }
    }]
  }
})

const hourlyOption = computed(() => ({
  tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
  grid: { left: 8, right: 8, bottom: 4, top: 16, containLabel: true },
  xAxis: { type: 'category', data: hourly.value.map(h => h.hour + '时'), axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, interval: 3, hideOverlap: true }, axisLine: { lineStyle: { color: CHART_COLORS.axisLine } } },
  yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
  series: [{
    type: 'bar', data: hourly.value.map(h => h.orders), barMaxWidth: 16,
    itemStyle: { color: CHART_COLORS.primary, borderRadius: [2, 2, 0, 0] }
  }]
}))
</script>

<template>
  <div class="page-stack">
    <div v-if="statsError" class="error-banner">{{ statsError }}</div>

    <div v-if="overview" class="dash-meta-line">
      <span class="live-dot"></span>
      <span>数据更新于</span>
      <span class="live-time">{{ overview.updated_at }}</span>
    </div>

    <div v-if="overview" class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-top">
          <div class="kpi-label-wrap"><Icon name="users" :size="15" /><span class="kpi-label">今日日活</span></div>
          <span class="kpi-tag">DAU</span>
        </div>
        <div class="kpi-value">{{ fmtNum(overview.today.active_users) }}<span class="kpi-unit">人</span></div>
        <div class="kpi-caption">今日去重下单用户</div>
        <div class="kpi-split"><span>订单 {{ fmtNum(overview.today.orders) }}</span><span>GMV ¥{{ fmtMoney(overview.today.gmv) }}</span></div>
      </div>

      <div class="kpi-card">
        <div class="kpi-top">
          <div class="kpi-label-wrap"><Icon name="chart" :size="15" /><span class="kpi-label">本月月活</span></div>
          <span class="kpi-tag">MAU</span>
        </div>
        <div class="kpi-value">{{ fmtNum(overview.month.active_users) }}<span class="kpi-unit">人</span></div>
        <div class="kpi-caption">本月去重下单用户</div>
        <div class="kpi-split"><span>订单 {{ fmtNum(overview.month.orders) }}</span><span>GMV ¥{{ fmtMoney(overview.month.gmv) }}</span></div>
      </div>

      <div class="kpi-card">
        <div class="kpi-top">
          <div class="kpi-label-wrap"><Icon name="receipt" :size="15" /><span class="kpi-label">累计订单</span></div>
          <span class="kpi-tag">ALL</span>
        </div>
        <div class="kpi-value">{{ fmtNum(overview.total.orders) }}<span class="kpi-unit">笔</span></div>
        <div class="kpi-caption kpi-caption-ellipsis" :title="`农行 ${fmtNum(overview.total.merchants_abc)} 家 · 连连 ${fmtNum(overview.total.merchants_llpay)} 家`">农行 {{ fmtNum(overview.total.merchants_abc) }} 家 · 连连 {{ fmtNum(overview.total.merchants_llpay) }} 家</div>
        <div class="kpi-split"><span>商户 {{ fmtNum(overview.total.merchants) }}</span><span>退款 {{ fmtNum(overview.refund.orders) }}</span></div>
      </div>

      <div class="kpi-card">
        <div class="kpi-top">
          <div class="kpi-label-wrap"><Icon name="wallet" :size="15" /><span class="kpi-label">累计 GMV</span></div>
          <span class="kpi-tag">GMV</span>
        </div>
        <div class="kpi-value">¥{{ fmtMoney(overview.total.gmv) }}</div>
        <div class="kpi-caption">历史成功交易总额</div>
        <div class="kpi-split"><span>用户 {{ fmtNum(overview.total.users) }}</span><span>退款 ¥{{ fmtMoney(overview.refund.amount) }}</span></div>
      </div>
    </div>
    <div v-else-if="loading" class="kpi-grid">
      <div v-for="i in 4" :key="i" class="kpi-card kpi-skeleton"></div>
    </div>

    <div class="chart-grid">
      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="chart" :size="16" />订单与 GMV 趋势</div>
          <div class="chart-controls">
            <button
              v-for="d in [7, 30, 90]" :key="d"
              class="chip" :class="{ active: trendDays === d && trendUnit === 'day' }"
              @click="trendDays = d; trendUnit = 'day'; onTrendChange()"
            >{{ d }}天</button>
            <button class="chip" :class="{ active: trendUnit === 'month' }" @click="trendUnit = 'month'; onTrendChange()">按月</button>
          </div>
        </div>
        <EChart v-if="trend.length" :option="trendOption" height="300px" mobile-height="230px" name="概览-订单趋势" />
        <div v-else class="chart-empty">暂无趋势数据</div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="layers" :size="16" />渠道订单占比</div>
        <EChart v-if="channels.length" :option="channelOption" height="300px" mobile-height="220px" name="概览-渠道占比" />
        <div v-else class="chart-empty">暂无渠道数据</div>
      </div>
    </div>

    <div class="chart-grid">
      <div class="card chart-card">
        <div class="card-title">
          <Icon name="wallet" :size="16" />商户交易排行 TOP 10<span class="meta">按 GMV 降序</span>
          <button class="btn-more" @click="openMerchantDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
        </div>
        <EChart v-if="topMerchants.length" :option="merchantOption" height="320px" mobile-height="280px" name="概览-商户排行" />
        <div v-else class="chart-empty">暂无商户数据</div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="clock" :size="16" />今日 24 小时订单分布</div>
        <EChart v-if="hourly.length" :option="hourlyOption" height="320px" mobile-height="230px" name="概览-时段分布" />
        <div v-else class="chart-empty">暂无小时数据</div>
      </div>
    </div>

    <DataDrawer
      :open="merchantDrawer.open"
      title="商户交易排行（全量）"
      subtitle="按历史累计 GMV 降序，支持名称/商户号搜索与渠道筛选"
      :columns="merchantCols"
      :rows="merchantDrawer.rows"
      :total="merchantDrawer.total"
      :page="merchantDrawer.page"
      :page-size="merchantDrawer.pageSize"
      :loading="merchantDrawer.loading"
      :error="merchantDrawer.error"
      search-placeholder="搜索商户名或商户号"
      @close="merchantDrawer.open = false"
      @update:page="p => { merchantDrawer.page = p; loadMerchantDrawer() }"
      @update:page-size="s => { merchantDrawer.pageSize = s; merchantDrawer.page = 1; loadMerchantDrawer() }"
      @search="kw => { merchantDrawer.q = kw; merchantDrawer.page = 1; loadMerchantDrawer() }"
    >
      <template #tools>
        <select class="btn-mini" v-model="merchantDrawer.channel" @change="merchantDrawer.page = 1; loadMerchantDrawer()">
          <option value="">全部渠道</option>
          <option value="abc">农行</option>
          <option value="llpay">连连</option>
        </select>
      </template>
      <template v-if="canDetail" #row-action="{ row }">
        <button class="btn-mini" type="button" @click.stop="goMerchantDetail(row)">对账</button>
      </template>
    </DataDrawer>
  </div>
</template>

<style scoped>
.kpi-caption-ellipsis {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
