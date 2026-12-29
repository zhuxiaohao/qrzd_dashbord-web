<script setup>
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, dismissToast } = useStore()
</script>

<template>
  <Teleport to="body">
    <TransitionGroup name="toast-slide" tag="div" class="toast-host" aria-live="polite">
      <div
        v-for="t in state.toasts"
        :key="t.id"
        class="toast-item"
        :class="'toast-' + t.type"
        :role="t.type === 'error' ? 'alert' : 'status'"
      >
        <Icon :name="t.type === 'error' || t.type === 'warn' ? 'alert' : (t.type === 'info' ? 'info' : 'check')" :size="15" />
        <span>{{ t.message }}</span>
        <button type="button" class="toast-close" aria-label="关闭通知" @click="dismissToast(t.id)">
          <Icon name="close" :size="12" />
        </button>
      </div>
    </TransitionGroup>
  </Teleport>
</template>

<style scoped>
.toast-host {
  position: fixed;
  bottom: 20px;
  right: 20px;
  z-index: var(--z-toast);
  display: flex;
  flex-direction: column;
  gap: 8px;
  pointer-events: none;
  max-width: min(360px, calc(100vw - 32px));
}
.toast-item {
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 12px;
  border-radius: var(--radius-control);
  background: rgba(15, 23, 42, 0.94);
  color: #F8FAFC;
  font-size: 12.5px;
  line-height: 1.45;
  box-shadow: var(--shadow-pop);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}
.toast-item :deep(svg) { flex-shrink: 0; }
.toast-success :deep(svg) { color: #34D399; }
.toast-error :deep(svg) { color: #F87171; }
.toast-warn :deep(svg) { color: #FBBF24; }
.toast-info :deep(svg) { color: #60A5FA; }
.toast-close {
  margin-left: auto;
  border: none;
  background: transparent;
  color: #94A3B8;
  cursor: pointer;
  padding: 2px;
  display: inline-flex;
  border-radius: var(--radius-badge);
}
.toast-close:hover { color: var(--text-on-primary); }
@media (max-width: 480px) {
  .toast-host { bottom: calc(16px + env(safe-area-inset-bottom)); right: 16px; left: 16px; max-width: none; }
  .toast-close { min-width: 28px; min-height: 28px; align-items: center; justify-content: center; }
}
</style>
