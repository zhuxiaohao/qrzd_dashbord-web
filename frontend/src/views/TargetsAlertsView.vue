<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import { fmtNum, fmtMoney, escapeHtml } from '../utils/format'
import { CHART_COLORS, MONO_FONT, BASE_TOOLTIP } from '../utils/chartTheme'
import { useStore } from '../store'
import { useRouteState } from '../composables/useRouteState'

const { state } = useStore()
const { navigateTo } = useRouteState()
const isOps = computed(() => ['admin', 'ops'].includes(state.user?.role))

const loading = ref(false)
const error = ref('')
const notice = ref('')

const target = ref(null)
const alerts = ref([])
const forecast = ref(null)

async function loadAll() {
  loading.value = true
  error.value = ''
  await Promise.all([loadTarget(), loadAlerts(), loadForecast()])
  loading.value = false
}

async function loadTarget() {
  try {
    const r = await api.getTargetProgress()
    target.value = r.data
  } catch (e) { error.value = e.message || '目标进度加载失败' }
}

async function loadAlerts() {
  try {
    const r = await api.getAlerts()
    alerts.value = r.data.alerts || []
  } catch (e) { error.value = error.value || (e.message || '预警加载失败') }
}

async function loadForecast() {
  try {
    const r = await api.getForecast(3)
    forecast.value = r.data
  } catch (e) { error.value = error.value || (e.message || '预测加载失败') }
}

const editMonth = ref('')
const editOrders = ref('')
const editGmv = ref('')
const saving = ref(false)
async function saveTarget() {
  const month = editMonth.value || (target.value?.month || '')
  const orders = editOrders.value === '' ? null : Number(editOrders.value)
  const gmv = editGmv.value === '' ? null : Number(editGmv.value)
  if (orders === null && gmv === null) {
    error.value = '请至少填写订单数或 GMV 目标'
    return
  }
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const r = await api.saveTarget({ month, orders, gmv })
    target.value = r.data
    notice.value = `已保存 ${month} 月度目标`
    loadAlerts()
  } catch (e) {
    error.value = e.message || '目标保存失败'
  } finally {
    saving.value = false
  }
}

const targetItems = computed(() => {
  const t = target.value
  if (!t) return []
  return [t.orders, t.gmv].filter(Boolean)
})

function pct(v) {
  return v === null || v === undefined ? '—' : Number(v).toFixed(1) + '%'
}

const forecastOption = computed(() => {
  const f = forecast.value
  if (!f) return null
  const hist = f.history || []
  const fc = f.forecast || []
  const months = [...hist.map(h => h.month), ...fc.map(x => x.month)]
  const orders = [...hist.map(h => h.orders), ...fc.map(() => null)]
  const fcOrders = [...hist.map(() => null), ...fc.map(x => x.orders)]
  const gmv = [...hist.map(h => h.gmv), ...fc.map(() => null)]
  const fcGmv = [...hist.map(() => null), ...fc.map(x => x.gmv)]
  return {
    tooltip: {
      trigger: 'axis',
      ...BASE_TOOLTIP,
      formatter: (ps) => {
        if (!ps || !ps.length) return ''
        const i = ps[0].dataIndex
        const parts = [escapeHtml(months[i])]
        for (const p of ps) {
          if (p.value === null || p.value === undefined) continue
          const unit = p.seriesName.includes('GMV') ? '¥' + fmtMoney(p.value) : fmtNum(p.value) + ' 单'
          parts.push(`${p.marker}${escapeHtml(p.seriesName)} ${unit}`)
        }
        const fb = fc.find(x => x.month === months[i])
        if (fb) parts.push(`<span style="color:#94A3B8">${escapeHtml(fb.basis)}</span>`)
        return parts.join('<br/>')
      }
    },
    legend: { data: ['订单数(实际)', 'GMV(实际)', '订单数(预测)', 'GMV(预测)'], top: 0, left: 0, right: 36, type: 'scroll', textStyle: { color: CHART_COLORS.slate, fontSize: 11 } },
    grid: { left: 8, right: 24, bottom: 8, top: 74, containLabel: true },
    xAxis: { type: 'category', data: months, axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, hideOverlap: true, rotate: months.length > 10 ? 30 : 0 }, axisLine: { lineStyle: { color: CHART_COLORS.axisLine } } },
    yAxis: [
      { type: 'value', name: '订单', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 }, axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { lineStyle: { color: CHART_COLORS.gridLine } } },
      { type: 'value', name: 'GMV', nameGap: 10, nameTextStyle: { color: CHART_COLORS.slate, fontSize: 10 }, axisLabel: { color: CHART_COLORS.slate, fontSize: 10, fontFamily: MONO_FONT, formatter: v => v >= 10000 ? (v / 10000) + '万' : v }, splitLine: { show: false } }
    ],
    series: [
      { name: '订单数(实际)', type: 'bar', data: orders, barMaxWidth: 20, itemStyle: { color: CHART_COLORS.primary, borderRadius: [2, 2, 0, 0] } },
      { name: 'GMV(实际)', type: 'line', yAxisIndex: 1, data: gmv, smooth: false, symbolSize: 5, lineStyle: { width: 2, color: CHART_COLORS.slateDark }, itemStyle: { color: CHART_COLORS.slateDark } },
      { name: '订单数(预测)', type: 'bar', data: fcOrders, barMaxWidth: 20, itemStyle: { color: CHART_COLORS.primaryMuted, borderRadius: [2, 2, 0, 0] } },
      { name: 'GMV(预测)', type: 'line', yAxisIndex: 1, data: fcGmv, smooth: false, symbolSize: 5, lineStyle: { width: 2, type: 'dashed', color: CHART_COLORS.slateMid }, itemStyle: { color: CHART_COLORS.slateMid } }
    ]
  }
})

const levelText = { danger: '严重', warn: '警告', info: '提示' }

/** 根据预警分类映射目标分析页路由 */
function alertTargetRoute(category) {
  const cat = String(category || '')
  if (/GMV|订单/i.test(cat)) return { view: 'business', query: { range: '30d', days: 30 } }
  if (/转化|支付/i.test(cat)) return { view: 'pay', query: { range: '30d', days: 30 } }
  if (/退款|渠道/i.test(cat)) return { view: 'channel', query: { range: '30d', days: 30 } }
  if (/沉默|商户/i.test(cat)) return { view: 'silent_merchants', query: { level: 'danger' } }
  if (/续订/i.test(cat)) return { view: 'subscription', query: {} }
  return null
}

/** 跳转到预警对应的分析页面 */
function jumpToAlert(alert) {
  const target = alertTargetRoute(alert?.category)
  if (!target) return
  navigateTo(target.view, target.query)
}

onMounted(loadAll)
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner">{{ error }}</div>
    <div v-if="notice" class="ok-banner">{{ notice }}</div>
    <div v-if="loading && !target" class="card" style="color:var(--text-muted)">加载中...</div>

    <template v-if="target">
      <div class="card">
        <div class="card-title">
          <Icon name="target" :size="16" />月度目标进度 · {{ target.month }}
          <span class="meta-right mono">时间进度 {{ pct(target.time_progress) }}（{{ target.elapsed_days }}/{{ target.days_in_month }} 天）</span>
        </div>
        <div class="two-col">
          <div v-for="it in targetItems" :key="it.key" class="sub-panel">
            <div class="kpi-top"><span class="kpi-label">{{ it.label }}</span></div>
            <div class="kpi-value">
              {{ it.key === 'gmv' ? '¥' + fmtMoney(it.actual) : fmtNum(it.actual) }}
            </div>
            <div class="kpi-caption">
              目标 <span class="mono">{{ it.key === 'gmv' ? '¥' + fmtMoney(it.target) : fmtNum(it.target) }}</span>
              · 完成 <b class="growth" :class="it.completion >= target.time_progress ? 'up' : 'down'">{{ pct(it.completion) }}</b>
            </div>
            <div class="kpi-caption mono" style="margin-top:2px">
              {{ it.has_target ? `缺口 ${it.key === 'gmv' ? '¥' + fmtMoney(Math.max(0, it.gap)) : fmtNum(Math.round(Math.max(0, it.gap)))} · 预计全月 ${it.key === 'gmv' ? '¥' + fmtMoney(it.projected) : fmtNum(Math.round(it.projected || 0))}` : '未设置目标' }}
            </div>
            <div class="target-track">
              <div
                class="target-fill"
                :style="{ width: Math.min(100, it.completion || 0) + '%', background: (it.completion || 0) >= target.time_progress ? 'var(--primary)' : 'var(--status-warn)' }"
              ></div>
              <div class="target-mark" :style="{ left: `clamp(0px, calc(${Math.min(100, Math.max(0, target.time_progress || 0))}% - 1px), calc(100% - 2px))` }" :title="`时间进度 ${target.time_progress}%`"></div>
            </div>
          </div>
        </div>

        <div v-if="isOps" class="target-edit">
          <input v-model="editMonth" class="ipt mono" placeholder="YYYY-MM（留空为本月）" />
          <input v-model="editOrders" class="ipt mono" type="number" min="0" placeholder="订单数目标" />
          <input v-model="editGmv" class="ipt mono" type="number" min="0" placeholder="GMV 目标（元）" />
          <button class="btn-primary" :disabled="saving" @click="saveTarget">{{ saving ? '保存中...' : '保存目标' }}</button>
          <span class="target-meta mono" v-if="target.gmv.updated_by">
            当前目标由 {{ target.gmv.updated_by }} 于 {{ target.gmv.updated_at || '' }} 设置
          </span>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <Icon name="alert" :size="16" />预警中心
          <span class="meta-right">GMV 波动 · 转化率 · 退款 · 沉默商户 · 续订率 · 目标进度（10 分钟刷新）</span>
        </div>
        <div v-if="!alerts.length" class="chart-empty" style="height:72px">当前无预警，各项指标正常。</div>
        <div v-else class="alert-list">
          <div v-for="(a, i) in alerts" :key="i" class="alert-item" :class="'lv-' + a.level">
            <span class="alert-level">{{ levelText[a.level] || a.level }}</span>
            <div class="alert-body">
              <b>{{ a.title }}</b>
              <span class="meta">{{ a.detail }}</span>
            </div>
            <div class="alert-meta-col">
              <span class="alert-cat">{{ a.category }}</span>
              <button v-if="alertTargetRoute(a.category)" class="alert-jump" type="button" @click="jumpToAlert(a)">查看详情 →</button>
            </div>
          </div>
        </div>
      </div>

      <div class="card chart-card" v-if="forecastOption">
        <div class="card-title">
          <Icon name="chart" :size="16" />销量预测（未来 {{ (forecast.forecast || []).length }} 个月）
          <span class="meta-right mono">{{ forecast.method }} · 订单同比 {{ forecast.yoy_orders_pct > 0 ? '+' : '' }}{{ forecast.yoy_orders_pct }}% · GMV 同比 {{ forecast.yoy_gmv_pct > 0 ? '+' : '' }}{{ forecast.yoy_gmv_pct }}%</span>
        </div>
        <EChart :option="forecastOption" height="300px" mobile-height="240px" name="目标预警-销量预测" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.target-track { position: relative; height: 6px; background: var(--border); border-radius: 3px; margin-top: 12px; }
.target-fill { height: 100%; border-radius: 3px; transition: width 0.3s; }
.target-mark { position: absolute; top: -3px; width: 2px; height: 12px; background: var(--text-main); border-radius: 1px; }
.target-edit { display: flex; gap: 10px; align-items: center; margin-top: 16px; flex-wrap: wrap; }
.target-meta { font-size: 12px; color: var(--text-muted); }
.ipt {
  height: 36px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 0 12px;
  font-size: 12px;
  width: 184px;
  max-width: 100%;
  color: var(--text-main);
  outline: none;
}
.ipt:focus { border-color: var(--primary); }
.alert-list { display: flex; flex-direction: column; gap: 8px; }
.alert-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 12px 14px;
  font-size: 12px;
}
.alert-item.lv-danger { border-color: var(--status-err-border); background: var(--status-err-bg); }
.alert-item.lv-warn { border-color: var(--status-warn-border); background: var(--status-warn-bg); }
.alert-item.lv-info { border-color: var(--primary-border); background: var(--primary-soft); }
.alert-level {
  flex: none;
  font-weight: 600;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: var(--radius-badge);
  background: var(--card-bg);
}
.lv-danger .alert-level { color: var(--status-err); }
.lv-warn .alert-level { color: var(--status-warn); }
.lv-info .alert-level { color: var(--primary); }
.alert-body { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.alert-body b { font-weight: 600; color: var(--text-main); }
.alert-cat { flex: none; color: var(--text-muted); font-size: 11px; }
.alert-meta-col { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex: none; }
.alert-jump { border: none; background: transparent; padding: 0; font-size: 11px; color: var(--primary); cursor: pointer; white-space: nowrap; }
.alert-jump:hover { text-decoration: underline; }
@media (max-width: 768px) {
  .target-edit { gap: 8px; }
  .target-edit .ipt { width: calc(50% - 4px); min-width: 120px; }
  .target-edit .ipt:first-child { width: 100%; }
  .target-edit .btn-primary { width: 100%; justify-content: center; }
  .alert-item { flex-wrap: wrap; }
  .alert-body { flex-basis: calc(100% - 60px); }
  .alert-meta-col { margin-left: auto; flex-direction: row; align-items: center; gap: 10px; }
}
@media (max-width: 420px) {
  .target-edit .ipt { width: 100%; min-width: 0; }
  .alert-body { flex-basis: 100%; }
}
</style>
