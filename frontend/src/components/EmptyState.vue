<script setup>
import Icon from './Icon.vue'

defineProps({
  title: { type: String, default: '暂无数据' },
  description: { type: String, default: '' },
  icon: { type: String, default: 'info' },
  retry: { type: Boolean, default: false },
  retryText: { type: String, default: '重新加载' },
  compact: { type: Boolean, default: false },
  tone: { type: String, default: 'neutral' }
})
defineEmits(['retry'])
</script>

<template>
  <div class="empty-state" :class="{ 'is-compact': compact, 'is-error': tone === 'error' }" :role="tone === 'error' ? 'alert' : 'status'">
    <div class="empty-icon">
      <Icon :name="icon" :size="compact ? 18 : 22" />
    </div>
    <div class="empty-title">{{ title }}</div>
    <div v-if="description" class="empty-desc">{{ description }}</div>
    <button v-if="retry" type="button" class="btn-outline empty-retry" @click="$emit('retry')">
      <Icon name="refresh" :size="13" />{{ retryText }}
    </button>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 32px 16px;
  text-align: center;
  color: var(--text-muted);
  min-height: 160px;
  width: 100%;
}
.empty-state.is-compact { min-height: 96px; padding: 16px 12px; }
.empty-icon {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-pill);
  background: var(--surface-hover);
  color: var(--text-faint);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 2px;
}
.is-error .empty-icon { background: var(--status-err-bg); color: var(--status-err-text); }
.empty-title { font-size: 13px; font-weight: 500; color: var(--text-sub); }
.empty-desc { font-size: 12px; color: var(--text-muted); line-height: 1.6; max-width: 360px; }
.empty-retry { margin-top: 6px; }
</style>
