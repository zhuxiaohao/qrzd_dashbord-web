<script setup>
import { computed } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, statusClass } = useStore()

const iconName = computed(() => {
  if (state.running) return 'clock'
  if (state.lastSuccess === true) return 'check'
  if (state.lastSuccess === false) return 'close'
  return 'info'
})
</script>

<template>
  <div class="card status-card">
    <Icon :name="iconName" :size="18" :class="'status-' + statusClass" class="status-icon" />
    <div class="status-text" :class="'status-' + statusClass">{{ state.statusText }}</div>
    <div class="progress-track">
      <div
        class="progress-fill"
        :class="{ indeterminate: state.indeterminate && state.running }"
        :style="{ width: (state.progress * 100) + '%' }"
      ></div>
    </div>
    <span class="status-pct">
      {{ state.running && state.indeterminate ? '处理中' : Math.round(state.progress * 100) + '%' }}
    </span>
  </div>
</template>
