<script setup>
import { ref, computed, onMounted } from 'vue'

const props = defineProps({
  initialDays: { type: Number, default: 90 },
  initialKey: { type: String, default: '90d' }
})
const emit = defineEmits(['change'])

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
  emit('change', { days: d, start: s, end: e })
}

onMounted(() => {
  const t = today()
  customEnd.value = fmtDate(t)
  customStart.value = fmtDate(addDays(t, -29))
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
