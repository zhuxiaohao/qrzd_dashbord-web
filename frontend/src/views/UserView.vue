<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtGrowth, growthClass, escapeHtml } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'user',
  (days, start, end) => api.getUserAnalytics(days, 8, start, end)
)

// RFM 分层（近 365 天，独立加载，不随时间筛选变化）
const rfm = ref(null)
const rfmLoading = ref(false)
async function loadRfm() {
  rfmLoading.value = true
  try {
    const res = await api.getRfmAnalysis(365)
    rfm.value = res.data
  } catch (e) {
    // RFM 加载失败不阻塞主分析
  } finally {
    rfmLoading.value = false
  }
}

const rfmOption = computed(() => {
  const segs = rfm.value?.segments || []
  if (!segs.length) return null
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
      barSeries('人数占比', segs.map(s => s.share_users), {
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

function rfmAdvice(seg) {
  const s = String(seg || '')
  if (s.includes('重要价值')) return '高频高额老订户，续订季优先权益维护'
  if (s.includes('一般价值')) return '近期有订购但客单偏低，引导跨刊/多学期连订'
  if (s.includes('重要保持')) return '历史高额但距今较久，开学季定向唤醒促续订'
  if (s.includes('重要发展')) return '新近高潜订户，提升多学期连续订购频次'
  if (s.includes('一般保持')) return '低频久未订购，低成本消息触达召回'
  return '常规续订触达'
}

onMounted(loadRfm)

const kpis = computed(() => {
  const d = data.value
  if (!d) return []
  const s = d.summary
  const c = d.compare || {}
  return [
    { label: '下单用户', value: fmtNum(s.period_users), unit: '人', growth: c.period_users },
    { label: '新客', value: fmtNum(s.new_users), unit: '人', growth: c.new_users },
    { label: '老客', value: fmtNum(s.old_users), unit: '人', growth: c.old_users },
    { label: '周期内复购率', value: Number(s.repurchase_rate || 0).toFixed(2), unit: '%', growth: c.repurchase_rate, hint: '同一周期下单 ≥ 2 次占比' },
    { label: '人均订单', value: Number(s.orders_per_user || 0).toFixed(2), unit: '单', growth: null },
    { label: '客单价', value: '¥' + Number(s.avg_order_value || 0).toFixed(2), unit: '', growth: c.avg_order_value }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.new_user_trend || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    grid: cartesianGrid(20),
    xAxis: categoryAxis(t.map(x => x.date.slice(5))),
    yAxis: valueAxis(),
    series: [lineSeries('新增用户', t.map(x => x.new_users), { area: true })]
  }
})

const newOldOption = computed(() => {
  const s = data.value?.summary || {}
  return donutOption(
    [
      { name: '新客', value: s.new_users || 0 },
      { name: '老客', value: s.old_users || 0 }
    ],
    { tooltipFormatter: '{b}: {c} 人 ({d}%)' }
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
          + `上学期老客留存：${fmtNum(x.retained_users)} 人<br/>`
          + `跨学期留存率：${x.retention_rate}%`
      }
    },
    legend: topLegend(['上学期老客留存', '本学期新/回流用户', '跨学期留存率']),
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
        name: '上学期老客留存', type: 'bar', stack: 'u', barMaxWidth: 36,
        data: sr.map(x => x.retained_users),
        itemStyle: { color: CHART_COLORS.primary }
      },
      {
        name: '本学期新/回流用户', type: 'bar', stack: 'u', barMaxWidth: 36,
        data: sr.map(x => x.other_users),
        itemStyle: { color: CHART_COLORS.slateLight, borderRadius: [2, 2, 0, 0] }
      },
      lineSeries('跨学期留存率', sr.map(x => x.retention_rate), {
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

    <AnalyticsRange :initial-days="365" initial-key="365d" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出明细 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="data" class="kpi-grid six">
      <div v-for="k in kpis" :key="k.label" class="kpi-card">
        <div class="kpi-top"><span class="kpi-label">{{ k.label }}</span></div>
        <div class="kpi-value">{{ k.value }}<span class="kpi-unit">{{ k.unit }}</span></div>
        <div class="kpi-caption" v-if="k.growth !== null">
          较上期 <span class="growth" :class="growthClass(k.growth)">{{ fmtGrowth(k.growth) }}</span><span v-if="k.hint"> · {{ k.hint }}</span>
        </div>
        <div class="kpi-caption" v-else>本周期指标</div>
      </div>
    </div>
    <div v-else-if="loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="chart-grid">
        <div class="card chart-card span2">
          <div class="card-title"><Icon name="chart" />新增用户趋势</div>
          <EChart :option="trendOption" height="280px" mobile-height="220px" name="用户分析-新增趋势" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="database" />新老客占比</div>
          <EChart :option="newOldOption" height="280px" mobile-height="220px" name="用户分析-新老客" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title">
          <Icon name="clock" />学期跨期留存（上学期 → 本学期复购）
          <span class="meta-right">自然学期：春 2-7 月 / 秋 8-次年1 月 · 标 * 为进行中学期</span>
        </div>
        <div class="kpi-caption" style="margin-bottom:8px">
          口径：跨学期留存率 =（上学期下单用户 ∩ 本学期下单用户）÷ 上学期下单用户数。进行中学期随订购推进会持续上升。
        </div>
        <EChart v-if="(data.semester_retention || []).length" :option="semesterRetentionOption" height="300px" mobile-height="240px" name="用户分析-学期跨期留存" />
        <div v-else class="chart-empty">暂无数据</div>
      </div>

      <div class="card chart-card" v-if="rfmOption || rfmLoading">
        <div class="card-title">
          <Icon name="database" />RFM 客户分层（近 365 天下单账号）
          <span class="meta-right" v-if="rfm">
            共 {{ fmtNum(rfm.users) }} 人 · GMV ¥{{ fmtMoney(rfm.total_gmv) }} · R/F/M 四分位打分
          </span>
        </div>
        <div v-if="rfmLoading" class="chart-empty" style="height:160px">RFM 计算中...</div>
        <template v-else-if="rfmOption">
          <EChart :option="rfmOption" height="300px" mobile-height="240px" name="用户分析-RFM分层" />
          <div class="table-scroll table-sticky-first">
            <table class="data-table" style="margin-top:12px">
              <thead>
                <tr><th>客群</th><th class="num">人数</th><th class="num">人数占比</th><th class="num">GMV</th><th class="num">GMV占比</th><th class="num num-pad">人均消费</th><th>运营建议</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in rfm.segments" :key="s.segment">
                  <td><b>{{ s.segment }}</b></td>
                  <td class="num">{{ fmtNum(s.users) }}</td>
                  <td class="num">{{ s.share_users }}%</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ s.share_gmv }}%</td>
                  <td class="num num-pad">¥{{ fmtMoney(s.avg_amount) }}</td>
                  <td class="rfm-advice" style="color:var(--text-muted)">
                    {{ rfmAdvice(s.segment) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </div>
    </template>
  </div>
</template>

<style scoped>
@media (max-width: 768px) {
  .rfm-advice {
    white-space: normal !important;
    min-width: 180px;
  }
}
</style>
