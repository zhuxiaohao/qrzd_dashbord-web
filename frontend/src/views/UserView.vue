<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtPct, escapeHtml, formatTrendLabels } from '../utils/format'
import {
  CHART_COLORS, BASE_TOOLTIP, BAR_RADIUS_MD, SERIES_PALETTE, categoryAxis, valueAxis, topLegend,
  cartesianGrid, lineSeries, barSeries, donutOption
} from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'user',
  (days, start, end, signal) => api.getUserAnalytics(days, 8, start, end, signal),
  {
    onLoaded: (_d, r) => {
      if (freqScope.value === 'period') loadFreq(r)
    }
  }
)

// 用户下单次数分布（独立异步加载，优先读快照实现秒开）
const freqScope = ref('period')
const freq = ref(null)
const freqLoading = ref(false)
const freqError = ref('')
let freqReqSeq = 0

async function loadFreq(r = range.value, scope = freqScope.value) {
  const mySeq = ++freqReqSeq
  freqLoading.value = true
  freqError.value = ''
  try {
    const target = r || range.value
    const res = await api.getUserOrderFrequency(target.days, target.start, target.end, scope)
    if (mySeq !== freqReqSeq) return
    freq.value = res.data
  } catch (e) {
    if (mySeq !== freqReqSeq) return
    freq.value = null
    freqError.value = e.message || '下单次数分布加载失败，请稍后重试'
  } finally {
    if (mySeq === freqReqSeq) freqLoading.value = false
  }
}

function setFreqScope(nextScope) {
  if (freqScope.value === nextScope) return
  freqScope.value = nextScope
  loadFreq(range.value, nextScope)
}

function onUserRangeChange(r) {
  onRangeChange(r)
}

function refreshAll() {
  refresh()
  if (freqScope.value !== 'period') loadFreq(range.value, freqScope.value)
}

// RFM 分层（近 365 天，独立加载，不随时间筛选变化）
const rfm = ref(null)
const rfmLoading = ref(false)
const rfmError = ref('')
let rfmReqSeq = 0
async function loadRfm() {
  const mySeq = ++rfmReqSeq
  rfmLoading.value = true
  rfmError.value = ''
  try {
    const res = await api.getRfmAnalysis(365)
    if (mySeq !== rfmReqSeq) return
    rfm.value = res.data
  } catch (e) {
    if (mySeq !== rfmReqSeq) return
    rfm.value = null
    rfmError.value = e.message || 'RFM 接口请求失败，请稍后重试'
  } finally {
    if (mySeq === rfmReqSeq) rfmLoading.value = false
  }
}
const barReady = ref(false)
let barRaf1 = 0
let barRaf2 = 0
let barSeq = 0
let hasAnimatedBars = false
let barPanelMounted = false
function cancelBarRaf() {
  if (barRaf1) { cancelAnimationFrame(barRaf1); barRaf1 = 0 }
  if (barRaf2) { cancelAnimationFrame(barRaf2); barRaf2 = 0 }
}
function triggerBarAnim() {
  if (hasAnimatedBars || !freq.value || !barPanelMounted) return
  hasAnimatedBars = true
  const mySeq = ++barSeq
  cancelBarRaf()
  barReady.value = false
  barRaf1 = requestAnimationFrame(() => {
    barRaf1 = 0
    barRaf2 = requestAnimationFrame(() => {
      barRaf2 = 0
      if (mySeq === barSeq && freq.value && barPanelMounted) barReady.value = true
    })
  })
}
function onPanelAfterEnter(el) {
  if (el?.classList?.contains('analytics-body')) {
    barPanelMounted = true
    triggerBarAnim()
  }
}
function onPanelBeforeLeave(el) {
  if (el?.classList?.contains('analytics-body')) {
    barPanelMounted = false
    barSeq += 1
    cancelBarRaf()
    hasAnimatedBars = false
    barReady.value = false
  }
}
watch(() => freq.value, async (val) => {
  if (!val) {
    barSeq += 1
    cancelBarRaf()
    hasAnimatedBars = false
    barReady.value = false
    return
  }
  await nextTick()
  triggerBarAnim()
})
onMounted(() => {
  if (data.value) nextTick(() => {
    barPanelMounted = true
    triggerBarAnim()
  })
  loadRfm()
  // period 模式由 useAnalytics.onLoaded 统一触发 loadFreq，此处仅首次非 period 范围需手动拉取
  if (freqScope.value !== 'period') loadFreq(range.value, freqScope.value)
})
onUnmounted(() => {
  freqReqSeq += 1
  rfmReqSeq += 1
  barSeq += 1
  cancelBarRaf()
})

const freqOption = computed(() => {
  const buckets = freq.value?.buckets || []
  if (!buckets.length) return null
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const b = buckets[ps[0].dataIndex]
        if (!b) return ''
        return `下单 ${escapeHtml(b.bucket)}<br/>`
          + `用户数：${fmtNum(b.users)} 人（${fmtPct(b.share_users)}）<br/>`
          + `订单数：${fmtNum(b.orders)} 笔（${fmtPct(b.share_orders)}）<br/>`
          + `GMV：¥${fmtMoney(b.gmv)}（${fmtPct(b.share_gmv)}）<br/>`
          + `人均消费：¥${fmtMoney(b.avg_gmv_per_user)}`
      }
    },
    legend: topLegend(['用户占比', '订单占比', 'GMV 占比'], { top: 0, left: 0 }),
    grid: cartesianGrid(48, 20),
    xAxis: categoryAxis(buckets.map(b => b.bucket), {
      interval: 0,
      axisLabel: { color: CHART_COLORS.slateDark, fontSize: 11 }
    }),
    yAxis: valueAxis({ percent: true }),
    series: [
      barSeries('用户占比', buckets.map(b => b.share_users), {
        color: CHART_COLORS.primary,
        barMaxWidth: 28,
        barGap: '16%',
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slate }
      }),
      barSeries('订单占比', buckets.map(b => b.share_orders), {
        color: SERIES_PALETTE[1],
        barMaxWidth: 28,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slate }
      }),
      barSeries('GMV 占比', buckets.map(b => b.share_gmv), {
        color: CHART_COLORS.slateLight,
        barMaxWidth: 28,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slate }
      })
    ]
  }
})

const totalUsersAll = computed(() => Number(data.value?.summary?.total_users ?? freq.value?.total_users ?? 0))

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
        return `${escapeHtml(s.segment)}<br/>人数 ${fmtNum(s.users)}（${fmtPct(s.share_users)}）<br/>GMV ¥${fmtMoney(s.gmv)}（${fmtPct(s.share_gmv)}）<br/>人均 ¥${fmtMoney(s.avg_amount)}`
      }
    },
    legend: topLegend(['人数占比', 'GMV 占比'], { top: 0, left: 0 }),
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
        itemStyle: { color: colors[i], borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      })), {
        barMaxWidth: 36, barGap: '18%',
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slate }
      }),
      barSeries('GMV 占比', segs.map(s => s.share_gmv), {
        color: CHART_COLORS.slateLight, barMaxWidth: 36,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slate }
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
    { label: '人均订单', value: Number(s.orders_per_user || 0), unit: '笔', decimals: 2, growth: null },
    { label: '单均金额', value: Number(s.avg_order_value || 0), prefix: '¥', decimals: 2, growth: c.avg_order_value }
  ]
})

const trendOption = computed(() => {
  const t = data.value?.new_user_trend || []
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: ps => ps?.length ? `${escapeHtml(ps[0].axisValue)}<br/>新订用户：${fmtNum(ps[0].value)} 人` : ''
    },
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
      tooltipFormatter: p => `${escapeHtml(p.name)}: ${fmtNum(p.value)} 人 (${p.percent ?? 0}%)`,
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
          + `跨学期留存率：${fmtPct(x.retention_rate)}`
      }
    },
    legend: topLegend(['上学期续订', '本学期新订/回流', '跨学期留存率']),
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
        itemStyle: { color: CHART_COLORS.slateLight, borderRadius: [BAR_RADIUS_MD, BAR_RADIUS_MD, 0, 0] }
      },
      lineSeries('跨学期留存率', sr.map(x => x.retention_rate), {
        color: CHART_COLORS.slateDark, yAxisIndex: 1, showSymbol: true, symbol: 'circle', symbolSize: 6,
        labelLayout: { hideOverlap: true },
        label: { show: true, position: 'top', distance: 6, formatter: p => (p.value == null ? '' : `${p.value}%`), fontSize: 10, color: CHART_COLORS.slateDark }
      })
    ]
  }
})
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refreshAll">重试</button>
    </div>

    <AnalyticsRange :initial-days="365" initial-key="365d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onUserRangeChange" @refresh="refreshAll">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出用户汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in" @after-enter="onPanelAfterEnter" @before-leave="onPanelBeforeLeave">
      <div v-if="loading && !data" key="usr-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="6" />
        <SkeletonBlock preset="charts8_4" height="280px" />
        <SkeletonBlock preset="chart" height="300px" />
      </div>
      <div v-else-if="data" key="usr-body" class="analytics-body" :class="{ 'is-refetching': loading }">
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
          <div class="chart-head">
            <div class="card-title"><Icon name="database" :size="16" />新老用户占比</div>
            <span v-if="totalUsersAll" class="meta-right total-users-pill">历史总用户 {{ fmtNum(totalUsersAll) }} 人</span>
          </div>
          <EChart :option="newOldOption" :empty="!((data.summary?.new_users || 0) + (data.summary?.old_users || 0))" height="280px" mobile-height="220px" name="用户分析-新老用户" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="clock" :size="16" />跨学期留存率（上学期 → 本学期）</div>
          <span class="meta-right">自然学期：春 2-7 月 / 秋 8-次年1 月 · 标 * 为进行中学期</span>
        </div>
        <div class="retention-note">
          口径：跨学期留存率 =（上学期下单用户 ∩ 本学期下单用户）÷ 上学期下单用户数。进行中学期随征订推进会持续上升。
        </div>
        <EChart v-if="(data.semester_retention || []).length" :option="semesterRetentionOption" height="300px" mobile-height="240px" name="用户分析-跨学期留存率" />
        <EmptyState v-else compact title="暂无数据" />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="users" :size="16" />用户下单次数分布</div>
          <div class="freq-head-right">
            <span v-if="freq" class="meta-right freq-meta">
              总用户 <b>{{ fmtNum(totalUsersAll) }}</b> 人 · 本口径活跃 <b>{{ fmtNum(freq.active_users) }}</b> 人 · 周期内多单率 <b>{{ fmtPct(freq.repeat_rate) }}</b>
            </span>
            <div class="seg-track" role="group" aria-label="下单次数统计口径">
              <button type="button" class="seg-btn" :class="{ active: freqScope === 'period' }" :aria-pressed="freqScope === 'period'" @click="setFreqScope('period')">当前周期</button>
              <button type="button" class="seg-btn" :class="{ active: freqScope === 'all' }" :aria-pressed="freqScope === 'all'" @click="setFreqScope('all')">历史累计</button>
            </div>
          </div>
        </div>
        <div class="retention-note">
          口径：按已支付有效订单按用户编号去重统计下单次数；GMV 为实收金额。每日凌晨预计算快照，毫秒级直读。
        </div>
        <SkeletonBlock v-if="freqLoading && !freq" preset="lines" :count="4" />
        <EmptyState v-else-if="freqError" tone="error" icon="alert" title="下单次数分布加载失败"
          :description="freqError" retry @retry="loadFreq(range, freqScope)" />
        <template v-else-if="freqOption">
          <div :class="{ 'is-refetching': freqLoading }">
            <EChart :option="freqOption" height="290px" mobile-height="230px" name="用户分析-下单次数分布" />
            <div class="table-scroll table-sticky-first rfm-table-wrap">
              <table class="data-table">
                <thead>
                  <tr><th>下单次数</th><th class="num">用户数</th><th class="num">用户占比</th><th class="num">订单数</th><th class="num">订单占比</th><th class="num">GMV</th><th class="num">GMV 占比</th><th class="num num-pad">人均消费</th></tr>
                </thead>
                <tbody>
                  <tr v-for="b in freq.buckets" :key="b.sort_order">
                    <td><b>{{ b.bucket }}</b></td>
                    <td class="num">{{ fmtNum(b.users) }}</td>
                    <td class="num">
                      <span class="share-cell"><span class="inline-bar-track"><span class="inline-bar-fill" :style="{ transform: 'scaleX(' + (barReady ? Math.max(0, Math.min(1, Number(b.share_users || 0) / 100)) : 0) + ')' }"></span></span>{{ fmtPct(b.share_users) }}</span>
                    </td>
                    <td class="num">{{ fmtNum(b.orders) }}</td>
                    <td class="num">{{ fmtPct(b.share_orders) }}</td>
                    <td class="num">¥{{ fmtMoney(b.gmv) }}</td>
                    <td class="num">{{ fmtPct(b.share_gmv) }}</td>
                    <td class="num num-pad">¥{{ fmtMoney(b.avg_gmv_per_user) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </template>
        <EmptyState v-else compact title="暂无下单次数分布数据" />
      </div>

      <div class="card chart-card">
        <div class="chart-head">
          <div class="card-title"><Icon name="database" :size="16" />RFM 用户价值分层（近 365 天下单用户）</div>
          <span v-if="rfm" class="meta-right">共 {{ fmtNum(rfm.users) }} 人 · GMV ¥{{ fmtMoney(rfm.total_gmv) }} · R/F/M 四分位打分</span>
        </div>
        <SkeletonBlock v-if="rfmLoading" preset="lines" :count="4" />
        <EmptyState v-else-if="rfmError" tone="error" icon="alert" title="RFM 分层加载失败"
          :description="rfmError" retry @retry="loadRfm" />
        <template v-else-if="rfmOption">
          <EChart :option="rfmOption" height="300px" mobile-height="240px" name="用户分析-RFM分层" />
          <div class="table-scroll table-sticky-first rfm-table-wrap">
            <table class="data-table">
              <thead>
                <tr><th>客群</th><th class="num">用户数</th><th class="num">用户占比</th><th class="num">GMV</th><th class="num">GMV 占比</th><th class="num num-pad">人均消费</th><th>运营建议</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in rfm.segments" :key="s.segment">
                  <td><span class="seg-dot" :style="{ background: rfmColors[s.segment] || CHART_COLORS.primary }"></span><b>{{ s.segment }}</b></td>
                  <td class="num">{{ fmtNum(s.users) }}</td>
                  <td class="num">{{ fmtPct(s.share_users) }}</td>
                  <td class="num">¥{{ fmtMoney(s.gmv) }}</td>
                  <td class="num">{{ fmtPct(s.share_gmv) }}</td>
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
      <EmptyState v-else key="usr-empty" tone="error" title="订阅用户数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>
  </div>
</template>

<style scoped>
.retention-note { font-size: 12px; color: var(--text-muted); margin-bottom: 8px; line-height: 1.5; }
.total-users-pill {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--primary);
  background: var(--primary-soft);
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.freq-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.freq-meta b {
  font-family: var(--font-mono);
  color: var(--text-main);
  font-weight: 600;
}
.share-cell { display: inline-flex; align-items: center; justify-content: flex-end; gap: 6px; }
.share-cell .inline-bar-track { width: 46px; }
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
