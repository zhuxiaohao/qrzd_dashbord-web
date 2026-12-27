<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, SERIES_PALETTE, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'user',
  (days, start, end) => api.getUserAnalytics(days, 8, start, end)
)

// RFM 分层（近 365 天，独立加载，不随时间筛选变化）
const rfm = ref(null)
const rfmLoading = ref(false)
const rfmError = ref('')
async function loadRfm() {
  rfmLoading.value = true
  rfmError.value = ''
  try {
    const res = await api.getRfmAnalysis(365)
    rfm.value = res.data
  } catch (e) {
    rfm.value = null
    rfmError.value = e.message || 'RFM 接口请求失败，请稍后重试'
  } finally {
    rfmLoading.value = false
  }
}
onMounted(loadRfm)

const rfmOption = computed(() => {
  const segs = rfm.value?.segments || []
  if (!segs.length) return null
  const colors = segs.map((_, i) => SERIES_PALETTE[i % SERIES_PALETTE.length])
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const s = segs[ps[0].dataIndex]
        if (!s) return ''
        return `${escapeHtml(s.segment)}<br/>人数 ${fmtNum(s.users)}（${s.share_users}%）<br/>GMV ¥${fmtMoney(s.gmv)}（${s.share_gmv}%）<br/>人均 ¥${fmtMoney(s.avg_amount)}`
      }
    },
    legend: topLegend(['人数占比', 'GMV占比'], { top: 0, left: 0 }),
    grid: cartesianGrid(48, 20),
    xAxis: categoryAxis(segs.map(s => s.segment), {
      interval: 0,
      rotate: segs.length >= 5 ? 25 : 0,
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11, hideOverlap: true }
    }),
    yAxis: valueAxis({ percent: true }),
    series: [
      barSeries('人数占比', segs.map((s, i) => ({
        value: s.share_users,
        itemStyle: { color: colors[i], borderRadius: [6, 6, 0, 0] }
      })), {
        barMaxWidth: 36, barGap: '18%',
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: '{c}%', fontSize: 10, color: CHART_COLORS.slate }
      }),
      barSeries('GMV占比', segs.map(s => s.share_gmv), {
        color: CHART_COLORS.slateLight, barMaxWidth: 36,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: '{c}%', fontSize: 10, color: CHART_COLORS.slate }
      })
    ]
  }
})

const rfmColors = computed(() => {
  const m = {}
  ;(rfm.value?.segments || []).forEach((s, i) => { m[s.segment] = SERIES_PALETTE[i % SERIES_PALETTE.length] })
  return m
})

function rfmAdvice(seg) {
  const s = String(seg || '')
  if (s.includes('重要价值')) return '续订季优先维护'
  if (s.includes('一般价值')) return '引导连订'
  if (s.includes('重要保持')) return '开学季定向唤醒'
  if (s.includes('重要发展')) return '提升连订频次'
  if (s.includes('一般保持')) return '低成本消息触达'
  return '常规续订触达'
}

const kpis = computed(() => {
  const d = data.value
  if (!d) return []
  const s = d.summary
  const c = d.compare || {}
  return [
    { label: '下单用户', value: s.period_users, unit: '人', growth: c.period_users },
    { label: '新订用户', value: s.new_users, unit: '人', growth: c.new_users },
    { label: '历史用户', value: s.old_users, unit: '人', growth: c.old_users },
    { label: '周期内多单率', value: Number(s.repurchase_rate || 0), unit: '%', decimals: 2, growth: c.repurchase_rate, hint: '同一周期下单 ≥ 2 次占比（含补订/加购）' },
    { label: '人均订单', value: Number(s.orders_per_user || 0), unit: '单', decimals: 2, growth: null },
    { label: '单均金额', value: Number(s.avg_order_value || 0), prefix: '¥', decimals: 2, growth: c.avg_order_value }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.new_user_trend || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    grid: cartesianGrid(20),
    xAxis: categoryAxis(formatTrendLabels(t.map(x => x.date))),
    yAxis: valueAxis(),
    series: [lineSeries('新订用户', t.map(x => x.new_users), { area: true })]
  }
})

const newOldOption = computed(() => {
  const s = data.value?.summary || {}
  return donutOption(
    [
      { name: '新订用户', value: s.new_users || 0 },
      { name: '历史用户', value: s.old_users || 0 }
    ],
    {
      tooltipFormatter: '{b}: {c} 人 ({d}%)',
      colors: [SERIES_PALETTE[0], SERIES_PALETTE[2]],
      centerTitle: '总用户',
      centerValue: fmtNum(s.period_users || 0)
    }
  )
})

const semesterRetentionOption = computed(() => {
  const sr = data.value?.semester_retention || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const x = sr[ps[0].dataIndex]
        if (!x) return ''
        return `${escapeHtml(x.semester)}${x.ongoing ? '（进行中）' : ''}<br/>`
          + `对比上学期：${escapeHtml(x.prev_semester)}（${fmtNum(x.prev_users)} 人）<br/>`
          + `本学期下单：${fmtNum(x.cur_users)} 人<br/>`
          + `上学期续订：${fmtNum(x.retained_users)} 人<br/>`
          + `跨学期续订率：${x.retention_rate}%`
      }
    },
    legend: topLegend(['上学期续订', '本学期新订/回流', '跨学期续订率']),
    grid: cartesianGrid(48, 24),
    xAxis: categoryAxis(sr.map(x => x.semester + (x.ongoing ? '*' : '')), {
      rotate: sr.length > 6 ? 25 : 0,
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 }
    }),
    yAxis: [
      valueAxis({ formatter: v => v >= 10000 ? (v / 10000) + '万' : v }),
      valueAxis({ percent: true, splitLine: false, max: 100 })
    ],
    series: [
      {
        name: '上学期续订', type: 'bar', stack: 'u', barMaxWidth: 36,
        data: sr.map(x => x.retained_users),
        itemStyle: { color: CHART_COLORS.primary }
      },
      {
        name: '本学期新订/回流', type: 'bar', stack: 'u', barMaxWidth: 36,
        data: sr.map(x => x.other_users),
        itemStyle: { color: CHART_COLORS.slateLight, borderRadius: [6, 6, 0, 0] }
      },
      lineSeries('跨学期续订率', sr.map(x => x.retention_rate), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, showSymbol: true, symbol: 'circle', symbolSize: 6,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', distance: 6, formatter: '{c}%', fontSize: 10, color: CHART_COLORS.slateDark }
      })
    ]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="365" initial-key="365d" :loading="loading" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中...' : '导出明细 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <template v-if="loading && !data">
      <SkeletonBlock preset="kpi" :count="6" />
      <SkeletonBlock preset="charts8_4" height="280px" />
      <SkeletonBlock preset="chart" height="300px" />
    </template>
    <div v-else-if="data" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div class="kpi-grid six">
        <KpiCard
          v-for="(k, idx) in kpis" :key="k.label"
          :label="k.label" :value="k.value" :prefix="k.prefix || ''" :unit="k.unit || ''"
          :decimals="k.decimals || 0" :delta="k.growth" delta-label="较上期"
          :caption="k.growth === null ? '本周期指标' : (k.hint || '')"
          :stagger-index="idx"
        />
      </div>

      <div class="bento-grid">
        <div class="card chart-card span-8">
          <div class="chart-head"><div class="card-title"><Icon name="chart" :size="16" />新订用户趋势</div></div>
          <EChart :option="trendOption" :empty="!(data.new_user_trend || []).length" height="280px" mobile-height="220px" name="用户分析-新订趋势" />
        </div>
        <div class="card chart-card span-4">
          <div class="chart-head"><div class="card-title"><Icon name="database" :size="16" />新老用户占比</div></div>
          <EChart :option="newOldOption" :empty="!((data.summary?.new_users || 0) + (data.summary?.old_users || 0))" height="280px" mobile-height="220px" name="用户分析-新老用户" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="clock" :size="16" />跨学期续订率（上学期 → 本学期）</div>
          <span class="meta-right">自然学期：春 2-7 月 / 秋 8-次年1 月 · 标 * 为进行中学期</span>
        </div>
        <div class="retention-note">
          口径：跨学期续订率 =（上学期下单用户 ∩ 本学期下单用户）÷ 上学期下单用户数。进行中学期随征订推进会持续上升。
        </div>
        <EChart v-if="(data.semester_retention || []).length" :option="semesterRetentionOption" height="300px" mobile-height="240px" name="用户分析-跨学期续订率" />
        <div v-else class="chart-empty">暂无数据</div>
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="database" :size="16" />RFM 用户价值分层（近 365 天下单用户）</div>
          <span v-if="rfm" class="meta-right">共 {{ fmtNum(rfm.users) }} 人 · GMV ¥{{ fmtMoney(rfm.total_gmv) }} · R/F/M 四分位打分</span>
        </div>
        <SkeletonBlock v-if="rfmLoading" preset="lines" :count="4" />
        <EmptyState v-else-if="rfmError" tone="error" icon="alert" title="RFM 分层加载失败"
          :description="rfmError" retry retry-text="重新加载" @retry="loadRfm" />
        <template v-else-if="rfmOption">
          <EChart :option="rfmOption" height="300px" mobile-height="240px" name="用户分析-RFM分层" />
          <div class="table-scroll table-sticky-first rfm-table-wrap">
            <table class="data-table">
              <thead>
                <tr><th>客群</th><th class="num">人数</th><th class="num">人数占比</th><th class="num">GMV</th><th class="num">GMV占比</th><th class="num num-pad">人均消费</th><th>运营建议</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in rfm.segments" :key="s.segment">
                  <td><span class="seg-dot" :style="{ background: rfmColors[s.segment] || CHART_COLORS.primary }"></span><b>{{ s.segment }}</b></td>
                  <td class="num">{{ fmtNum(s.users) }}</td>
                  <td class="num">{{ s.share_users }}%</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ s.share_gmv }}%</td>
                  <td class="num num-pad">¥{{ fmtMoney(s.avg_amount) }}</td>
                  <td><span class="advice-pill">{{ rfmAdvice(s.segment) }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <EmptyState v-else compact title="暂无 RFM 分层数据" />
      </div>
    </div>
    <EmptyState v-else tone="error" title="用户分析数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
  </div>
</template>

<style scoped>
.retention-note { font-size: 12px; color: var(--text-muted); margin-bottom: 8px; line-height: 1.5; }
.rfm-table-wrap { margin-top: 12px; }
.seg-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 7px; vertical-align: middle; }
.advice-pill {
  display: inline-block;
  font-size: 11px;
  color: var(--primary);
  background: var(--primary-soft);
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-pill);
  padding: 2px 9px;
  white-space: nowrap;
}
@media (max-width: 768px) {
  .advice-pill { white-space: normal; min-width: 140px; }
}
</style>
