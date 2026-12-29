import echarts from './echartsCore'

const { graphic } = echarts

// 统一图表色板与字体规范：品牌主色 + 8 色专业序列色板
export const CHART_COLORS = {
  primary: '#2563EB',
  /** 10% 半透明蓝叠层（区别于 CSS 实色 --primary-soft: #EFF6FF） */
  primarySoft: 'rgba(37, 99, 235, 0.10)',
  /** 预测区间 markArea 轻底纹（5% 透明蓝，避免遮挡折线重心） */
  primaryAreaTint: 'rgba(37, 99, 235, 0.05)',
  primaryMuted: '#93C5FD',
  primaryDark: '#1D4ED8',
  slate: '#64748B',
  slateLight: '#CBD5E1',
  slateMid: '#94A3B8',
  slateDark: '#334155',
  gridLine: '#F1F5F9',
  axisLine: '#E2E8F0',
  // 语义告警/成功/退款（仅用于状态、涨跌与告警；文字用 success，图形填充可用 successLight）
  success: '#047857',
  successLight: '#10B981',
  danger: '#DC2626',
  dangerSoft: 'rgba(220, 38, 38, 0.25)',
  unpaidBar: 'rgba(239, 68, 68, 0.34)',
  refundGradTop: 'rgba(239, 68, 68, 0.88)',
  refundGradBottom: 'rgba(220, 38, 38, 0.42)',
  warnLine: '#F59E0B',
  warnText: '#B45309',
  // 区域地图配色阶梯与业务热力图/排行配色
  mapArea: '#F1F5F9',
  mapPalette: ['#DBEAFE', '#93C5FD', '#3B82F6', '#1D4ED8'],
  heatSteps: ['#EFF6FF', '#BFDBFE', '#60A5FA', '#2563EB', '#1D4ED8'],
  heatLowText: '#1E3A8A',
  merchantTopColors: ['#F59E0B', '#94A3B8', '#FB923C'],
  secondary: '#0EA5E9',
  purple: '#8B5CF6',
  cyan: '#22D3EE',
  cyanGlow: 'rgba(34, 211, 238, 0.55)',
  cyanAreaTop: 'rgba(34, 211, 238, 0.24)',
  cyanAreaBot: 'rgba(34, 211, 238, 0.01)',
  indigo: '#6366F1',
  indigoTop: 'rgba(99, 102, 241, 0.9)',
  indigoBot: 'rgba(99, 102, 241, 0.25)',
  indigoMidTop: 'rgba(99, 102, 241, 0.8)',
  indigoMidBot: 'rgba(99, 102, 241, 0.2)',
  // 悬浮提示框配色
  tooltipBg: 'rgba(15, 23, 42, 0.92)',
  tooltipText: '#F8FAFC',
  // 深色大屏专用
  darkBg: '#0B1220',
  white: '#FFFFFF',
  darkText: '#94A3B8',
  darkLine: '#1E293B',
  darkPrimary: '#3B82F6',
  darkPrimarySoft: 'rgba(59, 130, 246, 0.14)',
  darkNeutral: '#475569',
  darkTooltipBg: 'rgba(15, 23, 42, 0.94)',
  darkTooltipBorder: '#1E3A5F',
  darkBarBg: 'rgba(148, 163, 184, 0.08)',
  cyanBarTop: 'rgba(34, 211, 238, 0.9)',
  blueBarBot: 'rgba(59, 130, 246, 0.4)',
  indigoBarTop: 'rgba(129, 140, 248, 0.9)',
  indigoBarBot: 'rgba(99, 102, 241, 0.35)',
  channelLlpay: '#06B6D4',
  darkCyanText: '#67E8F9',
  darkIndigoLight: '#818CF8'
}

export const BAR_RADIUS_MD = 4

export const SERIES_PALETTE = [
  '#2563EB', '#0EA5E9', '#6366F1', '#10B981',
  '#F59E0B', '#EC4899', '#8B5CF6', '#64748B'
]

export const MONO_FONT = '"JetBrains Mono", "SFMono-Regular", ui-monospace, Menlo, Monaco, Consolas, monospace'
export const SANS_FONT = '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'

export function verticalGradient(topColor, bottomColor) {
  return new graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: topColor },
    { offset: 1, color: bottomColor }
  ])
}

export const BASE_TOOLTIP = {
  confine: true,
  backgroundColor: CHART_COLORS.tooltipBg,
  borderWidth: 0,
  padding: 0,
  textStyle: { color: CHART_COLORS.tooltipText, fontSize: 12, fontFamily: SANS_FONT },
  extraCssText: 'backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); border-radius: var(--radius-control); box-shadow: 0 10px 28px rgba(15,23,42,0.22); padding: 10px 14px;'
}

// ============================================================================
// 图元工厂：把各分析页重复的坐标轴 / 网格 / 图例 / 系列样板收敛到一处。
// 只做「结构 + 主题」的默认值，调用方仍可传 option 片段覆盖任意字段。
// ============================================================================

/** 类别轴（X 轴）：默认 slate 小号等宽字体 + 浅色轴线的统一样式 */
export function categoryAxis(data, opts = {}) {
  const { rotate, interval, axisLabel, ...rest } = opts
  return {
    type: 'category',
    data,
    axisLabel: {
      color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT,
      hideOverlap: true,
      ...(rotate ? { rotate } : {}),
      ...(interval !== undefined ? { interval } : {}),
      ...(axisLabel || {})
    },
    axisLine: { lineStyle: { color: CHART_COLORS.axisLine } },
    ...rest
  }
}

/** 数值轴：默认右/左侧的浅色网格线，可指定格式化函数与百分比轴 */
export function valueAxis(opts = {}) {
  const { formatter, splitLine, percent, ...rest } = opts
  return {
    type: 'value',
    axisLabel: {
      color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT,
      ...(percent && !formatter ? { formatter: '{value}%' } : {}),
      ...(formatter ? { formatter } : {})
    },
    splitLine: splitLine === false
      ? { show: false }
      : { lineStyle: { color: CHART_COLORS.gridLine } },
    ...rest
  }
}

/** 图例：默认置于左上并预留右侧工具箱空间，防止与保存图片图标重叠 */
export function topLegend(data, opts = {}) {
  return {
    data, top: 0, left: 0, right: 36, type: 'scroll',
    textStyle: { color: CHART_COLORS.slate, fontSize: 11 }, ...opts
  }
}

/** 直角坐标系网格：默认四边留白 + containLabel，避免顶部标签与工具箱重叠 */
export function cartesianGrid(top = 28, right = 16) {
  return { left: 8, right, bottom: 8, top, containLabel: true }
}

/** 折线系列：统一平滑曲线、2px 线宽、渐变面积与系列聚焦 */
export function lineSeries(name, data, opts = {}) {
  const {
    color = CHART_COLORS.primary,
    area = false,
    areaColor = verticalGradient('rgba(37,99,235,0.22)', 'rgba(37,99,235,0.01)'),
    dashed = false,
    ...rest
  } = opts
  return {
    name, type: 'line', smooth: 0.34, data,
    ...(rest.showSymbol === undefined ? { showSymbol: false } : {}),
    lineStyle: { width: 2, color, ...(dashed ? { type: 'dashed' } : {}) },
    itemStyle: { color },
    emphasis: { focus: 'series' },
    ...(area ? { areaStyle: { color: areaColor } } : {}),
    ...rest
  }
}

/** 柱状系列：默认圆角 [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] + 逐柱入场延迟（浅合并 itemStyle 防覆盖默认色） */
export function barSeries(name, data, opts = {}) {
  const {
    color = CHART_COLORS.primary,
    barMaxWidth = 24,
    animationDelay = idx => idx * 30,
    itemStyle,
    ...rest
  } = opts
  return {
    name, type: 'bar', data, barMaxWidth, animationDelay,
    itemStyle: { color, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0], ...(itemStyle || {}) },
    ...rest
  }
}

/** 环形饼图：统一内外半径 / 居中 / 圆角描边 / 可选中心总计 */
export function donutOption(items, opts = {}) {
  const {
    radius = ['52%', '72%'],
    center = ['50%', '44%'],
    colors = SERIES_PALETTE,
    tooltipFormatter = '{b}: {c} ({d}%)',
    legend = true,
    centerTitle = '',
    centerValue = '',
    ...rest
  } = opts
  const hasCenter = centerValue !== '' || centerTitle !== ''
  const safeVal = String(centerValue ?? '').replace(/[{|}]/g, ' ')
  const safeTitle = String(centerTitle ?? '').replace(/[{|}]/g, ' ')
  const valFontSize = safeVal.length >= 9 ? 16 : (safeVal.length >= 7 ? 18 : 20)
  const centerText = [safeVal ? `{val|${safeVal}}` : '', safeTitle ? `{lbl|${safeTitle}}` : ''].filter(Boolean).join('\n')
  return {
    tooltip: { trigger: 'item', formatter: tooltipFormatter, ...BASE_TOOLTIP },
    ...(legend ? { legend: { bottom: 0, type: 'scroll', itemWidth: 14, itemHeight: 10, itemGap: 10, pageButtonGap: 6, textStyle: { color: CHART_COLORS.slate, fontSize: 11 } } } : {}),
    ...(hasCenter ? {
      title: {
        text: centerText,
        left: 'center',
        top: center[1],
        padding: 0,
        textVerticalAlign: 'middle',
        textStyle: {
          rich: {
            val: { color: CHART_COLORS.slateDark, fontSize: valFontSize, fontWeight: 600, fontFamily: MONO_FONT, lineHeight: valFontSize + 6, align: 'center' },
            lbl: { color: CHART_COLORS.slate, fontSize: 11, fontFamily: SANS_FONT, lineHeight: 16, align: 'center' }
          }
        }
      }
    } : {}),
    color: colors,
    series: [{
      type: 'pie', radius, center,
      padAngle: 2,
      avoidLabelOverlap: true,
      label: { show: false },
      itemStyle: { borderColor: '#FFFFFF', borderWidth: 2, borderRadius: 6 },
      emphasis: { scale: true, scaleSize: 6 },
      data: items,
      ...rest
    }]
  }
}

/** 横向条形排行：轨道背景 + 圆角条 + 前 3 名蓝色加粗序号 */
export function hbarRankOption(items, opts = {}) {
  const {
    seriesName = '数值',
    color = CHART_COLORS.primary,
    valueFmt = v => v,
    maxLabelLen = 14,
    rightPad = 72,
    ...rest
  } = opts
  const arr = [...(items || [])].reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      valueFormatter: v => (v == null ? '—' : String(valueFmt(v)))
    },
    grid: { left: 8, right: rightPad, bottom: 8, top: 24, containLabel: true },
    xAxis: valueAxis({ formatter: valueFmt }),
    yAxis: {
      type: 'category',
      data: arr.map(x => {
        const n = String(x.name || '')
        return n.length > maxLabelLen ? n.slice(0, maxLabelLen) + '…' : n
      }),
      axisLabel: {
        color: CHART_COLORS.slateDark, fontSize: 11, overflow: 'truncate', width: 120,
        formatter: (value, idx) => {
          const rank = arr.length - idx
          const safe = String(value ?? '').replace(/[{|}]/g, ' ')
          return rank <= 3
            ? `{rank|${rank}.} {name|${safe}}`
            : value
        },
        rich: {
          rank: { color: CHART_COLORS.primary, fontWeight: 700, fontFamily: MONO_FONT },
          name: { color: CHART_COLORS.slateDark, fontWeight: 600 }
        }
      },
      axisLine: { show: false }, axisTick: { show: false }
    },
    series: [{
      name: seriesName, type: 'bar', data: arr.map(x => x.value),
      barWidth: '54%', animationDelay: idx => idx * 30,
      showBackground: true,
      backgroundStyle: { color: CHART_COLORS.gridLine, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      itemStyle: { color, borderRadius: [0, BAR_RADIUS_MD, BAR_RADIUS_MD, 0] },
      label: {
        show: true, position: 'right', color: CHART_COLORS.slate,
        fontSize: 10, fontFamily: MONO_FONT, formatter: p => valueFmt(p.value)
      }
    }],
    ...rest
  }
}

/** 纵向柱状图：单系列快速构造（默认顶部数值标签） */
export function columnOption(labels, values, opts = {}) {
  const {
    seriesName = '订单数',
    color = CHART_COLORS.primary,
    valueFmt = v => v,
    barMaxWidth = 32,
    labelPosition = 'top',
    top = 20,
    legend = null,
    showLabel = true,
    xFontSize = 11,
    xInterval,
    yFormatter,
    ...rest
  } = opts
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      valueFormatter: v => (v == null ? '—' : String(valueFmt(v)))
    },
    ...(legend ? { legend: topLegend(legend) } : {}),
    grid: cartesianGrid(top),
    xAxis: categoryAxis(labels, {
      axisLabel: { color: CHART_COLORS.slate, fontSize: xFontSize },
      ...(xInterval !== undefined ? { interval: xInterval } : {})
    }),
    yAxis: valueAxis({ formatter: yFormatter }),
    series: [{
      name: seriesName, type: 'bar', data: values, barMaxWidth,
      animationDelay: idx => idx * 30,
      itemStyle: { color, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] },
      labelLayout: { hideOverlap: true },
      ...(showLabel ? {
        label: {
          show: true, position: labelPosition, color: CHART_COLORS.slate,
          fontSize: 10, fontFamily: MONO_FONT, formatter: p => valueFmt(p.value)
        }
      } : {})
    }],
    ...rest
  }
}
