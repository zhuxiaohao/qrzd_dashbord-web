<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import echarts from '../utils/echartsCore'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { fmtNum, fmtMoney, fmtPct, normalizeProvince, escapeHtml } from '../utils/format'
import { CHART_COLORS, BASE_TOOLTIP, BAR_RADIUS_MD, hbarRankOption } from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'
import { useRouteState } from '../composables/useRouteState'

const { routeQuery, patchQuery } = useRouteState()

const mapReady = ref(false)
const mapLoading = ref(true)
const mapError = ref('')
const selectedProvince = ref(null)
const cityRows = ref([])
const cityLoading = ref(false)
const cityError = ref('')
let cityReqSeq = 0

const drawer = ref({ open: false, level: 'province', loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerCols = computed(() => drawer.value.level === 'province'
  ? [
      { key: 'rank', label: '#', align: 'right', mono: true },
      { key: 'province_name', label: '省份' },
      { key: 'orders', label: '订单数', align: 'right', mono: true, format: fmtNum },
      { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) },
      { key: 'share', label: '占比', align: 'right', mono: true, format: fmtPct }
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
  mapLoading.value = true
  mapError.value = ''
  if (echarts.getMap('china')) {
    mapReady.value = true
    mapLoading.value = false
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
    mapError.value = '地图数据加载失败：' + (e.message || '网络异常')
  } finally {
    mapLoading.value = false
  }
}

const { range, data, loading, exporting, error, load, refresh, onRangeChange, exportExcel } = useAnalytics(
  'region',
  (days, start, end, signal) => api.getRegionAnalytics(days, start, end, signal),
  { autoLoad: false, onRangeSync: () => clearRegionDrill() }
)

let cityCtrl = null
// 仅清理组件内存态（浏览器前进/后退同步区间时调用，不改写历史记录）
function clearRegionDrill() {
  ++cityReqSeq
  if (cityCtrl) { try { cityCtrl.abort() } catch (_) {} cityCtrl = null }
  cityLoading.value = false
  selectedProvince.value = null
  cityRows.value = []
  cityError.value = ''
}

// 重置下钻状态并清理 URL 参数（用户主动切范围时调用）
function resetRegionDrill() {
  clearRegionDrill()
  patchQuery({ province_id: '' })
}

// 切换时间范围时清空下钻状态
function onRegionRangeChange(r) {
  range.value = r
  resetRegionDrill()
  load()
}

async function selectProvince(p, syncUrl = true) {
  selectedProvince.value = p
  if (syncUrl) patchQuery({ province_id: p.province_id })
  const mySeq = ++cityReqSeq
  if (cityCtrl) { try { cityCtrl.abort() } catch (_) {} }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  cityCtrl = ctrl
  cityLoading.value = true
  cityError.value = ''
  try {
    const res = await api.getRegionCities(p.province_id, range.value.days, range.value.start, range.value.end, ctrl?.signal)
    if (mySeq !== cityReqSeq) return
    cityRows.value = res.data || []
  } catch (e) {
    if (mySeq !== cityReqSeq || e?.name === 'AbortError') return
    cityRows.value = []
    cityError.value = '城市下钻失败：' + (e.message || '未知错误')
  } finally {
    if (mySeq === cityReqSeq) {
      if (cityCtrl === ctrl) cityCtrl = null
      cityLoading.value = false
    }
  }
}

function retryCity() {
  if (selectedProvince.value) selectProvince(selectedProvince.value, false)
}

function clearProvince() {
  ++cityReqSeq
  selectedProvince.value = null
  cityRows.value = []
  cityError.value = ''
  cityLoading.value = false
  patchQuery({ province_id: '' })
}

const isDesktopViewport = ref(typeof window !== 'undefined' ? window.innerWidth > 768 : true)
let resizeTimer = null
function onViewportResize() {
  if (resizeTimer) clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => {
    isDesktopViewport.value = window.innerWidth > 768
  }, 100)
}
let unmounted = false
onMounted(async () => {
  window.addEventListener('resize', onViewportResize)
  await Promise.all([ensureMap(), load()])
  if (unmounted) return
  const pid = routeQuery.value.province_id
  if (pid) {
    const matched = (data.value?.provinces || []).find(x => String(x.province_id) === String(pid))
    if (matched) selectProvince(matched, false)
  }
})
onUnmounted(() => {
  unmounted = true
  if (cityCtrl) { try { cityCtrl.abort() } catch (_) {} cityCtrl = null }
  if (resizeTimer) clearTimeout(resizeTimer)
  window.removeEventListener('resize', onViewportResize)
})

const summary = computed(() => {
  const list = data.value?.provinces || []
  const gmv = list.reduce((a, b) => a + b.gmv, 0)
  const orders = list.reduce((a, b) => a + b.orders, 0)
  const top = [...list].sort((a, b) => b.gmv - a.gmv)[0]
  return {
    provinceCount: data.value?.province_count ?? list.length,
    gmv,
    orders,
    topName: top?.province_name || '—',
    topShare: top && gmv ? (top.gmv / gmv * 100) : 0
  }
})

const kpis = computed(() => {
  const s = summary.value
  return [
    { label: '覆盖省份', value: s.provinceCount, unit: '个', icon: 'mapPin', caption: '全国省级行政区覆盖', decimals: 0 },
    { label: '全国 GMV', value: s.gmv, prefix: '¥', icon: 'wallet', caption: '按省份汇总 GMV', decimals: 0 },
    { label: 'TOP 1 省份占比', value: s.topShare, unit: '%', icon: 'target', caption: `领先省份：${s.topName}`, decimals: 1 },
    { label: '覆盖订单', value: s.orders, unit: '笔', icon: 'receipt', caption: '点击地图或排行下钻城市', decimals: 0 }
  ]
})

const mapOption = computed(() => {
  const list = data.value?.provinces || []
  const max = Math.max(1, ...list.map(p => Number(p.gmv) || 0))
  const selectedName = selectedProvince.value ? normalizeProvince(selectedProvince.value.province_name) : null
  const mapData = list.map(p => {
    const name = normalizeProvince(p.province_name)
    return {
      name,
      value: p.gmv,
      orders: p.orders,
      rawName: p.province_name,
      selected: name === selectedName
    }
  })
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
      textStyle: { color: CHART_COLORS.slate, fontSize: 10 },
      inRange: { color: CHART_COLORS.mapPalette }
    },
    series: [{
      type: 'map',
      map: 'china',
      roam: isDesktopViewport.value,
      zoom: 1.15,
      top: 10,
      bottom: 10,
      selectedMode: 'single',
      label: { show: false },
      itemStyle: { borderColor: CHART_COLORS.white, borderWidth: 0.6, areaColor: CHART_COLORS.mapArea },
      emphasis: { label: { show: true, fontSize: 10 }, itemStyle: { areaColor: CHART_COLORS.primaryMuted } },
      select: {
        itemStyle: { areaColor: CHART_COLORS.primary, borderColor: CHART_COLORS.primaryDark, borderWidth: 1.4 },
        label: { show: true, color: CHART_COLORS.white, fontSize: 10 }
      },
      data: mapData
    }]
  }
})

const provinceBarOption = computed(() => {
  const list = [...(data.value?.provinces || [])].sort((a, b) => Number(b.gmv || 0) - Number(a.gmv || 0)).slice(0, 15)
  const opt = hbarRankOption(
    list.map(p => ({ name: p.province_name, value: p.gmv })),
    { seriesName: 'GMV', valueFmt: v => '¥' + fmtMoney(v), rightPad: 72, maxLabelLen: 40 }
  )
  const selectedName = selectedProvince.value?.province_name
  const ordered = [...list].reverse()
  opt.series[0].data = ordered.map(p => ({
    value: p.gmv,
    itemStyle: {
      color: selectedName ? (p.province_name === selectedName ? CHART_COLORS.primary : CHART_COLORS.primaryMuted) : CHART_COLORS.primary,
      borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0],
      opacity: selectedName && p.province_name !== selectedName ? 0.45 : 1
    }
  }))
  return opt
})

const displayCities = computed(() => (
  selectedProvince.value ? cityRows.value : (data.value?.top_cities || [])
))

const cityBarOption = computed(() => hbarRankOption(
  [...(displayCities.value || [])].slice(0, 15).map(c => ({ name: c.city_name, value: c.gmv })),
  { seriesName: 'GMV', color: CHART_COLORS.slateDark, valueFmt: v => '¥' + fmtMoney(v), rightPad: 72, maxLabelLen: 40 }
))

function onMapClick(params) {
  if (params.componentType !== 'series') return
  const list = data.value?.provinces || []
  const p = list.find(x => normalizeProvince(x.province_name) === params.name)
  if (p) {
    if (selectedProvince.value?.province_id === p.province_id) clearProvince()
    else selectProvince(p)
  }
}

function onProvinceBarClick(params) {
  if (params.componentType !== 'series') return
  const list = data.value?.provinces || []
  const p = list.find(x => x.province_name === params.name)
  if (p) {
    if (selectedProvince.value?.province_id === p.province_id) clearProvince()
    else selectProvince(p)
  }
}
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner" role="alert">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onRegionRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出区域汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="!data && loading" key="reg-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="4" />
        <SkeletonBlock preset="charts8_4" height="380px" />
      </div>
      <EmptyState
        v-else-if="!data && !loading"
        key="reg-empty"
        tone="error"
        title="区域分析数据加载失败"
        description="请检查网络后重试加载区域分析数据"
        retry
        @retry="load"
      />
      <div v-else-if="data" key="reg-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid region-kpis">
        <KpiCard
          v-for="(k, i) in kpis"
          :key="k.label"
          :label="k.label"
          :value="k.value"
          :prefix="k.prefix"
          :unit="k.unit"
          :decimals="k.decimals"
          :icon="k.icon"
          :caption="k.caption"
          :stagger-index="i"
        />
      </div>

      <div class="bento-grid">
        <div class="card chart-card span-7">
          <div class="chart-head">
            <div class="card-title"><Icon name="mapPin" />全国 GMV 地图热力（省级）</div>
            <span class="region-tip">点击省份下钻城市</span>
          </div>
          <SkeletonBlock v-if="mapLoading" height="400px" />
          <EmptyState
            v-else-if="mapError"
            tone="error"
            title="地图加载失败"
            :description="mapError"
            retry
            retry-text="重新加载地图"
            @retry="ensureMap"
          />
          <EChart
            v-else-if="mapReady"
            :option="mapOption"
            :empty="!data.provinces?.length"
            :not-merge="true"
            height="420px"
            mobile-height="300px"
            name="区域分析-地图"
            @chart-click="onMapClick"
          />
        </div>

        <div class="card chart-card span-5">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" />省份 GMV 排行 TOP 15</div>
            <button type="button" class="btn-more" @click="openRegionDrawer('province')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart
            :option="provinceBarOption"
            :empty="!data.provinces?.length"
            height="400px"
            mobile-height="320px"
            preserve-landscape-height
            name="区域分析-省份排行"
            @chart-click="onProvinceBarClick"
          />
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title">
            <Icon name="building" />
            <span class="city-crumb" :key="selectedProvince ? selectedProvince.province_name : 'all'">
              <span>全国</span>
              <template v-if="selectedProvince">
                <Icon name="chevron" :size="12" />
                <b>{{ selectedProvince.province_name }}</b>
              </template>
              <span class="crumb-sub">· 城市 GMV 排行</span>
            </span>
          </div>
          <div class="city-actions">
            <button v-if="selectedProvince" type="button" class="chip chip-back" @click="clearProvince">返回全国</button>
            <button type="button" class="btn-more" @click="openRegionDrawer('city')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
        </div>
        <Transition name="view-fade" mode="out-in">
          <div v-if="cityLoading" key="loading" class="region-city-skeleton">
            <div class="skeleton-shimmer sk-city-line"></div>
            <div class="skeleton-shimmer sk-city-line"></div>
            <div class="skeleton-shimmer sk-city-line"></div>
            <div class="skeleton-shimmer sk-city-line"></div>
          </div>
          <EmptyState
            v-else-if="cityError"
            key="error"
            compact
            tone="error"
            title="城市下钻加载失败"
            :description="cityError"
            retry
            @retry="retryCity"
          />
          <EChart
            v-else-if="displayCities.length"
            key="chart"
            :option="cityBarOption"
            height="320px"
            mobile-height="300px"
            name="区域分析-城市排行"
          />
          <EmptyState
            v-else
            key="empty"
            compact
            title="暂无城市数据"
            description="选择其他省份或切换时间范围后重试"
          />
        </Transition>
      </div>
      </div>
    </Transition>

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

<style scoped>
.region-kpis { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.region-tip { font-size: 11px; color: var(--text-muted); }
.city-crumb { display: inline-flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.city-crumb b { color: var(--primary); font-weight: 600; }
.crumb-sub { color: var(--text-muted); font-weight: 400; }
.city-actions { display: flex; align-items: center; gap: 8px; }
.chip-back { cursor: pointer; color: var(--primary); background: var(--primary-soft); }
.region-city-skeleton { display: flex; flex-direction: column; gap: 12px; padding: 20px 4px; }
.sk-city-line { height: 28px; border-radius: var(--radius-control); }
@media (max-width: 1024px) {
  .region-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .region-tip { display: none; }
}
</style>
