<script setup>
import { ref, watch, onUnmounted, nextTick } from 'vue'
import * as api from '../api'
import { useStore } from '../store'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'
import Icon from './Icon.vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  entityType: { type: String, required: true },
  entityKey: { type: String, default: '' },
  entityName: { type: String, default: '' },
  initialRecord: { type: Object, default: null }
})
const emit = defineEmits(['close', 'saved'])

const { state, showToast } = useStore()
const STATUS_OPTIONS = [
  { value: 'pending', label: '待跟进', color: 'var(--text-faint)' },
  { value: 'following', label: '跟进中', color: 'var(--primary)' },
  { value: 'recovered', label: '已恢复', color: 'var(--status-ok)' },
  { value: 'churned', label: '确认流失', color: 'var(--status-err)' }
]
const STATUS_LABELS = Object.fromEntries(STATUS_OPTIONS.map(o => [o.value, o.label]))

const status = ref('pending')
const assignee = ref('')
const note = ref('')
const saving = ref(false)
const error = ref('')
const history = ref([])
const historyLoading = ref(false)
const historyError = ref('')
const assigneeInputRef = ref(null)
const dialogRef = ref(null)
let unlockScroll = null
let unregisterEsc = null
let unregisterTrap = null
let prevFocusEl = null
let historyReqSeq = 0
// 遮罩关闭需 mousedown 与 click 均落在遮罩本身，避免文本框内拖选文字到遮罩松手时误关
let downOnMask = false
function onMaskMouseDown(e) {
  downOnMask = e.target === e.currentTarget
}
function onMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose && !saving.value) emit('close')
}

async function loadHistory() {
  const mySeq = ++historyReqSeq
  if (!props.entityKey) { history.value = []; historyError.value = ''; historyLoading.value = false; return }
  historyLoading.value = true
  historyError.value = ''
  try {
    const res = await api.getFollowupHistory(props.entityType, props.entityKey, 30)
    if (mySeq !== historyReqSeq) return
    history.value = res.data || []
  } catch (e) {
    if (mySeq !== historyReqSeq) return
    history.value = []
    historyError.value = e.message || '历史记录加载失败'
  } finally {
    if (mySeq === historyReqSeq) historyLoading.value = false
  }
}

watch(() => props.open, (isOpen) => {
  if (isOpen) {
    if (!unlockScroll) unlockScroll = lockBodyScroll()
    if (!unregisterEsc) unregisterEsc = registerEscHandler(() => { if (!saving.value) emit('close') })
    if (!unregisterTrap) unregisterTrap = createFocusTrap(() => dialogRef.value)
    prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    error.value = ''
    status.value = props.initialRecord?.status || 'pending'
    assignee.value = props.initialRecord?.assignee || state.user?.display || state.user?.username || ''
    note.value = props.initialRecord?.note || ''
    loadHistory()
    nextTick(() => assigneeInputRef.value?.focus())
  } else {
    ++historyReqSeq
    if (unregisterTrap) { unregisterTrap(); unregisterTrap = null }
    if (unregisterEsc) { unregisterEsc(); unregisterEsc = null }
    if (unlockScroll) { unlockScroll(); unlockScroll = null }
    const containerEl = dialogRef.value
    const shouldRestore = !containerEl || containerEl.contains(document.activeElement) || document.activeElement === document.body
    if (shouldRestore && prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
      try { prevFocusEl.focus() } catch (_) {}
    }
    prevFocusEl = null
  }
}, { immediate: true })

watch(() => props.entityKey, () => {
  if (props.open) {
    status.value = props.initialRecord?.status || 'pending'
    assignee.value = props.initialRecord?.assignee || state.user?.display || state.user?.username || ''
    note.value = props.initialRecord?.note || ''
    loadHistory()
  }
})

onUnmounted(() => {
  ++historyReqSeq
  if (unregisterTrap) { unregisterTrap(); unregisterTrap = null }
  if (unregisterEsc) { unregisterEsc(); unregisterEsc = null }
  if (unlockScroll) { unlockScroll(); unlockScroll = null }
  prevFocusEl = null
})

async function submit() {
  if (saving.value || !props.entityKey) return
  saving.value = true
  error.value = ''
  try {
    const res = await api.saveFollowup({
      entity_type: props.entityType,
      entity_key: props.entityKey,
      entity_name: props.entityName || '',
      status: status.value,
      assignee: assignee.value.trim(),
      note: note.value.trim()
    })
    emit('saved', res.data)
    showToast('跟进记录已保存', 'success')
    emit('close')
  } catch (e) {
    error.value = e.message || '保存跟进记录失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="modal-scale">
      <div
        v-if="open"
        class="fu-mask"
        @click.stop="onMaskClick"
        @mousedown.stop="onMaskMouseDown"
        @wheel.prevent.stop
        @touchmove.prevent.stop
      >
        <div
          ref="dialogRef"
          class="fu-dialog modal-panel"
          role="dialog"
          aria-modal="true"
          :aria-label="`跟进记录 - ${entityName || entityKey}`"
          @wheel.stop
          @touchmove.stop
        >
          <header class="fu-head">
            <div class="fu-title-wrap">
              <h3>跟进记录</h3>
              <p class="fu-sub" :title="`${entityName} (${entityKey})`">{{ entityName || entityKey }}</p>
            </div>
            <button class="icon-btn" type="button" title="关闭" aria-label="关闭" :disabled="saving" @click="!saving && emit('close')">
              <Icon name="close" :size="16" />
            </button>
          </header>

          <div class="fu-body">
            <Transition name="slide-down">
              <div v-if="error" class="error-banner fu-error" role="alert">{{ error }}</div>
            </Transition>

            <div class="fu-field">
              <span>跟进状态</span>
              <div class="fu-status-pills" role="radiogroup" aria-label="跟进状态">
                <button
                  v-for="o in STATUS_OPTIONS"
                  :key="o.value"
                  type="button"
                  role="radio"
                  class="fu-status-pill"
                  :class="{ active: status === o.value }"
                  :aria-checked="status === o.value"
                  @click="status = o.value"
                >
                  <i class="fu-status-dot" :style="{ background: o.color }"></i>{{ o.label }}
                </button>
              </div>
            </div>

            <label class="fu-field">
              <span>负责人</span>
              <input ref="assigneeInputRef" v-model="assignee" class="fu-input" maxlength="64" placeholder="输入负责人姓名" />
            </label>

            <label class="fu-field">
              <span class="fu-label-row">
                <span>跟进备注</span>
                <span class="mono fu-count">{{ note.length }}/500</span>
              </span>
              <textarea v-model="note" class="fu-textarea" rows="3" maxlength="500" placeholder="记录联系结果、下一步计划" />
            </label>

            <div class="fu-actions">
              <button class="btn-outline" type="button" :disabled="saving" @click="!saving && emit('close')">取消</button>
              <button class="btn-primary" type="button" :disabled="saving" @click="submit">
                <Icon v-if="saving" name="spin" :size="14" class="spin-icon" />
                {{ saving ? '保存中…' : '保存跟进' }}
              </button>
            </div>

            <div class="fu-history">
              <div class="fu-history-title">历史跟进记录</div>
              <div v-if="historyLoading" class="fu-history-skeleton" aria-hidden="true">
                <div class="skeleton-shimmer fu-sk-1"></div>
                <div class="skeleton-shimmer fu-sk-2"></div>
              </div>
              <div v-else-if="historyError" class="fu-history-error">
                <span>{{ historyError }}</span>
                <button class="btn-mini" type="button" @click="loadHistory">重试</button>
              </div>
              <div v-else-if="!history.length" class="fu-empty">暂无历史流转记录</div>
              <ul v-else class="fu-timeline">
                <li v-for="h in history" :key="h.id">
                  <span class="fu-tl-node" :style="{ background: STATUS_OPTIONS.find(o => o.value === h.to_status)?.color || 'var(--dark-text-muted)' }"></span>
                  <div class="fu-tl-top">
                    <span class="fu-tl-status">
                      <template v-if="h.from_status">{{ STATUS_LABELS[h.from_status] || h.from_status }} → </template>
                      <b>{{ STATUS_LABELS[h.to_status] || h.to_status }}</b>
                    </span>
                    <span class="mono fu-tl-time">{{ h.created_at }}</span>
                  </div>
                  <div class="fu-tl-meta">
                    <span v-if="h.assignee">负责人：{{ h.assignee }}</span>
                    <span v-if="h.operator">操作人：{{ h.operator }}</span>
                  </div>
                  <p v-if="h.note" class="fu-tl-note">{{ h.note }}</p>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.fu-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  background: var(--overlay-bg);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  overscroll-behavior: contain;
}
.fu-dialog {
  width: min(480px, calc(100vw - 24px));
  max-height: 90dvh;
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--radius-modal);
  box-shadow: var(--shadow-modal);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.fu-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
}
.fu-title-wrap { min-width: 0; flex: 1; }
.fu-head h3 { margin: 0; font-size: 15px; font-weight: 600; color: var(--text-main); }
.fu-sub { margin: 2px 0 0; font-size: 12px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fu-body { padding: 14px 16px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; overscroll-behavior: contain; }
.fu-error { margin-bottom: 0; }
.fu-field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-sub); }
.fu-status-pills { display: flex; gap: 6px; flex-wrap: wrap; }
.fu-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--border);
  background: var(--card-bg);
  color: var(--text-sub);
  border-radius: var(--radius-pill);
  padding: 6px 12px;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 160ms var(--ease-out-expo), background 160ms var(--ease-out-expo), color 160ms var(--ease-out-expo);
}
.fu-status-pill:hover { border-color: var(--primary-border); }
.fu-status-pill.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 600;
}
.fu-status-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
.fu-label-row { display: flex; justify-content: space-between; align-items: center; }
.fu-count { font-size: 11px; color: var(--text-muted); }
.fu-input, .fu-textarea {
  width: 100%;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 8px 10px;
  font-size: 13px;
  color: var(--text-main);
  background: var(--card-bg);
  outline: none;
  font-family: inherit;
}
.fu-input { height: var(--control-h-md); padding: 0 10px; }
.fu-textarea { resize: vertical; min-height: 72px; line-height: 1.5; }
.fu-input:focus-visible, .fu-textarea:focus-visible { border-color: var(--primary); box-shadow: var(--focus-ring); }
.fu-actions { display: flex; justify-content: flex-end; gap: 8px; }
.fu-history { border-top: 1px solid var(--border-subtle); padding-top: 12px; }
.fu-history-title { font-size: 12px; font-weight: 600; color: var(--text-main); margin-bottom: 8px; }
.fu-empty { font-size: 12px; color: var(--text-muted); padding: 8px 0; }
.fu-history-skeleton { display: flex; flex-direction: column; gap: 8px; padding: 8px 0; }
.fu-sk-1 { height: 12px; width: 64%; }
.fu-sk-2 { height: 12px; width: 82%; }
.fu-history-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--status-err-text);
  background: var(--status-err-bg);
  border: 1px solid var(--status-err-border);
  border-radius: var(--radius-control);
  padding: 8px 10px;
}
.fu-timeline {
  list-style: none;
  margin: 0;
  padding: 0 0 0 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  border-left: 2px solid var(--border);
}
.fu-timeline li {
  position: relative;
  border: 1px solid var(--border-subtle);
  background: var(--surface-subtle);
  border-radius: var(--radius-control);
  padding: 8px 10px;
  font-size: 12px;
}
.fu-tl-node {
  position: absolute;
  left: -21px;
  top: 12px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  border: 2px solid var(--card-bg);
  box-shadow: 0 0 0 1px var(--border);
}
.fu-tl-top { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.fu-tl-time { font-size: 11px; color: var(--text-muted); }
.fu-tl-meta { display: flex; gap: 10px; flex-wrap: wrap; font-size: 11px; color: var(--text-muted); margin-top: 2px; }
.fu-tl-note { margin: 4px 0 0; color: var(--text-main); line-height: 1.45; word-break: break-word; }
@media (max-width: 768px) {
  .fu-mask { align-items: flex-end; padding: 0; }
  .fu-dialog { width: 100%; border-radius: var(--radius-modal) var(--radius-modal) 0 0; max-height: 90dvh; padding-bottom: env(safe-area-inset-bottom); }
}
</style>
