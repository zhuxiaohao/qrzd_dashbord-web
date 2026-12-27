<script setup>
import { ref, computed, onUnmounted } from 'vue'
import { useStore } from '../store'
import { registerEscHandler } from '../composables/useScrollLock'
import Icon from './Icon.vue'

const { state, onPeriodChange, setCustomDate } = useStore()

const picker = ref(null) // 'start' | 'end' | null
const pickerAlignEnd = ref(false)
let releaseEsc = null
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

function openPicker(which, ev) {
  if (picker.value === which) {
    closePicker()
    return
  }
  picker.value = which
  const rect = ev?.currentTarget?.getBoundingClientRect?.()
  pickerAlignEnd.value = which === 'end' || (rect ? (window.innerWidth - rect.left < 312) : false)
  if (!releaseEsc) releaseEsc = registerEscHandler(() => closePicker())
  const val = which === 'start' ? state.startDate : state.endDate
  const d = parseLocalDate(val)
  viewYear.value = d.getFullYear()
  viewMonth.value = d.getMonth()
  draft.value = fmtLocalDate(d)
}

function closePicker() {
  picker.value = null
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
}

onUnmounted(() => {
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

function confirm() {
  if (!draft.value) return
  setCustomDate(picker.value, draft.value)
  closePicker()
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
      <span v-if="!customExpanded" class="time-range-summary mono">{{ rangeSummary }}</span>
      <div v-if="picker" class="date-pop-mask" @click="closePicker"></div>
      <div v-if="customExpanded" class="time-custom-fields">
        <template
          v-for="(field, fi) in [{ key: 'start', label: '开始', title: '选择开始日期', value: state.startDate }, { key: 'end', label: '结束', title: '选择结束日期', value: state.endDate }]"
          :key="field.key"
        >
          <div class="time-custom-field">
            <span class="time-custom-prefix">{{ field.label }}</span>
            <div class="readonly-group">
              <input :value="field.value" readonly />
              <button class="icon-btn" type="button" :title="field.title" @click="openPicker(field.key, $event)">
                <Icon name="calendar" :size="15" />
              </button>
            </div>
            <div v-if="picker === field.key" class="date-pop" :class="{ 'date-pop-end': pickerAlignEnd }">
              <div class="date-pop-head">
                <button type="button" aria-label="上个月" @click="shiftMonth(-1)">‹</button>
                <b>{{ viewYear }} 年 {{ viewMonth + 1 }} 月</b>
                <button type="button" aria-label="下个月" @click="shiftMonth(1)">›</button>
              </div>
              <div class="date-grid" role="grid" :aria-label="`${viewYear}年${viewMonth + 1}月日历`">
                <div v-for="(w,i) in weekdays" :key="'w'+i" class="dow">{{ w }}</div>
                <template v-for="(d,i) in days" :key="i">
                  <span v-if="d === null" class="day empty" aria-hidden="true"></span>
                  <button v-else type="button" class="day" :class="{ selected: isSelected(d) }" :aria-pressed="isSelected(d)" @click="pickDay(d)">{{ d }}</button>
                </template>
              </div>
              <div class="date-pop-foot">
                <input v-model="draft" type="date" min="2020-01-01" max="2035-12-31" />
                <button type="button" class="btn-mini" @click="closePicker">取消</button>
                <button type="button" class="btn-mini primary" @click="confirm">确定</button>
              </div>
            </div>
          </div>
          <span v-if="fi === 0" class="time-bar-sep">至</span>
        </template>
      </div>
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
</template>
