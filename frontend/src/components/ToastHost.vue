<script setup>
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, dismissToast } = useStore()

function onBeforeLeave(el) {
  const parent = el.parentElement
  if (parent) {
    el.style.width = `${el.offsetWidth}px`
    el.style.top = 'auto'
    el.style.bottom = `${Math.max(0, parent.clientHeight - el.offsetTop - el.offsetHeight)}px`
  }
}
</script>

<template>
  <Teleport to="body">
    <TransitionGroup name="toast-slide" tag="div" class="toast-host" @before-leave="onBeforeLeave">
      <div
        v-for="t in state.toasts"
        :key="t.id"
        class="toast-item"
        :class="'toast-' + t.type"
        :role="t.type === 'error' ? 'alert' : 'status'"
        :aria-live="t.type === 'error' ? 'assertive' : 'polite'"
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
  background: var(--dark-pop-bg);
  color: var(--dark-text);
  font-size: 13px;
  line-height: 1.45;
  box-shadow: var(--shadow-pop);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}
.toast-item :deep(svg) { flex-shrink: 0; }
.toast-success :deep(svg) { color: var(--terminal-ok); }
.toast-error :deep(svg) { color: var(--terminal-err); }
.toast-warn :deep(svg) { color: var(--terminal-warn); }
.toast-info :deep(svg) { color: var(--dark-accent); }
.toast-close {
  margin-left: auto;
  border: none;
  background: transparent;
  color: var(--dark-text-muted);
  cursor: pointer;
  padding: 2px;
  display: inline-flex;
  border-radius: var(--radius-badge);
  transition: color 140ms var(--ease-out-expo), transform 120ms var(--ease-out-expo);
}
.toast-close:hover { color: var(--text-on-primary); }
@media (max-width: 480px) {
  .toast-host { bottom: calc(16px + env(safe-area-inset-bottom)); right: 16px; left: 16px; max-width: none; }
  .toast-close { min-width: 28px; min-height: 28px; align-items: center; justify-content: center; }
}
</style>
