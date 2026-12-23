<script setup>
import { ref, computed } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, onPeriodChange, setCustomDate } = useStore()

const picker = ref(null) // 'start' | 'end' | null
const viewYear = ref(new Date().getFullYear())
const viewMonth = ref(new Date().getMonth())
const draft = ref('')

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
  <div class="card">
    <div class="card-title">
      <Icon name="calendar" :size="16" />
      申报与对账时间范围
      <span class="meta">支持快捷周期或点击日历图标调整日期</span>
    </div>
    <div class="time-row">
      <div class="field field-period">
        <label>快捷周期</label>
        <select v-model="state.selectedPeriod" @change="onPeriodChange(state.selectedPeriod)">
          <option v-for="p in state.periods" :key="p.label" :value="p.label">{{ p.label }}</option>
        </select>
      </div>
      <div class="field" style="position:relative">
        <label>开始时间</label>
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
      <div class="time-to">至</div>
      <div class="field" style="position:relative">
        <label>结束时间</label>
        <div class="readonly-group">
          <input :value="state.endDate" readonly />
          <button class="icon-btn" type="button" title="选择结束日期" @click="openPicker('end')">
            <Icon name="calendar" :size="15" />
          </button>
        </div>
        <div v-if="picker === 'end'" class="date-pop">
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
  </div>
</template>
