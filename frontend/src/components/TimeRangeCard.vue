<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, onPeriodChange, setCustomDate } = useStore()

const picker = ref(null) // 'start' | 'end' | null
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

function openPicker(which) {
  if (picker.value === which) {
    picker.value = null
    return
  }
  picker.value = which
  const val = which === 'start' ? state.startDate : state.endDate
  const d = parseLocalDate(val)
  viewYear.value = d.getFullYear()
  viewMonth.value = d.getMonth()
  draft.value = fmtLocalDate(d)
}

function closePicker() { picker.value = null }

function onPickerKeydown(e) {
  if (e.key === 'Escape' && picker.value) closePicker()
}
onMounted(() => window.addEventListener('keydown', onPickerKeydown))
onUnmounted(() => window.removeEventListener('keydown', onPickerKeydown))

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
        <div class="time-custom-field">
          <span class="time-custom-prefix">开始</span>
          <div class="readonly-group">
            <input :value="state.startDate" readonly />
            <button class="icon-btn" type="button" title="选择开始日期" @click="openPicker('start')">
              <Icon name="calendar" :size="15" />
            </button>
          </div>
          <div v-if="picker === 'start'" class="date-pop">
            <div class="date-pop-head">
              <button type="button" @click="shiftMonth(-1)">‹</button>
              <b>{{ viewYear }} 年 {{ viewMonth + 1 }} 月</b>
              <button type="button" @click="shiftMonth(1)">›</button>
            </div>
            <div class="date-grid">
              <div v-for="(w,i) in weekdays" :key="'w'+i" class="dow">{{ w }}</div>
              <template v-for="(d,i) in days" :key="i">
                <div v-if="d === null" class="day empty"></div>
                <div v-else class="day" :class="{ selected: isSelected(d) }" @click="pickDay(d)">{{ d }}</div>
              </template>
            </div>
            <div class="date-pop-foot">
              <input v-model="draft" type="date" min="2020-01-01" max="2035-12-31" />
              <button type="button" class="btn-mini" @click="closePicker">取消</button>
              <button type="button" class="btn-mini primary" @click="confirm">确定</button>
            </div>
          </div>
        </div>
        <span class="time-bar-sep">至</span>
        <div class="time-custom-field">
          <span class="time-custom-prefix">结束</span>
          <div class="readonly-group">
            <input :value="state.endDate" readonly />
            <button class="icon-btn" type="button" title="选择结束日期" @click="openPicker('end')">
              <Icon name="calendar" :size="15" />
            </button>
          </div>
          <div v-if="picker === 'end'" class="date-pop date-pop-end">
            <div class="date-pop-head">
              <button type="button" @click="shiftMonth(-1)">‹</button>
              <b>{{ viewYear }} 年 {{ viewMonth + 1 }} 月</b>
              <button type="button" @click="shiftMonth(1)">›</button>
            </div>
            <div class="date-grid">
              <div v-for="(w,i) in weekdays" :key="'w'+i" class="dow">{{ w }}</div>
              <template v-for="(d,i) in days" :key="i">
                <div v-if="d === null" class="day empty"></div>
                <div v-else class="day" :class="{ selected: isSelected(d) }" @click="pickDay(d)">{{ d }}</div>
              </template>
            </div>
            <div class="date-pop-foot">
              <input v-model="draft" type="date" min="2020-01-01" max="2035-12-31" />
              <button type="button" class="btn-mini" @click="closePicker">取消</button>
              <button type="button" class="btn-mini primary" @click="confirm">确定</button>
            </div>
          </div>
        </div>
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
