// 统一图表色板与字体规范：仅保留一个主色（Cobalt Blue）+ 中性灰阶
export const CHART_COLORS = {
  primary: '#2563EB',
  primarySoft: 'rgba(37, 99, 235, 0.10)',
  primaryMuted: '#93C5FD',
  primaryDark: '#1E40AF',
  slate: '#64748B',
  slateLight: '#CBD5E1',
  slateMid: '#94A3B8',
  slateDark: '#334155',
  gridLine: '#F1F5F9',
  axisLine: '#E5E7EB',
  // 语义告警/退款（仅用于退款、异常、负向指标）
  danger: '#DC2626',
  dangerSoft: 'rgba(220, 38, 38, 0.25)',
  // 深色大屏专用
  darkText: '#94A3B8',
  darkLine: '#1E293B',
  darkPrimary: '#3B82F6',
  darkPrimarySoft: 'rgba(59, 130, 246, 0.14)',
  darkNeutral: '#475569'
}

export const MONO_FONT = '"JetBrains Mono", "SFMono-Regular", ui-monospace, Menlo, Monaco, Consolas, monospace'
export const SANS_FONT = '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'

export const BASE_TOOLTIP = {
  confine: true,
  backgroundColor: '#111827',
  borderWidth: 0,
  textStyle: { color: '#F9FAFB', fontSize: 12, fontFamily: SANS_FONT }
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

/** 折线系列：统一 2px 线宽、无裁剪符号、可选面积填充 */
export function lineSeries(name, data, opts = {}) {
  const { color = CHART_COLORS.primary, area = false, dashed = false, ...rest } = opts
  return {
    name, type: 'line', smooth: false, data,
    ...(rest.showSymbol === undefined ? { showSymbol: false } : {}),
    lineStyle: { width: 2, color, ...(dashed ? { type: 'dashed' } : {}) },
    itemStyle: { color },
    ...(area ? { areaStyle: { color: CHART_COLORS.primarySoft } } : {}),
    ...rest
  }
}

/** 柱状系列：默认圆角 [2,2,0,0]、统一主色，可指定最大柱宽 */
export function barSeries(name, data, opts = {}) {
  const { color = CHART_COLORS.primary, barMaxWidth = 24, ...rest } = opts
  return {
    name, type: 'bar', data, barMaxWidth,
    itemStyle: { color, borderRadius: [2, 2, 0, 0] },
    ...rest
  }
}

/** 环形饼图：统一内外半径 / 居中 / 标签隐藏 / 白色描边，避免底部与图例重叠 */
export function donutOption(items, opts = {}) {
  const {
    radius = ['44%', '62%'], center = ['50%', '44%'],
    colors = [CHART_COLORS.primary, CHART_COLORS.slateLight],
    tooltipFormatter = '{b}: {c} ({d}%)', legend = true, ...rest
  } = opts
  return {
    tooltip: { trigger: 'item', formatter: tooltipFormatter, ...BASE_TOOLTIP },
    ...(legend ? { legend: { bottom: 0, type: 'scroll', textStyle: { color: CHART_COLORS.slate, fontSize: 11 } } } : {}),
    color: colors,
    series: [{
      type: 'pie', radius, center,
      avoidLabelOverlap: true, label: { show: false },
      itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
      data: items,
      ...rest
    }]
  }
}

/** 横向条形排行：预留顶部与右侧空间，避免数值标签被裁切或与工具箱重叠 */
export function hbarRankOption(items, opts = {}) {
  const {
    seriesName = '数值', color = CHART_COLORS.primary, valueFmt = v => v,
    maxLabelLen = 14, rightPad = 72, ...rest
  } = opts
  const arr = [...(items || [])].reverse()
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, ...BASE_TOOLTIP },
    grid: { left: 8, right: rightPad, bottom: 8, top: 24, containLabel: true },
    xAxis: valueAxis({ formatter: valueFmt }),
    yAxis: {
      type: 'category',
      data: arr.map(x => {
        const n = String(x.name || '')
        return n.length > maxLabelLen ? n.slice(0, maxLabelLen) + '…' : n
      }),
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, overflow: 'truncate', width: 120 },
      axisLine: { show: false }, axisTick: { show: false }
    },
    series: [{
      name: seriesName, type: 'bar', data: arr.map(x => x.value), barWidth: '54%',
      itemStyle: { color, borderRadius: [0, 2, 2, 0] },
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
    seriesName = '订单数', color = CHART_COLORS.primary, valueFmt = v => v,
    barMaxWidth = 32, labelPosition = 'top', top = 20, legend = null,
    showLabel = true, xFontSize = 11, xInterval, yFormatter,
    ...rest
  } = opts
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    ...(legend ? { legend: topLegend(legend) } : {}),
    grid: cartesianGrid(top),
    xAxis: categoryAxis(labels, {
      axisLabel: { color: CHART_COLORS.slate, fontSize: xFontSize },
      ...(xInterval !== undefined ? { interval: xInterval } : {})
    }),
    yAxis: valueAxis({ formatter: yFormatter }),
    series: [{
      name: seriesName, type: 'bar', data: values, barMaxWidth,
      itemStyle: { color, borderRadius: [2, 2, 0, 0] },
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
