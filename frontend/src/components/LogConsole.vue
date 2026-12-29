<script setup>
import { ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useStore } from '../store'
import { copyToClipboard } from '../utils/clipboard'
import Icon from './Icon.vue'

/** 组件属性：是否内嵌于左栏运行面板 */
defineProps({
  embedded: { type: Boolean, default: false }
})

const { state, clearLogs, showToast } = useStore()

async function copyLogs() {
  if (!state.logs.length) return
  const text = state.logs.map(l => `[${l.time}] [${l.level || 'INFO'}] ${l.msg}`).join('\n')
  const ok = await copyToClipboard(text)
  showToast(ok ? '已复制运行日志' : '复制失败，请手动复制或检查浏览器权限', ok ? 'success' : 'error')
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
      <div class="console-body" ref="bodyRef" @scroll="updateJumpFlag">
        <div v-if="!state.logs.length" class="console-empty">等待任务执行，运行日志将在此处输出。</div>
        <div v-for="log in state.logs" :key="log.id" class="log-line" :class="levelClass(log.level)">
          <span class="log-time">[{{ log.time }}]</span>
          <span class="log-level">{{ (log.level || 'INFO').toUpperCase() }}</span>
          <span class="log-msg">{{ log.msg }}</span>
        </div>
      </div>
      <Transition name="pop-scale">
        <button v-if="showJumpBottom" type="button" class="jump-bottom-btn" @click="jumpToBottom">↓ 回到底部</button>
      </Transition>
    </div>
  </div>
</template>

<style scoped>
.console-card, .console-embedded {
  background: var(--dark-surface);
  color: var(--dark-text-body);
  border-color: var(--dark-border);
}
.console-head {
  background: var(--dark-surface);
  border-bottom-color: var(--dark-border);
}
.console-head h3 { color: var(--dark-text-sub); }
.console-head h3 svg { color: var(--dark-accent); }
.console-count { background: var(--dark-border); color: var(--dark-text-muted); }
.console-actions { display: flex; align-items: center; gap: 6px; }
.console-body-wrap { position: relative; }
.console-body { background: var(--dark-bg); padding-bottom: 32px; }
.jump-bottom-btn {
  position: absolute;
  z-index: var(--z-sticky);
  right: 14px;
  bottom: 14px;
  border: 1px solid var(--dark-border-strong);
  border-radius: var(--radius-pill);
  background: var(--dark-pop-bg);
  color: var(--dark-text-sub);
  font-size: 11px;
  padding: 4px 10px;
  cursor: pointer;
  box-shadow: var(--dark-pop-shadow);
}
.jump-bottom-btn:hover { border-color: var(--dark-accent); color: var(--text-on-primary); }
.console-body::-webkit-scrollbar-thumb { background: var(--dark-border-strong); }
.console-body .console-empty { color: var(--dark-text-muted); }
.console-body .log-line {
  display: flex;
  gap: 8px;
  align-items: baseline;
  font-family: var(--font-mono);
  font-size: 11.5px;
  line-height: 1.7;
  padding: 1px 0;
}
.log-time { color: var(--dark-text-muted); flex-shrink: 0; }
.log-level { font-weight: 600; flex-shrink: 0; min-width: 62px; }
.log-success :deep(.log-level), .log-success .log-level { color: var(--terminal-ok); }
.log-error :deep(.log-level), .log-error .log-level { color: var(--terminal-err); }
.log-warn :deep(.log-level), .log-warn .log-level { color: var(--terminal-warn); }
.log-info :deep(.log-level), .log-info .log-level { color: var(--terminal-info); }
.log-success .log-msg { color: var(--terminal-ok-text); }
.log-error .log-msg { color: var(--terminal-err-text); }
.log-warn .log-msg { color: var(--terminal-warn-text); }
.console-clear-btn {
  color: var(--dark-text-muted);
  border-color: var(--dark-border-strong);
  background: var(--dark-btn-bg);
}
.console-clear-btn:hover:not(:disabled) { color: var(--dark-text); border-color: var(--dark-border-hover); }
.console-clear-btn:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
