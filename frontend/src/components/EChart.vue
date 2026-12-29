<script setup>
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import echarts from '../utils/echartsCore'
import { CHART_COLORS, SANS_FONT } from '../utils/chartTheme'
import EmptyState from './EmptyState.vue'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '280px' },
  mobileHeight: { type: String, default: '' },
  preserveLandscapeHeight: { type: Boolean, default: false },
  exportable: { type: Boolean, default: true },
  name: { type: String, default: 'chart' },
  loading: { type: Boolean, default: false },
  empty: { type: Boolean, default: false },
  emptyTitle: { type: String, default: '暂无数据' },
  emptyDescription: { type: String, default: '' },
  dark: { type: Boolean, default: false },
  notMerge: { type: Boolean, default: false },
  retryable: { type: Boolean, default: false }
})
const emit = defineEmits(['chartClick', 'retry'])

const el = ref(null)
let chart = null
let resizeObserver = null
let lastNarrow = null
let lastShort = null
let lastW = 0
let lastH = 0
let lastSeriesSig = ''
let unmounted = false

function cloneAxis(axis) {
  if (Array.isArray(axis)) {
    return axis.map(a => a ? { ...a, axisLabel: a.axisLabel ? { ...a.axisLabel } : undefined } : a)
  }
  return axis ? { ...axis, axisLabel: axis.axisLabel ? { ...axis.axisLabel } : undefined } : axis
}

function applyNarrowTweaks(opt) {
  const shrinkAxis = (axis) => {
    const list = Array.isArray(axis) ? axis : (axis ? [axis] : [])
    for (const ax of list) {
      if (!ax || !ax.axisLabel) continue
      ax.axisLabel.fontSize = Math.min(Number(ax.axisLabel.fontSize) || 10, 9)
      if (ax.type === 'category' && typeof ax.axisLabel.width === 'number' && ax.axisLabel.width > 82) {
        ax.axisLabel.width = 82
      }
    }
  }
  if (opt.xAxis) opt.xAxis = cloneAxis(opt.xAxis)
  if (opt.yAxis) opt.yAxis = cloneAxis(opt.yAxis)
  shrinkAxis(opt.xAxis)
  shrinkAxis(opt.yAxis)

  if (opt.legend && !Array.isArray(opt.legend)) {
    opt.legend = {
      ...opt.legend,
      textStyle: opt.legend.textStyle ? { ...opt.legend.textStyle } : undefined
    }
    if (opt.legend.textStyle) {
      opt.legend.textStyle.fontSize = Math.min(Number(opt.legend.textStyle.fontSize) || 11, 10)
    }
    if (opt.legend.itemWidth) opt.legend.itemWidth = Math.min(opt.legend.itemWidth, 14)
    if (opt.legend.itemHeight) opt.legend.itemHeight = Math.min(opt.legend.itemHeight, 8)
  }

  // 地图 visualMap 在窄屏下改底部横条，防止遮挡地图左下省份
  if (opt.visualMap && !Array.isArray(opt.visualMap)) {
    opt.visualMap = {
      ...opt.visualMap,
      orient: 'horizontal',
      left: 'center',
      bottom: 4,
      itemWidth: 10,
      itemHeight: 72
    }
  }

  const ys = Array.isArray(opt.yAxis) ? opt.yAxis : (opt.yAxis ? [opt.yAxis] : [])
  const hasCategoryY = ys.some(a => a && a.type === 'category')
  const seriesList = Array.isArray(opt.series) ? opt.series : (opt.series ? [opt.series] : [])
  const hasRightLabel = hasCategoryY && seriesList.some(
    s => s && s.label && s.label.show && s.label.position === 'right'
  )

  if (opt.grid && !Array.isArray(opt.grid)) {
    const g = { ...opt.grid }
    if (typeof g.right === 'number') {
      const rightCap = hasRightLabel ? Math.min(g.right, 108) : 20
      if (g.right > rightCap) g.right = rightCap
    }
    if (typeof g.top === 'number') {
      const hasLegend = Boolean(opt.legend)
      const narrowMinTop = hasCategoryY ? 36 : (hasLegend ? 48 : 30)
      g.top = Math.max(g.top, narrowMinTop)
    }
    opt.grid = g
  }
  if (opt.xAxis && !Array.isArray(opt.xAxis) && opt.xAxis.type === 'category') {
    opt.xAxis.axisLabel = { hideOverlap: true, ...(opt.xAxis.axisLabel || {}) }
  }
  applyShortPieTweaks(opt)
}

function applyShortPieTweaks(opt) {
  if (!Array.isArray(opt.series)) return
  opt.series = opt.series.map(s => {
    if (!s || s.type !== 'pie') return s
    const radius = Array.isArray(s.radius) ? ['40%', '58%'] : '58%'
    return { ...s, radius, center: ['50%', '45%'] }
  })
}

function render() {
  if (!el.value || unmounted || props.loading) return
  if (props.empty) {
    if (chart) chart.clear()
    lastSeriesSig = ''
    return
  }
  const w = el.value.clientWidth || 0
  const h = el.value.clientHeight || 0
  if (w === 0 || h === 0) return
  if (!props.option || !Object.keys(props.option).length) {
    if (chart) chart.clear()
    lastSeriesSig = ''
    return
  }
  if (!chart) {
    chart = echarts.init(el.value)
    chart.on('click', (params) => emit('chartClick', params))
  }
  const isNarrow = w > 0 && w < 520
  const isShort = h > 0 && h <= 215
  lastNarrow = w > 0 ? isNarrow : lastNarrow
  lastShort = h > 0 ? isShort : lastShort

  const rawTooltip = props.option?.tooltip
  const opt = {
    textStyle: { fontFamily: SANS_FONT },
    animation: true,
    animationDuration: 850,
    animationEasing: 'exponentialOut',
    animationDurationUpdate: 420,
    animationEasingUpdate: 'exponentialOut',
    ...props.option,
    ...(rawTooltip && !Array.isArray(rawTooltip)
      ? { tooltip: { confine: true, ...rawTooltip } }
      : {})
  }

  if (props.exportable && !opt.toolbox) {
    opt.toolbox = {
      right: 0,
      top: 0,
      itemSize: isNarrow ? 14 : 12,
      iconStyle: { borderColor: props.dark ? CHART_COLORS.darkText : CHART_COLORS.slateMid },
      emphasis: { iconStyle: { borderColor: CHART_COLORS.primary } },
      feature: {
        saveAsImage: {
          pixelRatio: 2,
          backgroundColor: props.dark ? CHART_COLORS.darkBg : CHART_COLORS.white,
          title: '保存为图片',
          name: props.name
        }
      }
    }
    if (opt.grid && !Array.isArray(opt.grid) && typeof opt.grid.top === 'number') {
      const ys = Array.isArray(opt.yAxis) ? opt.yAxis : (opt.yAxis ? [opt.yAxis] : [])
      const hasAxisName = ys.some(a => a && a.name)
      const hasLegend = Boolean(opt.legend)
      const minTop = hasAxisName ? 56 : (hasLegend ? 44 : 28)
      if (opt.grid.top < minTop) {
        opt.grid = { ...opt.grid, top: minTop }
      }
    }
  }

  if (isNarrow) {
    applyNarrowTweaks(opt)
  } else if (isShort) {
    applyShortPieTweaks(opt)
  }
  const nextSeriesList = Array.isArray(opt.series) ? opt.series : (opt.series ? [opt.series] : [])
  const nextSeriesSig = nextSeriesList
    .map(s => `${s?.type || ''}:${s?.name || ''}:${s?.stack || ''}:${s?.yAxisIndex ?? ''}:${s?.xAxisIndex ?? ''}`)
    .join('|')
  const useReplaceMerge = !props.notMerge && Boolean(lastSeriesSig) && nextSeriesSig !== lastSeriesSig
  if (props.notMerge) {
    chart.setOption(opt, true)
  } else if (useReplaceMerge) {
    chart.setOption({ ...opt, animationDurationUpdate: 520 }, { notMerge: false, replaceMerge: ['series', 'xAxis', 'yAxis', 'grid', 'dataZoom', 'graphic', 'title', 'visualMap', 'legend'] })
  } else {
    chart.setOption(opt, false)
  }
  lastSeriesSig = nextSeriesSig
  lastW = w
  lastH = h
}

function handleResize() {
  if (unmounted || !el.value) return
  const w = el.value.clientWidth || 0
  const h = el.value.clientHeight || 0
  if (w <= 0) return
  if (!chart) {
    if (h > 0 && !props.loading && !props.empty) render()
    return
  }
  const isNarrow = w < 520
  const isShort = h > 0 && h <= 215
  const narrowChanged = lastNarrow === null || isNarrow !== lastNarrow
  const shortChanged = h > 0 && (lastShort === null || isShort !== lastShort)
  if (w === lastW && h === lastH && !narrowChanged && !shortChanged) return
  if (narrowChanged || shortChanged) {
    render()
  } else {
    lastW = w
    lastH = h
    chart.resize()
  }
}

let renderQueued = false
function scheduleRender() {
  if (renderQueued) return
  renderQueued = true
  nextTick(() => {
    renderQueued = false
    render()
  })
}

let resizeRafId = 0
let resizeSettleTimer = 0
onMounted(() => {
  if (unmounted || !el.value) return
  render()
  resizeObserver = new ResizeObserver(() => {
    if (unmounted || !el.value) return
    const w = el.value.clientWidth || 0
    const h = el.value.clientHeight || 0
    if (w === lastW && h === lastH) return
    if (!resizeRafId) {
      resizeRafId = requestAnimationFrame(() => {
        resizeRafId = 0
        if (unmounted || !el.value) return
        const cw = el.value.clientWidth || 0
        const ch = el.value.clientHeight || 0
        if (cw <= 0 || ch <= 0) return
        if (!chart) {
          if (!props.loading && !props.empty) render()
          return
        }
        if (cw === lastW && ch === lastH) return
        const nextNarrow = cw < 520
        const nextShort = ch <= 215
        if ((lastNarrow !== null && nextNarrow !== lastNarrow) || (lastShort !== null && nextShort !== lastShort)) {
          return
        }
        lastW = cw
        lastH = ch
        chart.resize()
      })
    }
    clearTimeout(resizeSettleTimer)
    resizeSettleTimer = setTimeout(handleResize, 280)
  })
  resizeObserver.observe(el.value)
})

watch(() => [props.option, props.dark], () => scheduleRender())
watch(() => [props.loading, props.empty], ([loading, empty], [, prevEmpty]) => {
  if ((!loading && !empty) || (empty && !prevEmpty)) scheduleRender()
})

onUnmounted(() => {
  unmounted = true
  clearTimeout(resizeSettleTimer)
  if (resizeRafId) { cancelAnimationFrame(resizeRafId); resizeRafId = 0 }
  if (resizeObserver) resizeObserver.disconnect()
  if (chart) { chart.dispose(); chart = null; lastSeriesSig = '' }
})
</script>

<template>
  <div
    class="echart-wrap"
    :class="{ 'echart-tall-landscape': preserveLandscapeHeight, 'is-dark': dark }"
    :style="{ '--chart-h': height, '--chart-h-sm': mobileHeight || height }"
  >
    <div ref="el" class="echart-box"></div>
    <Transition name="echart-fade">
      <div v-if="loading" key="loading" class="echart-overlay is-loading" aria-hidden="true">
        <div class="skeleton-shimmer echart-skeleton-head"></div>
        <div class="skeleton-shimmer echart-skeleton-body"></div>
      </div>
      <div v-else-if="empty" key="empty" class="echart-overlay is-empty">
        <EmptyState
          compact
          :title="emptyTitle"
          :description="emptyDescription"
          :retry="retryable"
          @retry="$emit('retry')"
        />
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.echart-wrap {
  position: relative;
  width: 100%;
  min-width: 0;
  height: var(--chart-h, 280px);
}
.echart-box {
  width: 100%;
  min-width: 0;
  overflow: hidden;
  height: 100%;
}
.echart-overlay {
  position: absolute;
  inset: 0;
  background: var(--card-bg);
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  z-index: var(--z-sticky);
}
.echart-overlay.is-loading {
  z-index: calc(var(--z-sticky) + 1);
}
.echart-overlay.is-empty {
  z-index: var(--z-sticky);
}
.echart-wrap.is-dark .echart-overlay {
  background: var(--dark-overlay-bg);
}
.echart-skeleton-head { width: 32%; height: 14px; flex-shrink: 0; }
.echart-skeleton-body { flex: 1; min-height: 0; }
.echart-fade-enter-active {
  transition: opacity 160ms var(--ease-out-expo);
}
.echart-fade-leave-active {
  transition: opacity 100ms var(--ease-out-expo);
  pointer-events: none;
}
.echart-fade-enter-from,
.echart-fade-leave-to {
  opacity: 0;
}
@media (max-width: 768px) {
  .echart-wrap {
    height: var(--chart-h-sm, var(--chart-h, 240px));
  }
}
@media (max-height: 500px) and (orientation: landscape) {
  .echart-wrap:not(.echart-tall-landscape) {
    height: min(var(--chart-h-sm, 220px), 200px);
  }
}
</style>
