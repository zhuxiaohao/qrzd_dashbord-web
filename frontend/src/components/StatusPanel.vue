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
      style="display: block"
      role="progressbar"
      :aria-label="state.statusText"
      :aria-valuenow="state.running && state.indeterminate ? undefined : Math.round(Math.min(100, Math.max(0, state.progress * 100)))"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <span
        class="progress-fill"
        style="display: block"
        :class="{ indeterminate: state.indeterminate && state.running }"
        :style="{ transform: 'scaleX(' + Math.max(0, Math.min(1, Number(state.progress || 0))) + ')' }"
      ></span>
    </span>
    <span v-if="open || state.running" class="status-pct">
      {{ state.running && state.indeterminate ? '处理中' : Math.round(Math.min(100, Math.max(0, state.progress * 100))) + '%' }}
    </span>
    <span v-if="!open && logCount > 0" class="status-log-badge mono">{{ logCount }} 条日志</span>
    <span class="status-toggle-cue">
      {{ open ? '收起' : '进度与日志' }}
      <Icon name="chevron" :size="13" :class="{ rotated: open }" />
    </span>
  </button>
  <div v-else class="card status-card">
    <Icon :name="iconName" :size="18" :class="'status-' + statusClass" class="status-icon" />
    <div class="status-text" :class="'status-' + statusClass">{{ state.statusText }}</div>
    <div
      class="progress-track"
      role="progressbar"
      :aria-label="state.statusText"
      :aria-valuenow="state.running && state.indeterminate ? undefined : Math.round(Math.min(100, Math.max(0, state.progress * 100)))"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        class="progress-fill"
        :class="{ indeterminate: state.indeterminate && state.running }"
        :style="{ transform: 'scaleX(' + Math.max(0, Math.min(1, Number(state.progress || 0))) + ')' }"
      ></div>
    </div>
    <span class="status-pct">
      {{ state.running && state.indeterminate ? '处理中' : Math.round(Math.min(100, Math.max(0, state.progress * 100))) + '%' }}
    </span>
  </div>
</template>
