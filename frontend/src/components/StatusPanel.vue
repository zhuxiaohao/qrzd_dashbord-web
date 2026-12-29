<script setup>
import { computed } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

/** 组件属性：是否内嵌于左栏、当前展开态与日志条数 */
const props = defineProps({
  embedded: { type: Boolean, default: false },
  open: { type: Boolean, default: true },
  logCount: { type: Number, default: 0 }
})
/** 切换进度与日志展开态事件 */
const emit = defineEmits(['toggle'])

const { state, statusClass } = useStore()

const progressPct = computed(() => {
  const n = Number(state.progress)
  return Number.isFinite(n) ? Math.round(Math.min(100, Math.max(0, n * 100))) : 0
})
const progressScale = computed(() => {
  const n = Number(state.progress)
  return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : 0
})
const isIndeterminate = computed(() => Boolean(state.indeterminate && state.running))
const isShimmering = computed(() => Boolean(state.running && !state.indeterminate && progressPct.value >= 5))

const iconName = computed(() => {
  if (state.running) return 'clock'
  if (state.lastSuccess === true) return 'check'
  if (state.lastSuccess === false) return 'close'
  return 'info'
})
</script>

<template>
  <button
    v-if="embedded"
    type="button"
    class="status-bar-trigger"
    :aria-expanded="open"
    @click="emit('toggle')"
  >
    <Icon :name="iconName" :size="16" :class="'status-' + statusClass" class="status-icon" />
    <span class="status-text" :class="'status-' + statusClass" :title="state.statusText">{{ state.statusText }}</span>
    <span
      v-if="open || state.running"
      class="progress-track"
      role="progressbar"
      :aria-label="state.statusText"
      :aria-valuenow="isIndeterminate ? undefined : progressPct"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <span
        class="progress-fill"
        :class="{ indeterminate: isIndeterminate }"
        :style="isIndeterminate ? undefined : { transform: 'scaleX(' + progressScale + ')' }"
      ></span>
      <span
        v-if="isShimmering"
        class="progress-shimmer-layer"
        :style="{ clipPath: 'inset(0 ' + Math.max(0, 100 - progressScale * 100).toFixed(2) + '% 0 0 round var(--radius-pill))' }"
        aria-hidden="true"
      ></span>
    </span>
    <span v-if="open || state.running" class="status-pct">
      {{ isIndeterminate ? '处理中' : progressPct + '%' }}
    </span>
    <span v-if="!open && logCount > 0" class="status-log-badge mono">{{ logCount }} 条日志</span>
    <span class="status-toggle-cue">
      {{ open ? '收起' : '进度与日志' }}
      <Icon name="chevron" :size="13" :class="{ rotated: open }" />
    </span>
  </button>
  <div v-else class="card status-card">
    <Icon :name="iconName" :size="18" :class="'status-' + statusClass" class="status-icon" />
    <div class="status-text" :class="'status-' + statusClass" :title="state.statusText">{{ state.statusText }}</div>
    <div
      class="progress-track"
      role="progressbar"
      :aria-label="state.statusText"
      :aria-valuenow="isIndeterminate ? undefined : progressPct"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        class="progress-fill"
        :class="{ indeterminate: isIndeterminate }"
        :style="isIndeterminate ? undefined : { transform: 'scaleX(' + progressScale + ')' }"
      ></div>
      <div
        v-if="isShimmering"
        class="progress-shimmer-layer"
        :style="{ clipPath: 'inset(0 ' + Math.max(0, 100 - progressScale * 100).toFixed(2) + '% 0 0 round var(--radius-pill))' }"
        aria-hidden="true"
      ></div>
    </div>
    <span class="status-pct">
      {{ isIndeterminate ? '处理中' : progressPct + '%' }}
    </span>
  </div>
</template>
