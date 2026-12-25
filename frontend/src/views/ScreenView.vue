<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import EChart from '../components/EChart.vue'
import { fmtNum, fmtMoney, escapeHtml } from '../utils/format'
import { CHART_COLORS, MONO_FONT } from '../utils/chartTheme'

const emit = defineEmits(['exit'])
const data = ref(null)
const error = ref('')
const now = ref(new Date())
let dataTimer = null
let clockTimer = null

function pad(n) { return String(n).padStart(2, '0') }
const clockText = computed(() => {
  const d = now.value
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
})

let loadInFlight = false
async function load() {
  if (loadInFlight) return
  loadInFlight = true
  try {
    const res = await api.getScreenData()
    data.value = res.data
    error.value = ''
  } catch (e) {
    if (!data.value) error.value = e.message || '大屏数据加载失败'
  } finally {
    loadInFlight = false
  }
}

const darkText = CHART_COLORS.darkText
const darkLine = CHART_COLORS.darkLine
const DARK_TOOLTIP = {
  confine: true,
  backgroundColor: '#0F172A',
  borderColor: '#334155',
  borderWidth: 1,
  textStyle: { color: '#F8FAFC', fontSize: 12 }
}

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: { trigger: 'axis', ...DARK_TOOLTIP },
    legend: { data: ['订单量', 'GMV'], top: 0, right: 20, textStyle: { color: darkText, fontSize: 12 } },
    grid: { left: 10, right: 10, bottom: 6, top: 34, containLabel: true },
    xAxis: {
      type: 'category', data: t.map(x => x.label.slice(5)),
      axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, hideOverlap: true }, axisLine: { lineStyle: { color: darkLine } }
    },
    yAxis: [
      { type: 'value', axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT }, splitLine: { lineStyle: { color: darkLine } } },
      { type: 'value', axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { show: false } }
    ],
    series: [
      {
        name: '订单量', type: 'line', smooth: false, showSymbol: false, data: t.map(x => x.orders),
        lineStyle: { width: 2, color: CHART_COLORS.darkPrimary }, itemStyle: { color: CHART_COLORS.darkPrimary },
        areaStyle: { color: CHART_COLORS.darkPrimarySoft }
      },
      {
        name: 'GMV', type: 'bar', yAxisIndex: 1, data: t.map(x => x.gmv), barMaxWidth: 12,
        itemStyle: { color: CHART_COLORS.darkNeutral, borderRadius: [2, 2, 0, 0] }
      }
    ]
  }
})

const channelOption = computed(() => {
  const ch = data.value?.channels || []
  return {
    tooltip: { trigger: 'item', ...DARK_TOOLTIP, formatter: '{b}: {c} 单 ({d}%)' },
    legend: { bottom: 0, textStyle: { color: darkText, fontSize: 12 } },
    color: [CHART_COLORS.darkPrimary, CHART_COLORS.darkNeutral],
    series: [{
      type: 'pie', radius: ['52%', '72%'], center: ['50%', '44%'],
      label: { show: false },
      itemStyle: { borderColor: '#111A2E', borderWidth: 2 },
      data: ch.map(x => ({ name: x.name, value: x.orders }))
    }]
  }
})

const hourlyOption = computed(() => {
  const h = data.value?.hourly || []
  return {
    tooltip: { trigger: 'axis', ...DARK_TOOLTIP },
    grid: { left: 10, right: 10, bottom: 6, top: 20, containLabel: true },
    xAxis: {
      type: 'category', data: h.map(x => x.hour + '时'),
      axisLabel: { color: darkText, fontSize: 10, fontFamily: MONO_FONT, interval: 2, hideOverlap: true }, axisLine: { lineStyle: { color: darkLine } }
    },
    yAxis: { type: 'value', axisLabel: { color: darkText, fontSize: 10, fontFamily: MONO_FONT }, splitLine: { lineStyle: { color: darkLine } } },
    series: [{
      type: 'bar', data: h.map(x => x.orders), barMaxWidth: 12,
      itemStyle: { color: CHART_COLORS.darkPrimary, borderRadius: [2, 2, 0, 0] }
    }]
  }
})

function miniBarOption(list, nameKey, valueKey, color, fmt) {
  const arr = [...list].reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...DARK_TOOLTIP,
      formatter: ps => {
        if (!ps || !ps.length) return ''
        const item = arr[ps[0].dataIndex] || {}
        const ch = item.channel_label ? `（${escapeHtml(item.channel_label)}）` : ''
        return `${escapeHtml(String(item[nameKey] || ''))}${ch}<br/>${fmt(item[valueKey])}`
      }
    },
    grid: { left: 10, right: 68, bottom: 6, top: 8, containLabel: true },
    xAxis: { type: 'value', axisLabel: { color: darkText, fontSize: 10, fontFamily: MONO_FONT, formatter: v => fmt(v) }, splitLine: { lineStyle: { color: darkLine } } },
    yAxis: {
      type: 'category',
      data: arr.map(x => {
        const n = String(x[nameKey] || '')
        return n.length > 12 ? n.slice(0, 12) + '…' : n
      }),
      axisLabel: { color: darkText, fontSize: 10 },
      axisLine: { show: false }, axisTick: { show: false }
    },
    series: [{
      name: '数值', type: 'bar', data: arr.map(x => x[valueKey]), barWidth: '54%',
      itemStyle: { color, borderRadius: [0, 3, 3, 0] },
      label: { show: true, position: 'right', color: darkText, fontSize: 10, fontFamily: MONO_FONT, formatter: p => fmt(p.value) }
    }]
  }
}

const merchantsOption = computed(() => {
  const list = (data.value?.top_merchants || []).map(x => ({
    name: x.name,
    channel_label: x.channel_label,
    value: x.gmv
  }))
  return miniBarOption(list, 'name', 'value', CHART_COLORS.darkPrimary, v => fmtMoney(v))
})

const packsOption = computed(() => {
  const list = (data.value?.top_packs || []).map(x => ({ name: x.title, value: x.orders }))
  return miniBarOption(list, 'name', 'value', '#64748B', v => fmtNum(v))
})

onMounted(() => {
  load()
  dataTimer = setInterval(() => { if (!document.hidden) load() }, 60000)
  clockTimer = setInterval(() => { if (!document.hidden) now.value = new Date() }, 1000)
})

onUnmounted(() => {
  if (dataTimer) clearInterval(dataTimer)
  if (clockTimer) clearInterval(clockTimer)
})

const kpis = computed(() => {
  const ov = data.value?.overview
  if (!ov) return []
  return [
    { label: '今日日活', value: fmtNum(ov.today.active_users), unit: '人' },
    { label: '今日订单', value: fmtNum(ov.today.orders), unit: '单' },
    { label: '今日 GMV', value: '¥' + fmtMoney(ov.today.gmv), unit: '' },
    { label: '本月 GMV', value: '¥' + fmtMoney(ov.month.gmv), unit: '' },
    { label: '累计 GMV', value: '¥' + fmtMoney(ov.total.gmv), unit: '' }
  ]
})
</script>

<template>
  <div class="screen-root">
    <div class="screen-stage">
      <div class="screen-header">
        <div class="screen-title">
          <span class="screen-title-dot"></span>
          征订运营数据中心-数据看板 · 监控大屏
        </div>
        <div class="screen-right">
          <span class="screen-clock">{{ clockText }}</span>
          <button class="screen-exit" type="button" @click="emit('exit')">退出大屏</button>
        </div>
      </div>

      <template v-if="data">
        <div class="screen-kpi-row">
          <div class="screen-kpi" v-for="k in kpis" :key="k.label">
            <div class="s-k-label">{{ k.label }}</div>
            <div class="s-k-value" :title="k.value + k.unit">
              {{ k.value }}<span class="s-k-unit">{{ k.unit }}</span>
            </div>
          </div>
        </div>

        <div class="screen-grid">
          <div class="screen-card s-span4">
            <div class="s-card-title">近 30 天订单与 GMV 趋势</div>
            <div class="screen-card-chart">
              <EChart :option="trendOption" height="100%" name="大屏-趋势" :exportable="false" />
            </div>
          </div>
          <div class="screen-card s-span2">
            <div class="s-card-title">渠道订单占比</div>
            <div class="screen-card-chart">
              <EChart :option="channelOption" height="100%" name="大屏-渠道" :exportable="false" />
            </div>
          </div>
          <div class="screen-card s-span2">
            <div class="s-card-title">今日 24 小时订单分布</div>
            <div class="screen-card-chart">
              <EChart :option="hourlyOption" height="100%" name="大屏-时段" :exportable="false" />
            </div>
          </div>
          <div class="screen-card s-span2">
            <div class="s-card-title">商户交易 TOP 6（GMV）</div>
            <div class="screen-card-chart">
              <EChart :option="merchantsOption" height="100%" name="大屏-商户" :exportable="false" />
            </div>
          </div>
          <div class="screen-card s-span2">
            <div class="s-card-title">套餐销量 TOP 6（订单数）</div>
            <div class="screen-card-chart">
              <EChart :option="packsOption" height="100%" name="大屏-套餐" :exportable="false" />
            </div>
          </div>
        </div>
      </template>

      <div v-else class="screen-empty">{{ error || '数据加载中...' }}</div>
    </div>
  </div>
</template>
