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

// 窄屏（手机）图表微调：缩小坐标轴/图例字号、收窄类目轴标签宽度，避免标签拥挤或与工具箱重叠
function applyNarrowTweaks(opt) {
  const shrinkAxis = (axis) => {
    const list = Array.isArray(axis) ? axis : (axis ? [axis] : [])
    for (const ax of list) {
      if (!ax || !ax.axisLabel) continue
      ax.axisLabel.fontSize = Math.min(Number(ax.axisLabel.fontSize) || 10, 9)
      // 类目轴标签（如横向条形图的长名称）：限制最大宽度，避免挤占绘图区
      if (ax.type === 'category' && typeof ax.axisLabel.width === 'number' && ax.axisLabel.width > 92) {
        ax.axisLabel.width = 92
      }
    }
  }
  shrinkAxis(opt.xAxis)
  shrinkAxis(opt.yAxis)
  if (opt.legend && !Array.isArray(opt.legend)) {
    if (opt.legend.textStyle) opt.legend.textStyle.fontSize = Math.min(Number(opt.legend.textStyle.fontSize) || 11, 10)
    if (opt.legend.itemWidth) opt.legend.itemWidth = Math.min(opt.legend.itemWidth, 16)
    if (opt.legend.itemHeight) opt.legend.itemHeight = Math.min(opt.legend.itemHeight, 8)
  }
  // 横向条形图（类目在 Y 轴）：窄屏下数值标签可能顶到右上角「保存图片」图标，增加顶部留白
  const hasCategoryY = (() => {
    const ys = Array.isArray(opt.yAxis) ? opt.yAxis : (opt.yAxis ? [opt.yAxis] : [])
    return ys.some(a => a && a.type === 'category')
  })()
  if (opt.grid && !Array.isArray(opt.grid)) {
    // 左侧条形图/双轴图：窄屏下收紧留白
    if (typeof opt.grid.right === 'number' && opt.grid.right > 24) opt.grid.right = 24
    // 顶部多留一点空间，避免右上角「保存图片」图标与右侧 Y 轴顶部刻度或在条形数值标签重叠
    if (typeof opt.grid.top === 'number') opt.grid.top += hasCategoryY ? 28 : 12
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
  if ((el.value.clientWidth || 0) < 520) applyNarrowTweaks(opt)
  chart.setOption(opt, true)
}

onMounted(async () => {
  await nextTick()
  render()
  resizeObserver = new ResizeObserver(() => chart && chart.resize())
  resizeObserver.observe(el.value)
})

watch(() => props.option, () => render(), { deep: true })

onUnmounted(() => {
  if (resizeObserver) resizeObserver.disconnect()
  if (chart) { chart.dispose(); chart = null }
})
</script>

<template>
  <div ref="el" :style="{ width: '100%', height }"></div>
</template>
