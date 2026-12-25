<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouteState } from '../composables/useRouteState'
import Icon from './Icon.vue'

const { routeQuery, patchQuery } = useRouteState()
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const PRESET_DAYS = { today: 1, '7d': 7, '30d': 30, '90d': 90, '365d': 365 }

const props = defineProps({
  initialDays: { type: Number, default: 90 },
  initialKey: { type: String, default: '90d' }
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
const days = ref(props.initialDays)
const showCustom = ref(false)
const customStart = ref('')
const customEnd = ref('')
const customRange = ref(null)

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
    const s = new Date(customRange.value.start)
    const e = new Date(customRange.value.end)
    return `统计周期：${customRange.value.start} ~ ${customRange.value.end}（共 ${diffDays(s, e)} 天）`
  }
  const e = today()
  const s = addDays(e, -(days.value - 1))
  return `统计周期：${fmtDate(s)} ~ ${fmtDate(e)}（共 ${days.value} 天）`
})

function choose(key) {
  if (key === 'custom') {
    active.value = 'custom'
    showCustom.value = !showCustom.value
    return
  }
  showCustom.value = false
  customRange.value = null
  active.value = key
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

function applyCustom() {
  if (!customStart.value || !customEnd.value) return
  let s = customStart.value
  let e = customEnd.value
  if (s > e) { const tmp = s; s = e; e = tmp }
  const d = diffDays(new Date(s), new Date(e))
  if (d < 1) return
  if (d > 1095) return
  customRange.value = { start: s, end: e }
  days.value = d
  active.value = 'custom'
  showCustom.value = false
  patchQuery({ range: 'custom', days: d, start: s, end: e }, { replace: true })
  emit('change', { days: d, start: s, end: e })
}

onMounted(() => {
  const t = today()
  customEnd.value = fmtDate(t)
  customStart.value = fmtDate(addDays(t, -29))
  const q = routeQuery.value || {}
  if (DATE_RE.test(q.start || '') && DATE_RE.test(q.end || '')) {
    let s = q.start
    let e = q.end
    if (s > e) { const tmp = s; s = e; e = tmp }
    const d = diffDays(new Date(s), new Date(e))
    if (d >= 1 && d <= 1095) {
      active.value = 'custom'
      days.value = d
      customStart.value = s
      customEnd.value = e
      customRange.value = { start: s, end: e }
      return
    }
  }
  const presetKey = q.range && presets.some(p => p.key === q.range && p.key !== 'custom') ? q.range : ''
  const qDays = Number(q.days)
  if (presetKey) {
    active.value = presetKey
    if (PRESET_DAYS[presetKey]) days.value = PRESET_DAYS[presetKey]
    else if (presetKey === 'quarter') days.value = quarterDays()
    else if (presetKey === 'semester') days.value = semesterDays()
  } else if (Number.isFinite(qDays) && qDays >= 1 && qDays <= 1095) {
    const rounded = Math.round(qDays)
    days.value = rounded
    const matched = Object.entries(PRESET_DAYS).find(([, v]) => v === rounded)
    active.value = matched ? matched[0] : (rounded === quarterDays() ? 'quarter' : (rounded === semesterDays() ? 'semester' : ''))
  }
})
</script>

<template>
  <div class="card range-bar">
    <span class="rl">统计周期</span>
    <div class="range-chips">
      <button
        v-for="p in presets"
        :key="p.key"
        class="chip"
        :class="{ active: active === p.key }"
        @click="choose(p.key)"
      >{{ p.label }}</button>
    </div>
    <span class="range-period">{{ rangeText }}</span>
    <div class="range-actions">
      <button class="btn-outline" type="button" title="刷新当前数据" @click="emit('refresh')">
        <Icon name="refresh" :size="13" />刷新
      </button>
      <slot name="actions" />
    </div>
  </div>

  <div v-if="showCustom" class="card range-custom-bar">
    <span class="rl">自定义范围</span>
    <input type="date" v-model="customStart" min="2020-01-01" max="2035-12-31" />
    <span style="color:var(--text-muted);font-size:12px">至</span>
    <input type="date" v-model="customEnd" min="2020-01-01" max="2035-12-31" />
    <button class="btn-mini primary" @click="applyCustom">应用</button>
    <button class="btn-mini" @click="showCustom = false">取消</button>
  </div>
</template>
