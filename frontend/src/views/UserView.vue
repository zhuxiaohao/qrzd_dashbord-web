<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtGrowth, growthClass } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { data, loading, error, onRangeChange, exportExcel } = useAnalytics(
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
        const s = segs[ps[0].dataIndex]
        if (!s) return ''
        return `${s.segment}<br/>人数 ${fmtNum(s.users)}（${s.share_users}%）<br/>GMV ¥${fmtMoney(s.gmv)}（${s.share_gmv}%）<br/>人均 ¥${fmtMoney(s.avg_amount)}`
      }
    },
    legend: topLegend(['人数占比', 'GMV占比'], { top: 0, left: 0 }),
    grid: cartesianGrid(48, 20),
    xAxis: categoryAxis(segs.map(s => s.segment), {
      interval: 0,
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 }
    }),
    yAxis: valueAxis({ percent: true }),
    series: [
      barSeries('人数占比', segs.map(s => s.share_users), {
        barMaxWidth: 36, barGap: '18%',
        label: { show: true, position: 'top', formatter: '{c}%', fontSize: 10, color: CHART_COLORS.slate }
      }),
      barSeries('GMV占比', segs.map(s => s.share_gmv), {
        color: CHART_COLORS.slateLight, barMaxWidth: 36,
        label: { show: true, position: 'top', formatter: '{c}%', fontSize: 10, color: CHART_COLORS.slate }
      })
    ]
  }
})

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
    { label: '复购率', value: Number(s.repurchase_rate || 0).toFixed(2), unit: '%', growth: c.repurchase_rate },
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

const retentionOption = computed(() => {
  const r = data.value?.retention || []
  return {
    tooltip: { trigger: 'axis', ...BASE_TOOLTIP },
    legend: topLegend(['周下单用户', '次周留存用户', '留存率']),
    grid: cartesianGrid(48, 24),
    xAxis: categoryAxis(r.map(x => x.week_start.slice(5))),
    yAxis: [valueAxis(), valueAxis({ percent: true, splitLine: false })],
    series: [
      barSeries('周下单用户', r.map(x => x.week_users), { color: CHART_COLORS.slateLight }),
      barSeries('次周留存用户', r.map(x => x.retained_users)),
      lineSeries('留存率', r.map(x => x.retention_rate), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, connectNulls: true
      })
    ]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRangeChange">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出明细 Excel</button>
      </template>
    </AnalyticsRange>

    <div v-if="data" class="kpi-grid six">
      <div v-for="k in kpis" :key="k.label" class="kpi-card">
        <div class="kpi-top"><span class="kpi-label">{{ k.label }}</span></div>
        <div class="kpi-value">{{ k.value }}<span class="kpi-unit">{{ k.unit }}</span></div>
        <div class="kpi-caption" v-if="k.growth !== null">
          较上期 <span class="growth" :class="growthClass(k.growth)">{{ fmtGrowth(k.growth) }}</span>
        </div>
        <div class="kpi-caption" v-else>本周期指标</div>
      </div>
    </div>
    <div v-else-if="loading" class="card" style="padding:24px;color:var(--text-muted)">加载中...</div>

    <template v-if="data">
      <div class="chart-grid">
        <div class="card chart-card span2">
          <div class="card-title"><Icon name="chart" />新增用户趋势</div>
          <EChart :option="trendOption" height="280px" name="用户分析-新增趋势" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="database" />新老客占比</div>
          <EChart :option="newOldOption" height="280px" name="用户分析-新老客" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="clock" />周留存（本周下单用户 → 下周是否再下单）</div>
        <EChart :option="retentionOption" height="300px" name="用户分析-周留存" />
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
          <EChart :option="rfmOption" height="300px" name="用户分析-RFM分层" />
          <div class="table-scroll">
            <table class="data-table" style="margin-top:12px">
              <thead>
                <tr><th>客群</th><th class="num">人数</th><th class="num">人数占比</th><th class="num">GMV</th><th class="num">GMV占比</th><th class="num" style="padding-right:24px">人均消费</th><th>运营建议</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in rfm.segments" :key="s.segment">
                  <td><b>{{ s.segment }}</b></td>
                  <td class="num">{{ fmtNum(s.users) }}</td>
                  <td class="num">{{ s.share_users }}%</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ s.share_gmv }}%</td>
                  <td class="num" style="padding-right:24px">¥{{ fmtMoney(s.avg_amount) }}</td>
                  <td style="color:var(--text-muted)">
                    {{ s.segment.includes('价值') ? '重点维护，优先权益' : s.segment.includes('发展') ? '提升频次与客单' : s.segment.includes('保持') ? '唤回触达' : '低成本召回' }}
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
