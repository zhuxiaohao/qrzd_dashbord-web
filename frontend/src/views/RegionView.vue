<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import echarts from '../utils/echartsCore'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, normalizeProvince, escapeHtml } from '../utils/format'
import { CHART_COLORS, BASE_TOOLTIP, valueAxis, hbarRankOption } from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { useRouteState } from '../composables/useRouteState'

const { routeQuery, patchQuery } = useRouteState()

const mapReady = ref(false)
const selectedProvince = ref(null)
const cityRows = ref([])
const cityLoading = ref(false)

const drawer = ref({ open: false, level: 'province', loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = computed(() => drawer.value.level === 'province'
  ? [
      { key: 'rank', label: '#', align: 'right', mono: true },
      { key: 'province_name', label: '省份' },
      { key: 'orders', label: '订单数', align: 'right', mono: true, format: fmtNum },
      { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
      { key: 'share', label: '占比', align: 'right', mono: true, format: v => v + '%' }
    ]
  : [
      { key: 'rank', label: '#', align: 'right', mono: true },
      { key: 'city_name', label: '城市' },
      { key: 'province_name', label: '省份' },
      { key: 'orders', label: '订单数', align: 'right', mono: true, format: fmtNum },
      { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }
    ])
async function loadRegionDrawer() {
  const mySeq = ++drawerReqSeq
  drawer.value.loading = true
  drawer.value.error = ''
  try {
    const pid = drawer.value.level === 'city' ? selectedProvince.value?.province_id : null
    const r = await api.getRegionRankPage(drawer.value.level, pid, range.value.days, range.value.start, range.value.end, drawer.value.page, drawer.value.pageSize, drawer.value.q)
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
function openRegionDrawer(level) {
  drawer.value.level = level
  drawer.value.q = ''
  drawer.value.page = 1
  drawer.value.open = true
  loadRegionDrawer()
}

let chinaMapPromise = null
async function ensureMap() {
  if (echarts.getMap('china')) {
    mapReady.value = true
    return
  }
  try {
    if (!chinaMapPromise) {
      chinaMapPromise = fetch('/china.json').then(resp => {
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
        return resp.json()
      })
    }
    const geo = await chinaMapPromise
    echarts.registerMap('china', geo)
    mapReady.value = true
  } catch (e) {
    chinaMapPromise = null
    mapReady.value = false
  }
}

const { range, data, loading, error, load, refresh, onRangeChange, exportExcel } = useAnalytics(
  'region',
  (days, start, end) => api.getRegionAnalytics(days, start, end),
  { autoLoad: false }
)

// 切换时间范围时清空下钻状态
function onRegionRangeChange(r) {
  range.value = r
  selectedProvince.value = null
  cityRows.value = []
  patchQuery({ province_id: '' })
  load()
}

async function selectProvince(p, syncUrl = true) {
  selectedProvince.value = p
  if (syncUrl) patchQuery({ province_id: p.province_id })
  cityLoading.value = true
  try {
    const res = await api.getRegionCities(p.province_id, range.value.days, range.value.start, range.value.end)
    cityRows.value = res.data || []
  } catch (e) {
    cityRows.value = []
  } finally {
    cityLoading.value = false
  }
}

function clearProvince() {
  selectedProvince.value = null
  cityRows.value = []
  patchQuery({ province_id: '' })
}

const isDesktopViewport = ref(typeof window !== 'undefined' ? window.innerWidth > 768 : true)
function onViewportResize() {
  isDesktopViewport.value = window.innerWidth > 768
}
onMounted(async () => {
  window.addEventListener('resize', onViewportResize)
  await ensureMap()
  await load()
  const pid = routeQuery.value.province_id
  if (pid) {
    const matched = (data.value?.provinces || []).find(x => String(x.province_id) === String(pid))
    if (matched) selectProvince(matched, false)
  }
})
onUnmounted(() => {
  window.removeEventListener('resize', onViewportResize)
})

const mapOption = computed(() => {
  const list = data.value?.provinces || []
  const max = Math.max(1, ...list.map(p => p.gmv))
  const mapData = list.map(p => ({
    name: normalizeProvince(p.province_name),
    value: p.gmv,
    orders: p.orders,
    rawName: p.province_name
  }))
  return {
    tooltip: {
      trigger: 'item',
      ...BASE_TOOLTIP,
      formatter: params => {
        const d = params.data
        if (!d) return escapeHtml(params.name)
        return `${escapeHtml(d.rawName || params.name)}<br/>GMV：¥${fmtMoney(d.value)}<br/>订单：${fmtNum(d.orders)}`
      }
    },
    visualMap: {
      min: 0,
      max,
      orient: isDesktopViewport.value ? 'vertical' : 'horizontal',
      left: isDesktopViewport.value ? 12 : 'center',
      bottom: 6,
      itemWidth: 10,
      itemHeight: isDesktopViewport.value ? 80 : 72,
      text: ['高', '低'],
      textStyle: { color: '#64748B', fontSize: 10 },
      inRange: { color: ['#DBEAFE', '#93C5FD', '#3B82F6', '#1D4ED8'] }
    },
    series: [{
      type: 'map',
      map: 'china',
      roam: isDesktopViewport.value,
      zoom: 1.15,
      top: 10,
      bottom: 10,
      label: { show: false },
      itemStyle: { borderColor: '#fff', borderWidth: 0.6, areaColor: '#F1F5F9' },
      emphasis: { label: { show: true, fontSize: 10 }, itemStyle: { areaColor: CHART_COLORS.primaryDark } },
      select: { disabled: true },
      data: mapData
    }]
  }
})

const provinceBarOption = computed(() => hbarRankOption(
  [...(data.value?.provinces || [])].slice(0, 15).map(p => ({ name: p.province_name, value: p.gmv })),
  { seriesName: 'GMV', valueFmt: fmtMoney, rightPad: 64, maxLabelLen: 40 }
))

const displayCities = computed(() => (
  selectedProvince.value ? cityRows.value : (data.value?.top_cities || [])
))

const cityBarOption = computed(() => hbarRankOption(
  [...(displayCities.value || [])].slice(0, 15).map(c => ({ name: c.city_name, value: c.gmv })),
  { seriesName: 'GMV', color: CHART_COLORS.slateDark, valueFmt: fmtMoney, rightPad: 64, maxLabelLen: 40 }
))

function onMapClick(params) {
  if (params.componentType !== 'series') return
  const list = data.value?.provinces || []
  const p = list.find(x => normalizeProvince(x.province_name) === params.name)
  if (p) selectProvince(p)
}

function onProvinceBarClick(params) {
  if (params.componentType !== 'series') return
  const list = data.value?.provinces || []
  const p = list.find(x => x.province_name === params.name)
  if (p) selectProvince(p)
}
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRegionRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出明细 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="!data && loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="stat-strip">
        <span>覆盖省份：<b>{{ data.province_count }}</b> 个</span>
        <span>全国 GMV：<b>¥{{ fmtMoney((data.provinces || []).reduce((a, b) => a + b.gmv, 0)) }}</b></span>
        <span style="color:var(--text-muted)">点击地图或省份排行可下钻城市</span>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="folder" />全国 GMV 地图热力（省级）</div>
        <EChart v-if="mapReady" :option="mapOption" height="420px" mobile-height="300px" name="区域分析-地图" @chart-click="onMapClick" />
        <div v-else class="chart-empty">正在加载地图数据...</div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />省份 GMV 排行 TOP15<button class="btn-more" @click="openRegionDrawer('province')">查看更多 <Icon name="chevron" :size="13" /></button></div>
          <EChart :option="provinceBarOption" height="400px" mobile-height="320px" preserve-landscape-height name="区域分析-省份排行" @chart-click="onProvinceBarClick" />
        </div>

        <div class="card chart-card">
          <div class="card-title" style="flex-wrap:wrap">
            <Icon name="chart" />
            {{ selectedProvince ? `${selectedProvince.province_name} · 城市 GMV 排行` : '城市 GMV 排行 TOP15（全部省份）' }}
            <span v-if="selectedProvince" class="chip" style="cursor:pointer" @click="clearProvince">返回全国</span>
            <button class="btn-more" @click="openRegionDrawer('city')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <div v-if="cityLoading" class="chart-empty chart-empty-tall">加载中...</div>
          <EChart
            v-else-if="displayCities.length"
            :option="cityBarOption"
            height="400px"
            mobile-height="320px"
            preserve-landscape-height
            name="区域分析-城市排行"
          />
          <div v-else class="chart-empty chart-empty-tall">暂无城市数据</div>
        </div>
      </div>
    </template>

    <DataDrawer
      :open="drawer.open"
      :title="drawer.level === 'province' ? '全部省份 GMV 排行' : (selectedProvince ? `${selectedProvince.province_name} · 城市排行` : '全部城市 GMV 排行')"
      :columns="drawerCols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      :error="drawer.error"
      search-placeholder="搜索省份或城市"
      @close="drawer.open = false"
      @update:page="p => { drawer.page = p; loadRegionDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; loadRegionDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; loadRegionDrawer() }"
    />
  </div>
</template>
