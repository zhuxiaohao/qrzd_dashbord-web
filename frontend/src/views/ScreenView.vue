<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import { fmtNum, fmtMoney, escapeHtml, formatTrendLabels } from '../utils/format'
import { CHART_COLORS, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, verticalGradient } from '../utils/chartTheme'
import { useCountUp } from '../composables/useCountUp'
import { registerEscHandler } from '../composables/useScrollLock'

const emit = defineEmits(['exit'])
const data = ref(null)
const error = ref('')
const syncWarning = ref('')
const now = ref(new Date())
const isFullscreen = ref(false)
const countdown = ref(60)
const countdownRatio = ref(1)
const countdownResetting = ref(false)
let dataTimer = null
let clockTimer = null
let tickTimer = null
let resetRaf = 0

const REFRESH_MS = 60000
let lastRefreshAt = Date.now()

function pad(n) { return String(n).padStart(2, '0') }
const clockText = computed(() => {
  const d = now.value
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
})
const countdownScale = computed(() => `scaleX(${Math.max(0, Math.min(1, countdownRatio.value)).toFixed(4)})`)

const loadInFlight = ref(false)
let unmounted = false
async function load(manual = false) {
  if (loadInFlight.value) return
  loadInFlight.value = true
  if (manual) syncWarning.value = ''
  try {
    const res = await api.getScreenData()
    if (unmounted) return
    data.value = res.data
    error.value = ''
    syncWarning.value = ''
    lastRefreshAt = Date.now()
    countdown.value = 60
    countdownResetting.value = true
    countdownRatio.value = 1
    if (resetRaf) cancelAnimationFrame(resetRaf)
    resetRaf = requestAnimationFrame(() => {
      resetRaf = 0
      if (!unmounted) countdownResetting.value = false
    })
  } catch (e) {
    if (unmounted) return
    if (!data.value) {
      error.value = e.message || '大屏数据加载失败'
    } else {
      syncWarning.value = '数据同步延迟：' + (e.message || '轮询失败，保留上次数据')
    }
  } finally {
    if (!unmounted) loadInFlight.value = false
  }
}

const CYAN = CHART_COLORS.cyan
const INDIGO = CHART_COLORS.indigo
const darkText = CHART_COLORS.darkText
const darkLine = CHART_COLORS.darkLine
const DARK_TOOLTIP = {
  ...BASE_TOOLTIP,
  backgroundColor: CHART_COLORS.darkTooltipBg,
  borderColor: CHART_COLORS.darkTooltipBorder,
  borderWidth: 1,
  textStyle: { color: CHART_COLORS.tooltipText, fontSize: 12 }
}

const trendOption = computed(() => {
  const t = data.value?.trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...DARK_TOOLTIP,
      formatter: ps => {
        if (!ps || !ps.length) return ''
        const lines = [escapeHtml(ps[0].axisValue)]
        for (const p of ps) {
          const val = p.seriesName === 'GMV' ? '¥' + fmtMoney(p.value) : fmtNum(p.value) + ' 笔'
          lines.push(`${p.marker}${escapeHtml(p.seriesName)}：${val}`)
        }
        return lines.join('<br/>')
      }
    },
    legend: { data: ['订单数', 'GMV'], top: 0, right: 20, textStyle: { color: darkText, fontSize: 12 } },
    grid: { left: 10, right: 10, bottom: 6, top: 34, containLabel: true },
    xAxis: {
      type: 'category', data: formatTrendLabels(t.map(x => x.label)),
      axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, hideOverlap: true }, axisLine: { lineStyle: { color: darkLine } }
    },
    yAxis: [
      {
        type: 'value',
        axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT },
        splitLine: { lineStyle: { color: darkLine, type: 'dashed' } }
      },
      {
        type: 'value',
        axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '订单数', type: 'line', smooth: 0.32, showSymbol: false, data: t.map(x => x.orders),
        lineStyle: { width: 2.4, color: CYAN, shadowColor: CHART_COLORS.cyanGlow, shadowBlur: 10 },
        itemStyle: { color: CYAN },
        areaStyle: { color: verticalGradient(CHART_COLORS.cyanAreaTop, CHART_COLORS.cyanAreaBot) }
      },
      {
        name: 'GMV', type: 'bar', yAxisIndex: 1, data: t.map(x => x.gmv), barMaxWidth: 12,
        itemStyle: { color: verticalGradient(CHART_COLORS.indigoTop, CHART_COLORS.indigoBot), borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      }
    ]
  }
})

const channelOption = computed(() => {
  const ch = data.value?.channels || []
  const total = ch.reduce((a, b) => a + (b.orders || 0), 0)
  const valStr = fmtNum(total)
  const valFontSize = valStr.length >= 9 ? 16 : (valStr.length >= 7 ? 18 : 20)
  return {
    tooltip: { trigger: 'item', ...DARK_TOOLTIP, formatter: p => `${escapeHtml(p.name)}: ${fmtNum(p.value)} 笔 (${p.percent ?? 0}%)` },
    legend: { bottom: 0, textStyle: { color: darkText, fontSize: 12 } },
    color: [CYAN, INDIGO],
    title: {
      text: `{val|${valStr}}\n{lbl|渠道总订单}`,
      left: 'center',
      top: '44%',
      padding: 0,
      textVerticalAlign: 'middle',
      textStyle: {
        rich: {
          val: { color: CHART_COLORS.tooltipText, fontSize: valFontSize, fontWeight: 600, fontFamily: MONO_FONT, lineHeight: valFontSize + 6, align: 'center' },
          lbl: { color: darkText, fontSize: 11, lineHeight: 16, align: 'center' }
        }
      }
    },
    series: [{
      type: 'pie', radius: ['52%', '72%'], center: ['50%', '44%'],
      padAngle: 2,
      label: { show: false },
      itemStyle: { borderColor: CHART_COLORS.darkBg, borderWidth: 2, borderRadius: 6 },
      emphasis: { scale: true, scaleSize: 5 },
      data: ch.map(x => ({ name: x.name, value: x.orders }))
    }]
  }
})

const hourlyOption = computed(() => {
  const h = data.value?.hourly || []
  const max = Math.max(0, ...h.map(x => x.orders || 0))
  return {
    tooltip: {
      trigger: 'axis',
      ...DARK_TOOLTIP,
      formatter: ps => ps?.length ? `${escapeHtml(ps[0].axisValue)}<br/>订单：${fmtNum(ps[0].value)} 笔` : ''
    },
    grid: { left: 10, right: 10, bottom: 6, top: 20, containLabel: true },
    xAxis: {
      type: 'category', data: h.map(x => x.hour + '时'),
      axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, interval: 2, hideOverlap: true }, axisLine: { lineStyle: { color: darkLine } }
    },
    yAxis: { type: 'value', axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT }, splitLine: { lineStyle: { color: darkLine, type: 'dashed' } } },
    series: [{
      type: 'bar', data: h.map(x => ({
        value: x.orders,
        itemStyle: {
          color: max && x.orders === max ? CYAN : verticalGradient(CHART_COLORS.indigoMidTop, CHART_COLORS.indigoMidBot),
          borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0],
          shadowColor: max && x.orders === max ? CHART_COLORS.cyanGlow : 'transparent',
          shadowBlur: max && x.orders === max ? 10 : 0
        }
      })), barMaxWidth: 12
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
    xAxis: { type: 'value', axisLabel: { color: darkText, fontSize: 11, fontFamily: MONO_FONT, formatter: v => fmt(v) }, splitLine: { lineStyle: { color: darkLine, type: 'dashed' } } },
    yAxis: {
      type: 'category',
      data: arr.map(x => {
        const n = String(x[nameKey] || '')
        return n.length > 12 ? n.slice(0, 12) + '…' : n
      }),
      axisLabel: { color: darkText, fontSize: 11 },
      axisLine: { show: false }, axisTick: { show: false }
    },
    series: [{
      name: '数值', type: 'bar', data: arr.map(x => x[valueKey]), barWidth: '54%',
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.darkBarBg, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: { show: true, position: 'right', color: darkText, fontSize: 11, fontFamily: MONO_FONT, formatter: p => fmt(p.value) }
    }]
  }
}

const merchantsOption = computed(() => {
  const list = (data.value?.top_merchants || []).map(x => ({
    name: x.name,
    channel_label: x.channel_label,
    value: x.gmv
  }))
  return miniBarOption(list, 'name', 'value', verticalGradient(CHART_COLORS.cyanBarTop, CHART_COLORS.blueBarBot), v => '¥' + fmtMoney(v))
})

const packsOption = computed(() => {
  const list = (data.value?.top_packs || []).map(x => ({ name: x.title, value: x.orders }))
  return miniBarOption(list, 'name', 'value', verticalGradient(CHART_COLORS.indigoBarTop, CHART_COLORS.indigoBarBot), v => fmtNum(v))
})

const activeUsers = useCountUp(() => Number(data.value?.overview?.today?.active_users || 0))
const todayOrders = useCountUp(() => Number(data.value?.overview?.today?.orders || 0))
const todayGmv = useCountUp(() => Number(data.value?.overview?.today?.gmv || 0))
const monthGmv = useCountUp(() => Number(data.value?.overview?.month?.gmv || 0))
const totalGmv = useCountUp(() => Number(data.value?.overview?.total?.gmv || 0))

const kpis = computed(() => {
  const ov = data.value?.overview
  if (!ov) return []
  return [
    { label: '今日下单用户', value: fmtNum(activeUsers.value), unit: '人', tone: 'cyan' },
    { label: '今日订单', value: fmtNum(todayOrders.value), unit: '笔', tone: 'cyan' },
    { label: '今日 GMV', value: '¥' + fmtMoney(todayGmv.value), unit: '', tone: 'blue' },
    { label: '本月 GMV', value: '¥' + fmtMoney(monthGmv.value), unit: '', tone: 'indigo' },
    { label: '累计 GMV', value: '¥' + fmtMoney(totalGmv.value), unit: '', tone: 'violet' }
  ]
})

async function toggleFullscreen() {
  try {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen()
    } else {
      await document.exitFullscreen()
    }
  } catch (_) {
    // 浏览器拒绝全屏（例如权限策略）时保持当前视图
  }
}
function onFullscreenChange() {
  isFullscreen.value = Boolean(document.fullscreenElement)
}
let releaseEsc = null
function onEscExit() {
  if (document.fullscreenElement) return
  emit('exit')
}

function onVisibilityChange() {
  if (document.hidden) return
  const left = Math.max(0, Math.ceil((REFRESH_MS - (Date.now() - lastRefreshAt)) / 1000))
  countdown.value = left
  if (left <= 0) {
    load()
  }
}

onMounted(() => {
  load()
  dataTimer = setInterval(() => { if (!document.hidden) load() }, REFRESH_MS)
  clockTimer = setInterval(() => { if (!document.hidden) now.value = new Date() }, 1000)
  tickTimer = setInterval(() => {
    if (document.hidden) return
    const remain = Math.max(0, REFRESH_MS - (Date.now() - lastRefreshAt))
    countdownRatio.value = remain / REFRESH_MS
    countdown.value = Math.ceil(remain / 1000)
  }, 250)
  document.addEventListener('fullscreenchange', onFullscreenChange)
  document.addEventListener('visibilitychange', onVisibilityChange)
  releaseEsc = registerEscHandler(onEscExit)
})

onUnmounted(() => {
  unmounted = true
  if (dataTimer) clearInterval(dataTimer)
  if (clockTimer) clearInterval(clockTimer)
  if (tickTimer) clearInterval(tickTimer)
  if (resetRaf) { cancelAnimationFrame(resetRaf); resetRaf = 0 }
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
})
</script>

<template>
  <div class="screen-root screen-flagship">
    <div class="screen-stage">
      <div class="screen-header">
        <div class="screen-title">
          <span class="screen-title-dot"></span>
          监控大屏 · 征订运营数据中心
        </div>
        <div class="screen-right">
          <span class="live-tag"><span class="live-dot"></span>实时同步</span>
          <span class="screen-clock">{{ clockText }}</span>
          <button class="screen-exit" type="button" title="手动刷新" :disabled="loadInFlight" @click="load(true)">
            <Icon name="refresh" :size="13" :class="{ 'spin-icon': loadInFlight }" />刷新
          </button>
          <button class="screen-exit" type="button" :title="isFullscreen ? '退出全屏' : '进入全屏'" @click="toggleFullscreen">
            <Icon :name="isFullscreen ? 'sidebarCollapse' : 'sidebarExpand'" :size="13" />{{ isFullscreen ? '退出全屏' : '全屏' }}
          </button>
          <button class="screen-exit" type="button" @click="emit('exit')">退出大屏</button>
        </div>
        <div class="countdown-track" aria-hidden="true">
          <div class="countdown-fill" :class="{ 'is-resetting': countdownResetting }" :style="{ transform: countdownScale }"></div>
        </div>
      </div>
      <Transition name="slide-down">
        <div v-if="syncWarning" class="sync-warning-bar" role="status">
          <Icon name="alert" :size="13" />
          <span>{{ syncWarning }}</span>
          <button type="button" class="sync-close" aria-label="关闭同步提示" @click="syncWarning = ''">×</button>
        </div>
      </Transition>

      <Transition name="fade" mode="out-in">
      <div v-if="data" key="screen-ready" class="screen-ready-wrap">
        <div class="screen-kpi-row">
          <div class="screen-kpi corner-card stagger-in" v-for="(k, idx) in kpis" :key="k.label" :class="'tone-' + k.tone" :style="{ '--i': idx }">
            <div class="s-k-label">{{ k.label }}</div>
            <div class="s-k-value" :title="k.value + k.unit">
              {{ k.value }}<span class="s-k-unit">{{ k.unit }}</span>
            </div>
          </div>
        </div>

        <div class="screen-grid">
          <div class="screen-card corner-card s-span4 stagger-in" style="--i: 5">
            <div class="s-card-title">近 30 天订单与 GMV 趋势</div>
            <div class="screen-card-chart">
              <EChart :option="trendOption" height="100%" name="大屏-趋势" :exportable="false" dark :empty="!(data?.trend?.length)" />
            </div>
          </div>
          <div class="screen-card corner-card s-span2 stagger-in" style="--i: 6">
            <div class="s-card-title">渠道订单占比</div>
            <div class="screen-card-chart">
              <EChart :option="channelOption" height="100%" name="大屏-渠道" :exportable="false" dark :empty="!(data?.channels?.length)" />
            </div>
          </div>
          <div class="screen-card corner-card s-span2 stagger-in" style="--i: 7">
            <div class="s-card-title">今日 24 小时订单分布</div>
            <div class="screen-card-chart">
              <EChart :option="hourlyOption" height="100%" name="大屏-时段" :exportable="false" dark :empty="!(data?.hourly?.length)" />
            </div>
          </div>
          <div class="screen-card corner-card s-span2 stagger-in" style="--i: 8">
            <div class="s-card-title">商户交易 TOP 6（GMV）</div>
            <div class="screen-card-chart">
              <EChart :option="merchantsOption" height="100%" name="大屏-商户" :exportable="false" dark :empty="!(data?.top_merchants?.length)" />
            </div>
          </div>
          <div class="screen-card corner-card s-span2 stagger-in" style="--i: 9">
            <div class="s-card-title">套餐销量 TOP 6（订单数）</div>
            <div class="screen-card-chart">
              <EChart :option="packsOption" height="100%" name="大屏-套餐" :exportable="false" dark :empty="!(data?.top_packs?.length)" />
            </div>
          </div>
        </div>
      </div>

      <div v-else key="screen-loading" class="screen-dark-loading">
        <div v-if="error" class="screen-error">
          <Icon name="alert" :size="18" />
          <span>{{ error }}</span>
          <button class="screen-exit" type="button" @click="load(true)">重试</button>
        </div>
        <template v-else>
          <div class="screen-kpi-row">
            <div v-for="i in 5" :key="i" class="screen-kpi corner-card">
              <div class="skeleton-shimmer sk-dark-label"></div>
              <div class="skeleton-shimmer sk-dark-value"></div>
            </div>
          </div>
          <div class="screen-grid">
            <div class="screen-card corner-card s-span4"><div class="skeleton-shimmer sk-dark-chart"></div></div>
            <div class="screen-card corner-card s-span2"><div class="skeleton-shimmer sk-dark-chart"></div></div>
            <div class="screen-card corner-card s-span2"><div class="skeleton-shimmer sk-dark-chart"></div></div>
            <div class="screen-card corner-card s-span2"><div class="skeleton-shimmer sk-dark-chart"></div></div>
            <div class="screen-card corner-card s-span2"><div class="skeleton-shimmer sk-dark-chart"></div></div>
          </div>
        </template>
      </div>
      </Transition>
    </div>
  </div>
</template>

<style scoped>
.screen-ready-wrap {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: clamp(10px, 1.1vw, 16px);
}
.screen-flagship {
  background:
    radial-gradient(ellipse 70% 42% at 50% -12%, var(--screen-glow-cyan), transparent 70%),
    radial-gradient(ellipse 50% 36% at 88% 4%, var(--screen-glow-indigo), transparent 70%),
    radial-gradient(ellipse 40% 30% at 10% 96%, var(--screen-glow-blue), transparent 70%),
    var(--dark-deep-bg);
}
.screen-flagship .screen-stage {
  position: relative;
  background:
    radial-gradient(circle, var(--screen-grid-dot) 1px, transparent 1px) 0 0 / 28px 28px,
    transparent;
  color: var(--dark-text-sub);
}
.screen-flagship .screen-header {
  position: relative;
  border-bottom-color: var(--screen-divider-cyan);
  padding-bottom: 14px;
}
.screen-title-dot {
  box-shadow: 0 0 10px var(--screen-dot-glow);
  background: var(--accent-cyan);
}
.countdown-track {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--accent-cyan-soft);
  overflow: hidden;
}
.countdown-fill {
  height: 100%;
  width: 100%;
  transform-origin: left center;
  background: linear-gradient(90deg, var(--accent-cyan), var(--accent-indigo));
  box-shadow: 0 0 8px var(--screen-fill-glow);
  transition: transform 250ms linear;
}
.countdown-fill.is-resetting {
  transition: none;
}
.live-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--accent-cyan-text);
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--accent-cyan-soft);
  border: 1px solid var(--accent-cyan-border);
}
.sync-warning-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: var(--radius-control);
  background: var(--dark-warn-bg);
  border: 1px solid var(--dark-warn-border);
  color: var(--dark-warn-text);
  font-size: 12px;
}
.sync-close {
  margin-left: auto;
  border: none;
  background: transparent;
  color: inherit;
  font-size: 15px;
  line-height: 1;
  padding: 0 4px;
  cursor: pointer;
}
.screen-exit {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-color: var(--screen-exit-border);
  background: var(--screen-exit-bg);
  color: var(--dark-text-body);
}
.screen-exit:hover:not(:disabled) { border-color: var(--accent-cyan); color: var(--text-on-primary); }
.screen-exit:disabled { opacity: 0.6; cursor: not-allowed; }
.screen-flagship :focus-visible { outline-color: var(--accent-cyan); }

.screen-flagship .screen-kpi,
.screen-flagship .screen-card {
  position: relative;
  background: var(--dark-glass-bg);
  border: 1px solid var(--dark-line-soft);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  box-shadow: var(--dark-card-shadow);
}
.corner-card::before,
.corner-card::after {
  content: '';
  position: absolute;
  width: 8px;
  height: 8px;
  pointer-events: none;
  border-color: var(--screen-corner-cyan);
  border-style: solid;
}
.corner-card::before { top: 4px; left: 4px; border-width: 1.5px 0 0 1.5px; border-top-left-radius: var(--radius-control); }
.corner-card::after { right: 4px; bottom: 4px; border-width: 0 1.5px 1.5px 0; border-bottom-right-radius: var(--radius-control); }
.screen-flagship .s-card-title {
  color: var(--dark-text-sub);
  font-weight: 600;
  padding-left: 10px;
  border-left: 2px solid var(--accent-cyan);
}
.screen-flagship .s-k-value {
  font-size: clamp(20px, 1.95vw, 30px);
  background-clip: text;
  -webkit-background-clip: text;
  color: transparent;
}
.tone-cyan .s-k-value { background-image: linear-gradient(135deg, var(--screen-kpi-cyan-from), var(--accent-cyan)); }
.tone-blue .s-k-value { background-image: linear-gradient(135deg, var(--primary-badge-bg), var(--dark-accent)); }
.tone-indigo .s-k-value { background-image: linear-gradient(135deg, var(--screen-kpi-indigo-from), var(--screen-kpi-indigo-to)); }
.tone-violet .s-k-value { background-image: linear-gradient(135deg, var(--screen-kpi-purple-from), var(--screen-kpi-purple-to)); }
.screen-dark-loading { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: clamp(10px, 1.1vw, 16px); }
.screen-error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 18px;
  border-radius: var(--radius-card);
  background: var(--dark-err-bg);
  border: 1px solid var(--dark-err-border);
  color: var(--dark-err-text);
  font-size: 14px;
}
.sk-dark-label,
.sk-dark-value,
.sk-dark-chart {
  background: linear-gradient(90deg, var(--dark-skeleton-base) 25%, var(--dark-skeleton-shine) 50%, var(--dark-skeleton-base) 75%);
  background-size: 200% 100%;
}
.sk-dark-label { width: 46%; height: 10px; margin-bottom: 10px; }
.sk-dark-value { width: 76%; height: 28px; }
.sk-dark-chart { flex: 1; min-height: 140px; width: 100%; border-radius: var(--radius-control); }
@media (max-width: 768px) {
  .screen-right { gap: 8px; flex-wrap: wrap; }
  .screen-exit { padding: 5px 10px; min-height: var(--control-h-md); }
}
</style>
