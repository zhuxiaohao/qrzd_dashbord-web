<script setup>
import { computed } from 'vue'

const props = defineProps({
  preset: {
    type: String,
    default: 'kpi'
  },
  count: { type: Number, default: 0 },
  height: { type: String, default: '260px' }
})

const kpiCount = computed(() => props.count || 4)
const tableRows = computed(() => props.count || 6)
const chartHeight = computed(() => props.height || '260px')
</script>

<template>
  <div class="sk-root" aria-hidden="true">
    <div v-if="preset === 'kpi'" class="kpi-grid sk-kpi-grid" :class="{ six: kpiCount === 6 }">
      <div v-for="i in kpiCount" :key="i" class="kpi-card kpi-skeleton">
        <div class="skeleton-shimmer sk-line sk-label"></div>
        <div class="skeleton-shimmer sk-line sk-value"></div>
        <div class="skeleton-shimmer sk-line sk-foot"></div>
      </div>
    </div>

    <div v-else-if="preset === 'charts2'" class="chart-grid-2">
      <div v-for="i in 2" :key="i" class="card sk-card">
        <div class="skeleton-shimmer sk-line sk-head"></div>
        <div class="skeleton-shimmer sk-chart" :style="{ height: chartHeight }"></div>
      </div>
    </div>

    <div v-else-if="preset === 'charts8_4'" class="bento-grid">
      <div class="card sk-card span-8">
        <div class="skeleton-shimmer sk-line sk-head"></div>
        <div class="skeleton-shimmer sk-chart" :style="{ height: chartHeight }"></div>
      </div>
      <div class="card sk-card span-4">
        <div class="skeleton-shimmer sk-line sk-head"></div>
        <div class="skeleton-shimmer sk-chart" :style="{ height: chartHeight }"></div>
      </div>
    </div>

    <div v-else-if="preset === 'table'" class="card sk-card">
      <div class="skeleton-shimmer sk-line sk-head"></div>
      <div v-for="i in tableRows" :key="i" class="sk-table-row">
        <div class="skeleton-shimmer sk-line sk-cell-wide"></div>
        <div class="skeleton-shimmer sk-line sk-cell"></div>
        <div class="skeleton-shimmer sk-line sk-cell"></div>
        <div class="skeleton-shimmer sk-line sk-cell-narrow"></div>
      </div>
    </div>

    <div v-else-if="preset === 'lines'" class="card sk-card">
      <div class="skeleton-shimmer sk-line sk-head"></div>
      <div v-for="i in tableRows" :key="i" class="skeleton-shimmer sk-line sk-row-line"></div>
    </div>

    <div v-else class="card sk-card">
      <div class="skeleton-shimmer sk-line sk-head"></div>
      <div class="skeleton-shimmer sk-chart" :style="{ height: chartHeight }"></div>
    </div>
  </div>
</template>

<style scoped>
.sk-root { display: flex; flex-direction: column; gap: var(--gap-md); width: 100%; min-width: 0; }
.sk-kpi-grid { width: 100%; }
.sk-card { display: flex; flex-direction: column; gap: 12px; }
.sk-line { height: 12px; }
.sk-label { width: 54%; height: 10px; }
.sk-value { width: 72%; height: 24px; margin-top: 4px; }
.sk-foot { width: 42%; height: 10px; }
.sk-head { width: 34%; height: 14px; }
.sk-chart { width: 100%; border-radius: var(--radius-control); }
.sk-table-row { display: flex; align-items: center; gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--border-subtle); }
.sk-cell-wide { flex: 2; }
.sk-cell { flex: 1; }
.sk-cell-narrow { flex: 0.5; }
.sk-row-line { height: 14px; margin-bottom: 8px; }
</style>
