<script setup>
import { ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

/** 组件属性：是否内嵌于左栏运行面板 */
defineProps({
  embedded: { type: Boolean, default: false }
})

const { state, clearLogs, showToast } = useStore()

async function copyLogs() {
  if (!state.logs.length) return
  const text = state.logs.map(l => `[${l.time}] [${l.level || 'INFO'}] ${l.msg}`).join('\n')
  try {
    await navigator.clipboard.writeText(text)
    showToast('已复制运行日志', 'success')
  } catch (_) {
    showToast('复制失败，请检查浏览器剪贴板权限', 'error')
  }
}
const bodyRef = ref(null)
const showJumpBottom = ref(false)
let resizeObserver = null

function updateJumpFlag() {
  const el = bodyRef.value
  if (!el) { showJumpBottom.value = false; return }
  showJumpBottom.value = (el.scrollHeight - el.scrollTop - el.clientHeight) >= 60
}

function jumpToBottom() {
  if (!bodyRef.value) return
  bodyRef.value.scrollTop = bodyRef.value.scrollHeight
  showJumpBottom.value = false
}

function levelClass(level) {
  const l = (level || 'INFO').toUpperCase()
  if (l.includes('SUCCESS')) return 'log-success'
  if (l.includes('ERROR')) return 'log-error'
  if (l.includes('WARN')) return 'log-warn'
  return 'log-info'
}

onMounted(async () => {
  await nextTick()
  if (bodyRef.value) bodyRef.value.scrollTop = bodyRef.value.scrollHeight
  updateJumpFlag()
  if (typeof ResizeObserver !== 'undefined' && bodyRef.value) {
    resizeObserver = new ResizeObserver(() => updateJumpFlag())
    resizeObserver.observe(bodyRef.value)
  }
})

onUnmounted(() => {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
})

watch(() => state.lastLogId, async () => {
  const el = bodyRef.value
  const nearBottom = !el || (el.scrollHeight - el.scrollTop - el.clientHeight < 40)
  await nextTick()
  if (bodyRef.value && nearBottom) {
    bodyRef.value.scrollTop = bodyRef.value.scrollHeight
    showJumpBottom.value = false
  } else {
    updateJumpFlag()
  }
})
</script>

<template>
  <div :class="embedded ? 'console-embedded' : 'card console-card'">
    <div class="console-head">
      <h3><Icon name="terminal" :size="14" />运行日志<span v-if="state.logs.length" class="console-count mono">{{ state.logs.length }}</span></h3>
      <div class="console-actions">
        <button class="console-clear-btn" type="button" @click="copyLogs" title="复制全部日志" :disabled="!state.logs.length">
          <Icon name="file" :size="12" />复制日志
        </button>
        <button class="console-clear-btn" type="button" @click="clearLogs" title="清空日志" :disabled="!state.logs.length || state.running">
          <Icon name="trash" :size="12" />清空日志
        </button>
      </div>
    </div>
    <div class="console-body-wrap">
      <div class="console-body" :class="{ 'has-jump-btn': showJumpBottom }" ref="bodyRef" @scroll="updateJumpFlag">
        <div v-if="!state.logs.length" class="console-empty">等待任务执行，运行日志将在此处输出。</div>
        <div v-for="log in state.logs" :key="log.id" class="log-line" :class="levelClass(log.level)">
          <span class="log-time">[{{ log.time }}]</span>
          <span class="log-level">{{ (log.level || 'INFO').toUpperCase() }}</span>
          <span class="log-msg">{{ log.msg }}</span>
        </div>
      </div>
      <button v-if="showJumpBottom" type="button" class="jump-bottom-btn" @click="jumpToBottom">↓ 回到底部</button>
    </div>
  </div>
</template>

<style scoped>
.console-card, .console-embedded {
  background: #0F172A;
  color: #CBD5E1;
  border-color: #1E293B;
}
.console-head {
  background: #0F172A;
  border-bottom-color: #1E293B;
}
.console-head h3 { color: #E2E8F0; }
.console-head h3 svg { color: #60A5FA; }
.console-count { background: #1E293B; color: #94A3B8; }
.console-actions { display: flex; align-items: center; gap: 6px; }
.console-body-wrap { position: relative; }
.console-body { background: #0B1220; }
.console-body.has-jump-btn { padding-bottom: 36px; }
.jump-bottom-btn {
  position: absolute;
  z-index: 2;
  right: 14px;
  bottom: 14px;
  border: 1px solid #334155;
  border-radius: var(--radius-pill);
  background: rgba(15, 23, 42, 0.92);
  color: #E2E8F0;
  font-size: 11px;
  padding: 4px 10px;
  cursor: pointer;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
}
.jump-bottom-btn:hover { border-color: #60A5FA; color: #FFFFFF; }
.console-body::-webkit-scrollbar-thumb { background: #334155; }
.console-body .console-empty { color: #94A3B8; }
.console-body .log-line {
  display: flex;
  gap: 8px;
  align-items: baseline;
  font-family: var(--font-mono);
  font-size: 11.5px;
  line-height: 1.7;
  padding: 1px 0;
}
.log-time { color: #94A3B8; flex-shrink: 0; }
.log-level { font-weight: 600; flex-shrink: 0; min-width: 62px; }
.log-success :deep(.log-level), .log-success .log-level { color: #10B981; }
.log-error :deep(.log-level), .log-error .log-level { color: #F87171; }
.log-warn :deep(.log-level), .log-warn .log-level { color: #F59E0B; }
.log-info :deep(.log-level), .log-info .log-level { color: #38BDF8; }
.log-success .log-msg { color: #A7F3D0; }
.log-error .log-msg { color: #FECACA; }
.log-warn .log-msg { color: #FDE68A; }
.console-clear-btn {
  color: #94A3B8;
  border-color: #334155;
  background: rgba(30, 41, 59, 0.7);
}
.console-clear-btn:hover:not(:disabled) { color: #F8FAFC; border-color: #64748B; }
.console-clear-btn:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
