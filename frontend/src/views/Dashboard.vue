<script setup>
import { ref, onMounted, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import { fmtNum, fmtMoney, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, SERIES_PALETTE,
  lineSeries, barSeries, donutOption, hbarRankOption
} from '../utils/chartTheme'
import { useStore, hasPage } from '../store'
import { useRouteState } from '../composables/useRouteState'

const { state } = useStore()
const { navigateTo } = useRouteState()
const canDetail = computed(() => hasPage('detail'))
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
const trendLoading = ref(false)
const trendError = ref('')
const statsError = ref('')
let trendReqSeq = 0
let statsReqSeq = 0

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
  merchantDrawer.value.q = ''
  merchantDrawer.value.channel = ''
  merchantDrawer.value.open = true
  merchantDrawer.value.page = 1
  loadMerchantDrawer()
}

async function loadStats() {
  const mySeq = ++statsReqSeq
  // 与 onTrendChange 共用趋势序号：较慢返回的 loadStats 不得覆盖新周期趋势
  const myTrendSeq = ++trendReqSeq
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
    if (mySeq !== statsReqSeq) return
    overview.value = ov.data
    if (myTrendSeq === trendReqSeq) trend.value = tr.data
    channels.value = ch.data
    topMerchants.value = tm.data
    hourly.value = hr.data
  } catch (e) {
    if (mySeq !== statsReqSeq) return
    statsError.value = '运营数据加载失败：' + (e.message || '未知错误')
  } finally {
    if (mySeq === statsReqSeq) loading.value = false
  }
}

async function onTrendChange() {
  const mySeq = ++trendReqSeq
  trendLoading.value = true
  trendError.value = ''
  try {
    const res = await api.getStatsTrend(trendDays.value, trendUnit.value)
    if (mySeq !== trendReqSeq) return
    trend.value = res.data
  } catch (e) {
    if (mySeq !== trendReqSeq) return
    trendError.value = '趋势数据刷新失败：' + (e.message || '未知错误')
  } finally {
    if (mySeq === trendReqSeq) trendLoading.value = false
  }
}

onMounted(() => {
  loadStats()
})

const gmvWan = computed(() => Number(((overview.value?.total?.gmv || 0) / 10000).toFixed(1)))

const trendOption = computed(() => ({
  tooltip: {
    trigger: 'axis',
    ...BASE_TOOLTIP,
    formatter: ps => {
      if (!ps || !ps.length) return ''
      const lines = [escapeHtml(ps[0].axisValue)]
      for (const p of ps) {
        const val = p.seriesName === 'GMV' ? '¥' + fmtMoney(p.value) : (p.seriesName === '下单用户' ? fmtNum(p.value) + ' 人' : fmtNum(p.value) + ' 笔')
        lines.push(`${p.marker}${escapeHtml(p.seriesName)}：${val}`)
      }
      return lines.join('<br/>')
    }
  },
  legend: { data: ['订单数', '下单用户', 'GMV'], top: 0, left: 0, right: 36, type: 'scroll', textStyle: { color: CHART_COLORS.slate, fontSize: 11 } },
  grid: { left: 8, right: 16, bottom: 8, top: 40, containLabel: true },
  xAxis: {
    type: 'category',
    data: trendUnit.value === 'month' ? trend.value.map(d => d.label) : formatTrendLabels(trend.value.map(d => d.label)),
    axisLine: { lineStyle: { color: CHART_COLORS.axisLine } },
    axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, hideOverlap: true }
  },
  yAxis: [
    { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
    { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { show: false } }
  ],
  series: [
    lineSeries('订单数', trend.value.map(d => d.orders), { area: true }),
    lineSeries('下单用户', trend.value.map(d => d.users), { color: CHART_COLORS.slateDark, dashed: true }),
    barSeries('GMV', trend.value.map(d => d.gmv), { color: CHART_COLORS.slateLight, yAxisIndex: 1, barMaxWidth: 12 })
  ]
}))

const channelOption = computed(() => donutOption(
  channels.value.map(c => ({ name: c.name, value: c.orders })),
  {
    tooltipFormatter: p => `${escapeHtml(p.name)}: ${fmtNum(p.value)} 笔 (${p.percent ?? 0}%)`,
    colors: [CHART_COLORS.primary, CHART_COLORS.secondary, CHART_COLORS.purple, ...SERIES_PALETTE.slice(2)],
    centerTitle: '总订单',
    centerValue: fmtNum((overview.value?.total?.orders || channels.value.reduce((s, c) => s + c.orders, 0)))
  }
))

const TOP3_COLORS = CHART_COLORS.merchantTopColors
const merchantOption = computed(() => {
  const rawList = topMerchants.value || []
  const ordered = [...rawList].reverse()
  const axisLabel = m => {
    const raw = m.name || ''
    return raw.length > 14 ? raw.slice(0, 14) + '…' : raw
  }
  return hbarRankOption(
    rawList.map((m, idx) => ({
      name: axisLabel(m),
      value: m.gmv,
      rank: idx + 1,
      raw: m
    })),
    {
      seriesName: 'GMV',
      valueFmt: v => fmtMoney(v),
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'shadow' },
        formatter: p => {
          if (!p || !p.length) return ''
          const item = ordered[p[0].dataIndex] || {}
          const ch = item.channel_label ? `（${escapeHtml(item.channel_label)}）` : ''
          return `${escapeHtml(item.name || p[0].name)}${ch}<br/>GMV: ¥${fmtMoney(p[0].value)}`
        },
        ...BASE_TOOLTIP
      },
      series: [{
        name: 'GMV', type: 'bar', barWidth: '54%',
        data: ordered.map((m, idx) => {
          const rank = ordered.length - idx
          return {
            value: m.gmv,
            itemStyle: {
              color: rank <= 3 ? TOP3_COLORS[rank - 1] : CHART_COLORS.primary,
              borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0]
            }
          }
        }),
        showBackground: true,
        backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
        label: { show: true, position: 'right', color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, formatter: p => '¥' + fmtMoney(p.value) }
      }]
    }
  )
})

const peakHour = computed(() => {
  if (!hourly.value.length) return null
  const best = hourly.value.reduce((b, h) => (h.orders > (b?.orders || -1) ? h : b), null)
  return best && best.orders > 0 ? best : null
})
const hourlyOption = computed(() => ({
  tooltip: {
    trigger: 'axis',
    ...BASE_TOOLTIP,
    formatter: ps => ps?.length ? `${escapeHtml(ps[0].axisValue)}<br/>订单：${fmtNum(ps[0].value)} 笔` : ''
  },
  grid: { left: 8, right: 8, bottom: 4, top: 16, containLabel: true },
  xAxis: { type: 'category', data: hourly.value.map(h => h.hour + '时'), axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, interval: 3, hideOverlap: true }, axisLine: { lineStyle: { color: CHART_COLORS.axisLine } } },
  yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
  series: [{
    type: 'bar', barMaxWidth: 16, animationDelay: idx => idx * 20,
    data: hourly.value.map(h => ({
      value: h.orders,
      itemStyle: {
        color: peakHour.value && h.hour === peakHour.value.hour ? CHART_COLORS.primary : CHART_COLORS.slateLight,
        borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0]
      }
    }))
  }]
}))
</script>

<template>
  <div class="analytics-page">
    <Transition name="slide-down">
      <div v-if="statsError" class="error-banner dash-error-banner" role="alert">
        <span>{{ statsError }}</span>
        <button class="btn-mini" type="button" @click="loadStats">重试</button>
      </div>
    </Transition>

    <div v-if="overview" class="dash-meta-line">
      <span class="live-dot"></span>
      <span>数据更新于</span>
      <span class="live-time">{{ overview.updated_at }}</span>
    </div>

    <Transition name="panel-reveal" mode="out-in">
      <SkeletonBlock v-if="loading && !overview" key="dash-kpi-skel" preset="kpi" :count="4" />
      <div v-else-if="overview" key="dash-kpi-body" class="kpi-grid">
      <KpiCard
        label="今日下单用户" icon="users" badge="今日" badge-tone="info"
        :value="overview.today?.active_users || 0" unit="人" :stagger-index="0"
        caption="今日去重下单用户"
      >
        <div class="kpi-split"><span>订单 {{ fmtNum(overview.today?.orders || 0) }}</span><span>GMV ¥{{ fmtMoney(overview.today?.gmv || 0) }}</span></div>
      </KpiCard>
      <KpiCard
        label="本月下单用户" icon="chart" badge="本月" badge-tone="info"
        :value="overview.month?.active_users || 0" unit="人" :stagger-index="1"
        caption="本月去重下单用户"
      >
        <div class="kpi-split"><span>订单 {{ fmtNum(overview.month?.orders || 0) }}</span><span>GMV ¥{{ fmtMoney(overview.month?.gmv || 0) }}</span></div>
      </KpiCard>
      <KpiCard
        label="累计订单" icon="receipt" badge="累计" badge-tone="neutral"
        :value="overview.total?.orders || 0" unit="笔" :stagger-index="2"
        :caption="`农行 ${fmtNum(overview.total?.merchants_abc || 0)} 家 · 连连 ${fmtNum(overview.total?.merchants_llpay || 0)} 家`"
      >
        <div class="kpi-split"><span>商户 {{ fmtNum(overview.total?.merchants || 0) }}</span><span>退款 {{ fmtNum(overview.refund?.orders || 0) }}</span></div>
      </KpiCard>
      <KpiCard
        label="累计 GMV" icon="wallet" badge="GMV" badge-tone="info"
        :value="gmvWan" prefix="¥" unit="万" :decimals="1" :stagger-index="3"
        caption="历史成功交易总额"
      >
        <div class="kpi-split"><span>用户 {{ fmtNum(overview.total?.users || 0) }}</span><span>退款 ¥{{ fmtMoney(overview.refund?.amount || 0) }}</span></div>
      </KpiCard>
    </div>
    </Transition>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="loading && !overview" key="dash-chart-skel" class="page-stack">
        <SkeletonBlock preset="charts8_4" height="300px" />
        <SkeletonBlock preset="charts2" height="320px" />
      </div>
      <div v-else key="dash-chart-body" class="page-stack">
      <Transition name="slide-down">
        <div v-if="trendError" class="error-banner dash-error-banner" role="alert">
          <span>{{ trendError }}</span>
          <button type="button" class="btn-mini" @click="loadTrend">重试</button>
        </div>
      </Transition>
      <div class="bento-grid">
        <div class="card chart-card span-8">
          <div class="chart-head">
            <div>
              <div class="card-title"><Icon name="chart" :size="16" />订单与 GMV 趋势</div>
              <div class="card-desc">按日展示成交订单数与 GMV 走势</div>
            </div>
            <div class="seg-track" role="group" aria-label="趋势周期">
              <button
                v-for="d in [7, 30, 90]" :key="d" type="button"
                class="seg-btn" :class="{ active: trendDays === d && trendUnit === 'day' }"
                @click="trendDays = d; trendUnit = 'day'; onTrendChange()"
              >{{ d }}天</button>
              <button type="button" class="seg-btn" :class="{ active: trendUnit === 'month' }"
                @click="trendUnit = 'month'; onTrendChange()">按月</button>
            </div>
          </div>
          <EChart :option="trendOption" :loading="trendLoading" :empty="!trend.length"
            empty-title="暂无趋势数据" height="300px" mobile-height="230px" name="概览-订单趋势" />
        </div>

        <div class="card chart-card span-4">
          <div class="chart-head"><div class="card-title"><Icon name="layers" :size="16" />渠道订单占比</div></div>
          <EChart v-if="channels.length" :option="channelOption" height="300px" mobile-height="220px" name="概览-渠道占比" />
          <EmptyState v-else compact title="暂无渠道数据" />
        </div>
      </div>

      <div class="bento-grid">
        <div class="card chart-card span-7">
          <div class="chart-head">
            <div class="card-title"><Icon name="wallet" :size="16" />商户交易排行 TOP 10<span class="meta">按 GMV 降序</span></div>
            <button class="btn-more" type="button" @click="openMerchantDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart v-if="topMerchants.length" :option="merchantOption" height="320px" mobile-height="280px" name="概览-商户排行" />
          <EmptyState v-else compact title="暂无商户数据" />
        </div>

        <div class="card chart-card span-5">
          <div class="chart-head">
            <div class="card-title"><Icon name="clock" :size="16" />今日 24 小时订单分布</div>
            <span v-if="peakHour" class="peak-badge">峰值 {{ String(peakHour.hour).padStart(2, '0') }}:00</span>
          </div>
          <EChart v-if="hourly.length" :option="hourlyOption" height="320px" mobile-height="230px" name="概览-时段分布" />
          <EmptyState v-else compact title="暂无小时数据" />
        </div>
      </div>
      </div>
    </Transition>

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
        <button class="btn-mini" type="button" @click.stop="goMerchantDetail(row)">去对账</button>
      </template>
    </DataDrawer>
  </div>
</template>

<style scoped>
.dash-error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.peak-badge {
  font-size: 11px;
  font-weight: 500;
  color: var(--primary);
  background: var(--primary-soft);
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
</style>
