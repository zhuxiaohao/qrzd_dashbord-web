<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRouteState } from '../composables/useRouteState'
import { parseLocalDate, isValidDateStr } from '../utils/format'
import { showToast } from '../store'
import Icon from './Icon.vue'

const { routeView, routeQuery, patchQuery } = useRouteState()
const ownerView = routeView.value
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const DATE_MIN = '2020-01-01'
const DATE_MAX = '2035-12-31'
const PRESET_DAYS = { today: 1, '7d': 7, '30d': 30, '90d': 90, '365d': 365 }

const props = defineProps({
  initialDays: { type: Number, default: 90 },
  initialKey: { type: String, default: '90d' },
  loading: { type: Boolean, default: false },
  dataAsOf: { type: String, default: '' }
})
const freshnessText = computed(() => {
  const s = String(props.dataAsOf || '').trim()
  if (!s) return ''
  return s.length >= 16 ? `宽表截至 ${s.slice(5, 16)}` : `宽表截至 ${s.slice(0, 10)}`
})
const emit = defineEmits(['change', 'refresh'])

const presets = [
  { key: 'today', label: '今日' },
  { key: '7d', label: '7天' },
  { key: '30d', label: '30天' },
  { key: '90d', label: '90天' },
  { key: '365d', label: '近1年' },
  { key: 'quarter', label: '本季' },
  { key: 'semester', label: '本学期' },
  { key: 'custom', label: '自定义' }
]

const active = ref(props.initialKey)
const prevActive = ref(props.initialKey)
const days = ref(props.initialDays)
const showCustom = ref(false)
const customStart = ref('')
const customEnd = ref('')
const customRange = ref(null)
const customError = ref('')

function pad(n) { return String(n).padStart(2, '0') }
function fmtDate(d) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
function today() {
  const t = new Date()
  return new Date(t.getFullYear(), t.getMonth(), t.getDate())
}
function addDays(d, n) { return new Date(d.getTime() + n * 86400000) }
function diffDays(s, e) { return Math.round((e.getTime() - s.getTime()) / 86400000) + 1 }

function quarterDays() {
  const t = today()
  const q = Math.floor(t.getMonth() / 3)
  const s = new Date(t.getFullYear(), q * 3, 1)
  return diffDays(s, t)
}
function semesterDays() {
  // 自然学期：春季 2-7 月；秋季 8 月-次年 1 月
  const t = today()
  const m = t.getMonth() + 1
  const y = t.getFullYear()
  let s
  if (m >= 2 && m <= 7) s = new Date(y, 1, 1)
  else if (m === 1) s = new Date(y - 1, 7, 1)
  else s = new Date(y, 7, 1)
  return diffDays(s, t)
}

const rangeText = computed(() => {
  if (active.value === 'custom' && customRange.value) {
    const s = parseLocalDate(customRange.value.start)
    const e = parseLocalDate(customRange.value.end)
    return `${customRange.value.start} ~ ${customRange.value.end}（共 ${diffDays(s, e)} 天）`
  }
  const e = today()
  const s = addDays(e, -(days.value - 1))
  return `${fmtDate(s)} ~ ${fmtDate(e)}（共 ${days.value} 天）`
})

function choose(key) {
  if (key === 'custom') {
    if (!showCustom.value) {
      prevActive.value = active.value
      active.value = 'custom'
      showCustom.value = true
    } else {
      cancelCustom()
    }
    return
  }
  showCustom.value = false
  customRange.value = null
  customError.value = ''
  active.value = key
  prevActive.value = key
  let d = 90
  if (key === 'today') d = 1
  else if (key === '7d') d = 7
  else if (key === '30d') d = 30
  else if (key === '90d') d = 90
  else if (key === '365d') d = 365
  else if (key === 'quarter') d = quarterDays()
  else if (key === 'semester') d = semesterDays()
  days.value = Math.max(1, Math.min(1095, d))
  patchQuery({ range: key, days: days.value, start: null, end: null }, { replace: true })
  emit('change', { days: days.value, start: null, end: null })
}

function cancelCustom() {
  showCustom.value = false
  customError.value = ''
  if (customRange.value) {
    customStart.value = customRange.value.start
    customEnd.value = customRange.value.end
  } else {
    active.value = prevActive.value
    const t = today()
    customEnd.value = fmtDate(t)
    customStart.value = fmtDate(addDays(t, -29))
  }
}

function applyCustom() {
  customError.value = ''
  if (!customStart.value || !customEnd.value) {
    customError.value = '请选择开始与结束日期'
    return
  }
  if (!isValidDateStr(customStart.value) || !isValidDateStr(customEnd.value)) {
    customError.value = '请输入有效的日历日期（YYYY-MM-DD）'
    return
  }
  let s = customStart.value
  let e = customEnd.value
  if (s > e) {
    const tmp = s
    s = e
    e = tmp
    customStart.value = s
    customEnd.value = e
    showToast('已自动交换开始与结束日期', 'info')
  }
  if (s < DATE_MIN || e > DATE_MAX) {
    customError.value = `日期范围须在 ${DATE_MIN} 至 ${DATE_MAX} 之间`
    return
  }
  const d = diffDays(parseLocalDate(s), parseLocalDate(e))
  if (d > 1095) {
    customError.value = '自定义范围最多支持 1095 天（3 年），请缩短区间'
    return
  }
  customRange.value = { start: s, end: e }
  days.value = d
  active.value = 'custom'
  prevActive.value = 'custom'
  showCustom.value = false
  patchQuery({ range: 'custom', days: d, start: s, end: e }, { replace: true })
  emit('change', { days: d, start: s, end: e })
}

function syncFromQuery(q = routeQuery.value) {
  const query = q || {}
  if (DATE_RE.test(query.start || '') && DATE_RE.test(query.end || '') &&
      isValidDateStr(query.start) && isValidDateStr(query.end)) {
    let s = query.start
    let e = query.end
    if (s > e) { const tmp = s; s = e; e = tmp }
    const d = diffDays(parseLocalDate(s), parseLocalDate(e))
    if (s >= DATE_MIN && e <= DATE_MAX && d >= 1 && d <= 1095) {
      active.value = 'custom'
      prevActive.value = 'custom'
      days.value = d
      customStart.value = s
      customEnd.value = e
      customRange.value = { start: s, end: e }
      showCustom.value = false
      return
    }
  }
  const presetKey = query.range && presets.some(p => p.key === query.range && p.key !== 'custom') ? query.range : ''
  const qDays = Number(query.days)
  if (presetKey) {
    active.value = presetKey
    prevActive.value = presetKey
    customRange.value = null
    showCustom.value = false
    if (PRESET_DAYS[presetKey]) days.value = PRESET_DAYS[presetKey]
    else if (presetKey === 'quarter') days.value = quarterDays()
    else if (presetKey === 'semester') days.value = semesterDays()
  } else if (Number.isFinite(qDays) && qDays >= 1 && qDays <= 1095) {
    const rounded = Math.round(qDays)
    days.value = rounded
    customRange.value = null
    showCustom.value = false
    const matched = Object.entries(PRESET_DAYS).find(([, v]) => v === rounded)
    active.value = matched ? matched[0] : (rounded === quarterDays() ? 'quarter' : (rounded === semesterDays() ? 'semester' : ''))
    prevActive.value = active.value
  } else {
    active.value = props.initialKey
    prevActive.value = props.initialKey
    days.value = props.initialDays
    customRange.value = null
    showCustom.value = false
  }
}

onMounted(() => {
  const t = today()
  customEnd.value = fmtDate(t)
  customStart.value = fmtDate(addDays(t, -29))
  syncFromQuery(routeQuery.value)
})
watch(routeQuery, (q) => {
  if (routeView.value !== ownerView) return
  syncFromQuery(q)
}, { deep: true })
</script>

<template>
  <div class="card range-bar">
    <div class="range-left">
      <span class="rl">统计周期</span>
      <div class="seg-track" role="group" aria-label="统计周期预设">
        <button
          v-for="p in presets"
          :key="p.key"
          type="button"
          class="seg-btn"
          :class="{ active: active === p.key }"
          :aria-pressed="active === p.key"
          @click="choose(p.key)"
        >{{ p.label }}</button>
      </div>
    </div>
    <div class="range-meta">
      <span class="range-period">{{ rangeText }}</span>
      <span v-if="freshnessText" class="freshness-pill mono" :title="`底层宽表数据截至 ${dataAsOf}`">{{ freshnessText }}</span>
    </div>
    <div class="range-actions">
      <button class="btn-outline" type="button" title="刷新当前数据" :disabled="loading" @click="emit('refresh')">
        <Icon name="refresh" :size="13" :class="{ 'spin-icon': loading }" />刷新
      </button>
      <slot name="actions" />
    </div>
  </div>

  <div class="range-custom-collapse" :class="{ open: showCustom }" :aria-hidden="!showCustom" :inert="!showCustom || undefined">
    <div class="range-custom-collapse-inner">
      <div class="card range-custom-bar">
        <span class="rl">自定义范围</span>
        <input type="date" v-model="customStart" aria-label="开始日期" min="2020-01-01" max="2035-12-31" />
        <span class="range-sep">至</span>
        <input type="date" v-model="customEnd" aria-label="结束日期" min="2020-01-01" max="2035-12-31" />
        <button class="btn-mini primary" type="button" @click="applyCustom">应用</button>
        <button class="btn-mini" type="button" @click="cancelCustom">取消</button>
        <div v-if="customError" class="range-custom-error" role="alert">{{ customError }}</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.range-custom-collapse {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  margin-top: calc(var(--gap-md, 16px) * -1);
  pointer-events: none;
  transition: grid-template-rows 220ms var(--ease-out-expo), opacity 180ms var(--ease-out-expo);
}
.range-custom-collapse.open {
  grid-template-rows: 1fr;
  opacity: 1;
  pointer-events: auto;
}
.range-custom-collapse-inner {
  min-height: 0;
  overflow: hidden;
}
.range-custom-collapse-inner > .range-custom-bar {
  margin-top: 8px;
}
.range-sep { color: var(--text-muted); font-size: 12px; }
.freshness-pill {
  font-size: 11px;
  color: var(--text-muted);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  padding: 2px 8px;
  white-space: nowrap;
}
.range-custom-error {
  flex-basis: 100%;
  color: var(--status-err-text);
  background: var(--status-err-bg);
  border: 1px solid var(--status-err-border);
  border-radius: var(--radius-control);
  padding: 6px 10px;
  font-size: 12px;
}
</style>
