<script setup>
import { computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { fmtNum, fmtMoney, fmtPct, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, SERIES_PALETTE, MONO_FONT, BASE_TOOLTIP, BAR_RADIUS_MD, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption, verticalGradient
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const REFUND_ALERT = 2.5

const { data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'channel',
  (days, start, end, signal) => api.getChannelAnalytics(days, start, end, signal)
)

const summary = computed(() => {
  const ch = data.value?.channels || []
  const rs = data.value?.refund_summary || {}
  const orders = rs.orders || ch.reduce((a, b) => a + b.orders, 0)
  const gmv = ch.reduce((a, b) => a + b.gmv, 0)
  return {
    orders,
    gmv,
    refund_orders: rs.refund_orders || 0,
    refund_amount: rs.refund_amount || 0,
    refund_rate: rs.refund_rate || 0,
    aov: orders ? gmv / orders : 0
  }
})

const kpis = computed(() => {
  const s = summary.value
  const rateAlert = s.refund_rate > REFUND_ALERT
  return [
    { label: '订单数', value: s.orders, unit: '笔', icon: 'receipt', caption: '区间内全部渠道订单', decimals: 0 },
    { label: 'GMV', value: s.gmv, prefix: '¥', icon: 'wallet', caption: '区间成交总额', decimals: 0 },
    { label: '单均金额', value: s.aov, prefix: '¥', icon: 'chart', caption: 'GMV / 订单数', decimals: 2 },
    { label: '退款订单', value: s.refund_orders, unit: '笔', icon: 'close', caption: '发生退款的订单', decimals: 0 },
    { label: '退款金额', value: s.refund_amount, prefix: '¥', icon: 'alert', caption: '区间累计退款额', decimals: 0 },
    {
      label: '退款率',
      value: s.refund_rate,
      unit: '%',
      decimals: 2,
      icon: 'alert',
      invertDelta: true,
      danger: rateAlert,
      badge: rateAlert ? `超 ${REFUND_ALERT}% 警戒线` : '健康区间',
      badgeTone: rateAlert ? 'err' : 'ok',
      caption: rateAlert ? '建议排查渠道退款来源' : '处于合理波动范围'
    }
  ]
})

const channelColor = (idx) => SERIES_PALETTE[idx % SERIES_PALETTE.length]

const pieOption = computed(() => {
  const ch = data.value?.channels || []
  return donutOption(
    ch.map((x, i) => ({ name: x.name, value: x.orders, itemStyle: { color: channelColor(i) } })),
    { tooltipFormatter: p => `${escapeHtml(p.name)}: ${fmtNum(p.value)} 笔 (${p.percent ?? 0}%)`, centerValue: fmtNum(summary.value.orders), centerTitle: '总订单' }
  )
})

const refundTrendOption = computed(() => {
  const t = data.value?.refund_trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: ps => {
        if (!ps || !ps.length) return ''
        const lines = [escapeHtml(ps[0].axisValue)]
        for (const p of ps) {
          const val = p.seriesName === '退款率' ? fmtPct(p.value) : '¥' + fmtMoney(p.value)
          lines.push(`${p.marker}${escapeHtml(p.seriesName)}：${val}`)
        }
        return lines.join('<br/>')
      }
    },
    legend: topLegend(['退款金额', '退款率']),
    grid: cartesianGrid(36),
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.date))),
    yAxis: [
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
      valueAxis({ percent: true, splitLine: false })
    ],
    series: [
      barSeries('退款金额', t.map(x => x.refund_amount), {
        color: verticalGradient(CHART_COLORS.refundGradTop, CHART_COLORS.refundGradBottom),
        barMaxWidth: 14
      }),
      lineSeries('退款率', t.map(x => x.refund_rate), {
        color: CHART_COLORS.danger, yAxisIndex: 1, connectNulls: true
      })
    ]
  }
})

const channelBarOption = computed(() => {
  const ch = data.value?.channels || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: ps => ps?.length ? `${escapeHtml(ps[0].axisValue)}<br/>订单数：${fmtNum(ps[0].value)} 笔` : ''
    },
    grid: cartesianGrid(28),
    xAxis: categoryAxis(ch.map(x => x.name), { axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 } }),
    yAxis: valueAxis(),
    series: [{
      name: '订单数',
      type: 'bar',
      data: ch.map((x, i) => ({
        value: x.orders,
        itemStyle: { color: channelColor(i), borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      })),
      barMaxWidth: 38,
      animationDelay: idx => idx * 45,
      labelLayout: { hideOverlap: true },
      label: {
        show: true, position: 'top', color: CHART_COLORS.slate,
        fontSize: 10, fontFamily: MONO_FONT, formatter: p => fmtNum(p.value)
      }
    }]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出渠道汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <SkeletonBlock v-if="!data && loading" key="ch-skel" preset="kpi" :count="6" />
      <div v-else-if="data" key="ch-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid six">
        <KpiCard
          v-for="(k, i) in kpis"
          :key="k.label"
          :label="k.label"
          :value="k.value"
          :prefix="k.prefix"
          :unit="k.unit"
          :decimals="k.decimals"
          :icon="k.icon"
          :badge="k.badge"
          :badge-tone="k.badgeTone"
          :caption="k.caption"
          :danger="k.danger"
          :invert-delta="k.invertDelta"
          :stagger-index="i"
        />
      </div>

      <div class="bento-grid">
        <div class="card chart-card span-8">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" />退款趋势（金额 / 退款率）</div>
            <span class="channel-legend-note">金额（柱） · 退款率（线）</span>
          </div>
          <EChart
            :option="refundTrendOption"
            :empty="!data.refund_trend?.length"
            height="300px"
            mobile-height="230px"
            name="渠道质量-退款趋势"
          />
        </div>
        <div class="card chart-card span-4">
          <div class="chart-head">
            <div class="card-title"><Icon name="wallet" />渠道订单占比</div>
          </div>
          <EChart
            :option="pieOption"
            :empty="!data.channels?.length"
            height="300px"
            mobile-height="230px"
            name="渠道质量-渠道占比"
          />
        </div>
      </div>

      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" />渠道订单数对比</div>
          </div>
          <EChart
            :option="channelBarOption"
            :empty="!data.channels?.length"
            height="260px"
            mobile-height="220px"
            name="渠道质量-渠道对比"
          />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="receipt" />渠道质量明细</div>
            <span class="channel-legend-note">退款率警戒 {{ REFUND_ALERT }}%</span>
          </div>
          <div class="table-scroll table-sticky-first">
            <table class="data-table">
              <thead>
                <tr>
                  <th>渠道</th><th class="num">订单数</th><th class="num">订单占比</th><th class="num">GMV</th><th class="num">GMV 占比</th><th class="num">单均金额</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(c, i) in data.channels" :key="c.channel">
                  <td>
                    <span class="channel-dot" :style="{ background: channelColor(i) }"></span>
                    {{ c.name }}
                  </td>
                  <td class="num">{{ fmtNum(c.orders) }}</td>
                  <td class="num">{{ fmtPct(c.share_orders) }}</td>
                  <td class="num">¥{{ fmtMoney(c.gmv) }}</td>
                  <td class="num">{{ fmtPct(c.share_gmv) }}</td>
                  <td class="num">¥{{ Number(c.aov || 0).toFixed(2) }}</td>
                </tr>
                <tr v-if="!data.channels?.length">
                  <td colspan="6" class="table-empty">暂无渠道明细数据</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="summary.refund_rate > REFUND_ALERT" class="refund-alert">
            <Icon name="alert" :size="14" />
            当前区间整体退款率 {{ summary.refund_rate.toFixed(2) }}%，已超过 {{ REFUND_ALERT }}% 警戒线
          </div>
        </div>
      </div>
      </div>
      <EmptyState v-else key="ch-empty" tone="error" title="渠道数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>
  </div>
</template>

<style scoped>
.channel-legend-note { font-size: 11px; color: var(--text-muted); }
.channel-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 7px;
  vertical-align: 1px;
  flex-shrink: 0;
}
.table-empty { text-align: center; color: var(--text-muted); padding: 24px 12px !important; }
.refund-alert {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: var(--radius-control);
  background: var(--status-err-bg);
  color: var(--status-err-text);
  font-size: 12px;
  font-weight: 500;
}
</style>
