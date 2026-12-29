<script setup>
import { ref, computed, onUnmounted, nextTick } from 'vue'
import { useStore } from '../store'
import { registerEscHandler, createFocusTrap, lockBodyScroll } from '../composables/useScrollLock'
import Icon from './Icon.vue'

const { state, onPeriodChange, setCustomDate } = useStore()

const picker = ref(null) // 'start' | 'end' | null
const pickerPos = ref(null)
const popRef = ref(null)
const triggerRefs = { start: null, end: null }
let releaseEsc = null
let releaseTrap = null
let releasePickerScroll = null
const viewYear = ref(new Date().getFullYear())
const viewMonth = ref(new Date().getMonth())
const draft = ref('')
/** 是否展开自定义起止日期输入 */
const customExpanded = ref(false)
/** 当前是否处于自定义时间范围 */
const isCustomPeriod = computed(() => {
  const p = state.periods.find(x => x.label === state.selectedPeriod)
  return p ? p.start == null : state.selectedPeriod === '自定义时间范围'
})
/** 紧凑模式下展示的当前起止日期 */
const rangeSummary = computed(() => {
  const s = String(state.startDate || '').slice(0, 10)
  const e = String(state.endDate || '').slice(0, 10)
  return s && e ? `${s} ~ ${e}` : '未选择'
})
/** 切换周期下拉项：选自定义时展开起止日期，选预设时自动收起 */
function handlePeriodChange() {
  onPeriodChange(state.selectedPeriod)
  const p = state.periods.find(x => x.label === state.selectedPeriod)
  customExpanded.value = p ? p.start == null : state.selectedPeriod === '自定义时间范围'
  if (!customExpanded.value) closePicker()
}
/** 展开或收起自定义起止日期选择 */
function toggleCustom() {
  if (customExpanded.value) {
    customExpanded.value = false
    closePicker()
    return
  }
  const custom = state.periods.find(x => x.start == null)
  onPeriodChange(custom ? custom.label : '自定义时间范围')
  customExpanded.value = true
}

function parseLocalDate(val) {
  const s = String(val || '').slice(0, 10)
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!m) return new Date()
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

function fmtLocalDate(d) {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function setTriggerRef(key, el) {
  triggerRefs[key] = el || null
}

function updatePickerPos(which = picker.value) {
  if (!which || typeof window === 'undefined') return
  if (window.innerWidth <= 768) {
    if (!releasePickerScroll) releasePickerScroll = lockBodyScroll()
    pickerPos.value = null
    return
  }
  if (releasePickerScroll) {
    releasePickerScroll()
    releasePickerScroll = null
  }
  const btn = triggerRefs[which]
  if (!btn) return
  const rect = btn.getBoundingClientRect()
  const w = popRef.value?.offsetWidth || 296
  const h = popRef.value?.offsetHeight || 320
  let left = rect.left
  if (left + w > window.innerWidth - 8) left = window.innerWidth - w - 8
  left = Math.max(8, left)
  let top = rect.bottom + 6
  if (top + h > window.innerHeight - 8) top = Math.max(8, rect.top - h - 6)
  pickerPos.value = { top: Math.round(top), left: Math.round(left) }
}

let posRafId = 0
function schedulePickerUpdate() {
  if (typeof window === 'undefined' || posRafId) return
  posRafId = window.requestAnimationFrame(() => {
    posRafId = 0
    updatePickerPos()
  })
}

function bindPickerListeners() {
  if (typeof window === 'undefined') return
  window.addEventListener('resize', schedulePickerUpdate)
  window.addEventListener('scroll', schedulePickerUpdate, true)
}

function unbindPickerListeners() {
  if (typeof window === 'undefined') return
  window.removeEventListener('resize', schedulePickerUpdate)
  window.removeEventListener('scroll', schedulePickerUpdate, true)
  if (posRafId) {
    window.cancelAnimationFrame(posRafId)
    posRafId = 0
  }
}

/** 释放日期弹层的焦点陷阱与滚动锁（切换起止日期时可传入 keepScroll=true 避免滚动锁闪动） */
function releasePickerAids(keepScroll = false) {
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (!keepScroll && releasePickerScroll) { releasePickerScroll(); releasePickerScroll = null }
}

function openPicker(which, ev) {
  if (picker.value === which) {
    closePicker()
    return
  }
  const switching = Boolean(picker.value)
  const val = which === 'start' ? state.startDate : state.endDate
  const d = parseLocalDate(val)
  viewYear.value = d.getFullYear()
  viewMonth.value = d.getMonth()
  draft.value = fmtLocalDate(d)
  // 切换起止日期时复用既有滚动锁，避免 body.style.overflow 闪动一帧
  releasePickerAids(switching)
  pickerPos.value = null
  updatePickerPos(which)
  picker.value = which
  if (!releaseEsc) releaseEsc = registerEscHandler(() => closePicker())
  bindPickerListeners()
  releaseTrap = createFocusTrap(() => popRef.value)
  nextTick(() => {
    if (picker.value !== which) return
    updatePickerPos(which)
    const el = popRef.value?.querySelector('.day.selected')
      || popRef.value?.querySelector('.day:not(.empty)')
      || popRef.value?.querySelector('.date-pop-head button')
    if (el && typeof el.focus === 'function') {
      try { el.focus({ preventScroll: true }) } catch (_) { el.focus() }
    }
  })
}

function closePicker() {
  const which = picker.value
  picker.value = null
  pickerPos.value = null
  unbindPickerListeners()
  releasePickerAids()
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (which && typeof document !== 'undefined') {
    const btn = triggerRefs[which]
    if (btn && typeof btn.focus === 'function') btn.focus()
  }
}

onUnmounted(() => {
  unbindPickerListeners()
  releasePickerAids()
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
})

function shiftMonth(delta) {
  let m = viewMonth.value + delta
  let y = viewYear.value
  if (m < 0) { m = 11; y-- }
  if (m > 11) { m = 0; y++ }
  viewMonth.value = m
  viewYear.value = y
}

const weekdays = ['日', '一', '二', '三', '四', '五', '六']
const days = computed(() => {
  const first = new Date(viewYear.value, viewMonth.value, 1).getDay()
  const total = new Date(viewYear.value, viewMonth.value + 1, 0).getDate()
  const cells = []
  for (let i = 0; i < first; i++) cells.push(null)
  for (let d = 1; d <= total; d++) cells.push(d)
  return cells
})

function dayStr(d) {
  return `${viewYear.value}-${String(viewMonth.value + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

function pickDay(d) {
  if (!d) return
  draft.value = dayStr(d)
}

const DATE_MIN = '2020-01-01'
const DATE_MAX = '2035-12-31'

function isValidDraftDate(val) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(val || '')) return false
  if (val < DATE_MIN || val > DATE_MAX) return false
  const [y, m, d] = val.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  return dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d
}

function confirm() {
  if (!isValidDraftDate(draft.value)) return
  setCustomDate(picker.value, draft.value)
  closePicker()
}

function onGridKeydown(e) {
  const stepMap = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }
  const delta = stepMap[e.key]
  if (!delta) return
  e.preventDefault()
  const base = isValidDraftDate(draft.value) ? draft.value : dayStr(1)
  const [y, m, d] = base.split('-').map(Number)
  const next = new Date(y, m - 1, d + delta)
  const nextStr = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}-${String(next.getDate()).padStart(2, '0')}`
  if (nextStr < DATE_MIN || nextStr > DATE_MAX) return
  draft.value = nextStr
  viewYear.value = next.getFullYear()
  viewMonth.value = next.getMonth()
}

function isSelected(d) {
  if (!d) return false
  return dayStr(d) === draft.value
}
</script>

<template>
  <div class="card time-bar-card">
    <div class="time-bar-row">
      <div class="time-bar-label">
        <Icon name="calendar" :size="15" />
        <span>时间范围</span>
      </div>
      <select
        class="time-period-select"
        v-model="state.selectedPeriod"
        aria-label="快捷周期"
        @change="handlePeriodChange"
      >
        <option v-for="p in state.periods" :key="p.label" :value="p.label">{{ p.label }}</option>
      </select>
      <Transition name="fade" mode="out-in">
        <span v-if="!customExpanded" key="summary" class="time-range-summary mono">{{ rangeSummary }}</span>
        <div v-else key="custom" class="time-custom-fields">
          <template
            v-for="(field, fi) in [{ key: 'start', label: '开始', title: '选择开始日期', value: state.startDate }, { key: 'end', label: '结束', title: '选择结束日期', value: state.endDate }]"
            :key="field.key"
          >
            <div class="time-custom-field">
              <span class="time-custom-prefix">{{ field.label }}</span>
              <div class="readonly-group">
                <input :value="field.value" :aria-label="`${field.label}日期`" readonly />
                <button :ref="el => setTriggerRef(field.key, el)" class="icon-btn" type="button" :title="field.title" @click="openPicker(field.key, $event)">
                  <Icon name="calendar" :size="15" />
                </button>
              </div>
            </div>
            <span v-if="fi === 0" class="time-bar-sep">至</span>
          </template>
        </div>
      </Transition>
      <button
        class="btn-mini time-custom-toggle"
        type="button"
        :aria-expanded="customExpanded"
        @click="toggleCustom"
      >
        {{ customExpanded ? '收起' : (isCustomPeriod ? '调整日期' : '自定义日期') }}
      </button>
    </div>
  </div>

  <Teleport to="body">
    <Transition name="fade">
      <div v-if="picker" class="date-pop-mask" @click="closePicker" @wheel.prevent.stop @touchmove.prevent.stop></div>
    </Transition>
    <Transition name="pop-scale">
      <div
        v-if="picker"
        ref="popRef"
        class="date-pop"
        role="dialog"
        aria-modal="true"
        :aria-label="picker === 'start' ? '选择开始日期' : '选择结束日期'"
        :style="pickerPos ? { position: 'fixed', top: pickerPos.top + 'px', left: pickerPos.left + 'px' } : null"
      >
        <div class="date-pop-head">
          <button type="button" aria-label="上个月" @click="shiftMonth(-1)">‹</button>
          <b>{{ viewYear }} 年 {{ viewMonth + 1 }} 月</b>
          <button type="button" aria-label="下个月" @click="shiftMonth(1)">›</button>
        </div>
        <div class="date-grid" role="grid" :aria-label="`${viewYear}年${viewMonth + 1}月日历`" @keydown="onGridKeydown">
          <div v-for="(w,i) in weekdays" :key="'w'+i" class="dow">{{ w }}</div>
          <template v-for="(d,i) in days" :key="i">
            <span v-if="d === null" class="day empty" aria-hidden="true"></span>
            <button v-else type="button" class="day" :class="{ selected: isSelected(d) }" :aria-pressed="isSelected(d)" @click="pickDay(d)">{{ d }}</button>
          </template>
        </div>
        <div class="date-pop-foot">
          <input v-model="draft" type="date" aria-label="输入日期" :min="DATE_MIN" :max="DATE_MAX" />
          <button type="button" class="btn-mini" @click="closePicker">取消</button>
          <button type="button" class="btn-mini primary" :disabled="!isValidDraftDate(draft)" @click="confirm">确定</button>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
