<script setup>
import { ref, watch, nextTick } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { state, clearLogs } = useStore()
const bodyRef = ref(null)

function levelClass(level) {
  const l = (level || 'INFO').toUpperCase()
  if (l.includes('SUCCESS')) return 'log-success'
  if (l.includes('ERROR')) return 'log-error'
  if (l.includes('WARN')) return 'log-warn'
  return 'log-info'
}

watch(() => state.logs.length, async () => {
  await nextTick()
  if (bodyRef.value) bodyRef.value.scrollTop = bodyRef.value.scrollHeight
})
</script>

<template>
  <div class="card console-card">
    <div class="console-head">
      <h3><Icon name="terminal" :size="14" />运行日志</h3>
      <button class="console-clear-btn" @click="clearLogs" title="清空日志">
        <Icon name="trash" :size="12" />清空日志
      </button>
    </div>
    <div class="console-body" ref="bodyRef">
      <div v-if="!state.logs.length" class="console-empty">等待任务执行，运行日志将在此处输出。</div>
      <div v-for="log in state.logs" :key="log.id" class="log-line" :class="levelClass(log.level)">
        <span class="log-time">[{{ log.time }}]</span> {{ log.msg }}
      </div>
    </div>
  </div>
</template>
