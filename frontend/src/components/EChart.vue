<script setup>
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import * as echarts from 'echarts'
import { CHART_COLORS, SANS_FONT } from '../utils/chartTheme'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '280px' },
  exportable: { type: Boolean, default: true },
  name: { type: String, default: 'chart' }
})
const emit = defineEmits(['chartClick'])

const el = ref(null)
let chart = null
let resizeObserver = null
let lastNarrow = null
let unmounted = false

// 窄屏（手机）图表微调：浅拷贝避免原地污染 props.option（FE-07）
function cloneAxis(axis) {
  if (Array.isArray(axis)) return axis.map(a => a ? { ...a, axisLabel: a.axisLabel ? { ...a.axisLabel } : undefined } : a)
  return axis ? { ...axis, axisLabel: axis.axisLabel ? { ...axis.axisLabel } : undefined } : axis
}

function applyNarrowTweaks(opt) {
  const shrinkAxis = (axis) => {
    const list = Array.isArray(axis) ? axis : (axis ? [axis] : [])
    for (const ax of list) {
      if (!ax || !ax.axisLabel) continue
      ax.axisLabel.fontSize = Math.min(Number(ax.axisLabel.fontSize) || 10, 9)
      if (ax.type === 'category' && typeof ax.axisLabel.width === 'number' && ax.axisLabel.width > 92) {
        ax.axisLabel.width = 92
      }
    }
  }
  if (opt.xAxis) opt.xAxis = cloneAxis(opt.xAxis)
  if (opt.yAxis) opt.yAxis = cloneAxis(opt.yAxis)
  shrinkAxis(opt.xAxis)
  shrinkAxis(opt.yAxis)
  if (opt.legend && !Array.isArray(opt.legend)) {
    opt.legend = { ...opt.legend, textStyle: opt.legend.textStyle ? { ...opt.legend.textStyle } : undefined }
    if (opt.legend.textStyle) opt.legend.textStyle.fontSize = Math.min(Number(opt.legend.textStyle.fontSize) || 11, 10)
    if (opt.legend.itemWidth) opt.legend.itemWidth = Math.min(opt.legend.itemWidth, 16)
    if (opt.legend.itemHeight) opt.legend.itemHeight = Math.min(opt.legend.itemHeight, 8)
  }
  const hasCategoryY = (() => {
    const ys = Array.isArray(opt.yAxis) ? opt.yAxis : (opt.yAxis ? [opt.yAxis] : [])
    return ys.some(a => a && a.type === 'category')
  })()
  if (opt.grid && !Array.isArray(opt.grid)) {
    const g = { ...opt.grid }
    if (typeof g.right === 'number' && g.right > 24) g.right = 24
    if (typeof g.top === 'number') g.top += hasCategoryY ? 28 : 12
    opt.grid = g
  }
}

function render() {
  if (!el.value) return
  if (!chart) {
    chart = echarts.init(el.value)
    chart.on('click', (params) => emit('chartClick', params))
  }
  const opt = {
    textStyle: { fontFamily: SANS_FONT },
    ...props.option
  }
  if (props.exportable && !opt.toolbox) {
    const narrow = (el.value.clientWidth || 0) < 520
    opt.toolbox = {
      right: 0,
      top: 0,
      itemSize: narrow ? 14 : 12,
      iconStyle: { borderColor: CHART_COLORS.slateMid },
      emphasis: { iconStyle: { borderColor: CHART_COLORS.primary } },
      feature: {
        saveAsImage: {
          pixelRatio: 2,
          backgroundColor: '#FFFFFF',
          title: '保存为图片',
          name: props.name
        }
      }
    }
    // 统一兜底：防止右上角保存图片图标或顶部图例压住坐标轴顶刻度 / 轴标题
    if (opt.grid && !Array.isArray(opt.grid) && typeof opt.grid.top === 'number') {
      const ys = Array.isArray(opt.yAxis) ? opt.yAxis : (opt.yAxis ? [opt.yAxis] : [])
      const hasAxisName = ys.some(a => a && a.name)
      const hasLegend = Boolean(opt.legend)
      const minTop = hasAxisName ? 64 : (hasLegend ? 46 : 28)
      if (opt.grid.top < minTop) {
        opt.grid = { ...opt.grid, top: minTop }
      }
    }
  }
  const narrowNow = (el.value.clientWidth || 0) < 520
  lastNarrow = narrowNow
  if (narrowNow) applyNarrowTweaks(opt)
  chart.setOption(opt, true)
}

onMounted(async () => {
  await nextTick()
  if (unmounted || !el.value) return
  render()
  resizeObserver = new ResizeObserver(() => {
    if (!chart || !el.value) return
    const narrowNow = (el.value.clientWidth || 0) < 520
    if (lastNarrow !== null && narrowNow !== lastNarrow) {
      render()
    }
    chart.resize()
  })
  resizeObserver.observe(el.value)
})

watch(() => props.option, () => render(), { deep: true })

onUnmounted(() => {
  unmounted = true
  if (resizeObserver) resizeObserver.disconnect()
  if (chart) { chart.dispose(); chart = null }
})
</script>

<template>
  <div ref="el" :style="{ width: '100%', minWidth: 0, height, overflow: 'hidden' }"></div>
</template>
