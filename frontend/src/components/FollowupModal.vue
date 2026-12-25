<script setup>
import { ref, watch, onUnmounted } from 'vue'
import * as api from '../api'
import { useStore } from '../store'
import Icon from './Icon.vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  entityType: { type: String, required: true },
  entityKey: { type: String, default: '' },
  entityName: { type: String, default: '' },
  initialRecord: { type: Object, default: null }
})
const emit = defineEmits(['close', 'saved'])

const { state } = useStore()
const STATUS_OPTIONS = [
  { value: 'pending', label: '待跟进' },
  { value: 'following', label: '跟进中' },
  { value: 'recovered', label: '已恢复' },
  { value: 'churned', label: '确认流失' }
]
const STATUS_LABELS = Object.fromEntries(STATUS_OPTIONS.map(o => [o.value, o.label]))

const status = ref('pending')
const assignee = ref('')
const note = ref('')
const saving = ref(false)
const error = ref('')
const history = ref([])
const historyLoading = ref(false)

function onKeydown(e) {
  if (e.key === 'Escape' && props.open) emit('close')
}

async function loadHistory() {
  if (!props.entityKey) { history.value = []; return }
  historyLoading.value = true
  try {
    const res = await api.getFollowupHistory(props.entityType, props.entityKey, 30)
    history.value = res.data || []
  } catch (_) {
    history.value = []
  } finally {
    historyLoading.value = false
  }
}

watch(() => props.open, (isOpen) => {
  if (typeof window !== 'undefined') {
    if (isOpen) window.addEventListener('keydown', onKeydown)
    else window.removeEventListener('keydown', onKeydown)
  }
  if (isOpen) {
    error.value = ''
    status.value = props.initialRecord?.status || 'pending'
    assignee.value = props.initialRecord?.assignee || state.user?.display || state.user?.username || ''
    note.value = props.initialRecord?.note || ''
    loadHistory()
  }
})

onUnmounted(() => {
  if (typeof window !== 'undefined') window.removeEventListener('keydown', onKeydown)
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
    <div v-if="open" class="fu-mask" @click.self="emit('close')">
      <div class="fu-dialog" role="dialog" aria-modal="true" :aria-label="`跟进记录 - ${entityName || entityKey}`">
        <header class="fu-head">
          <div class="fu-title-wrap">
            <h3>跟进记录</h3>
            <p class="fu-sub" :title="`${entityName} (${entityKey})`">{{ entityName || entityKey }}</p>
          </div>
          <button class="icon-btn" type="button" title="关闭" @click="emit('close')">
            <Icon name="close" :size="16" />
          </button>
        </header>

        <div class="fu-body">
          <div v-if="error" class="error-banner" style="margin-bottom:10px">{{ error }}</div>

          <label class="fu-field">
            <span>跟进状态</span>
            <select v-model="status" class="fu-input">
              <option v-for="o in STATUS_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
            </select>
          </label>

          <label class="fu-field">
            <span>负责人</span>
            <input v-model="assignee" class="fu-input" maxlength="64" placeholder="输入负责人姓名" />
          </label>

          <label class="fu-field">
            <span class="fu-label-row">
              <span>跟进备注</span>
              <span class="mono fu-count">{{ note.length }}/500</span>
            </span>
            <textarea v-model="note" class="fu-textarea" rows="3" maxlength="500" placeholder="记录联系结果、下一步计划..." />
          </label>

          <div class="fu-actions">
            <button class="btn-outline" type="button" @click="emit('close')">取消</button>
            <button class="btn-primary" type="button" :disabled="saving" @click="submit">
              {{ saving ? '保存中...' : '保存跟进' }}
            </button>
          </div>

          <div class="fu-history">
            <div class="fu-history-title">历史跟进记录</div>
            <div v-if="historyLoading" class="fu-empty">加载中...</div>
            <div v-else-if="!history.length" class="fu-empty">暂无历史流转记录</div>
            <ul v-else class="fu-timeline">
              <li v-for="h in history" :key="h.id">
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
  </Teleport>
</template>

<style scoped>
.fu-mask {
  position: fixed;
  inset: 0;
  z-index: 1100;
  background: rgba(15, 23, 42, 0.42);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
}
.fu-dialog {
  width: min(480px, calc(100vw - 24px));
  max-height: 90dvh;
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-pop);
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
.fu-body { padding: 14px 16px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
.fu-field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-sub); }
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
.fu-input { height: 36px; padding: 0 10px; }
.fu-textarea { resize: vertical; min-height: 72px; line-height: 1.5; }
.fu-input:focus, .fu-textarea:focus { border-color: var(--primary); }
.fu-actions { display: flex; justify-content: flex-end; gap: 8px; }
.fu-history { border-top: 1px solid var(--border-subtle); padding-top: 12px; }
.fu-history-title { font-size: 12px; font-weight: 600; color: var(--text-main); margin-bottom: 8px; }
.fu-empty { font-size: 12px; color: var(--text-muted); padding: 8px 0; }
.fu-timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.fu-timeline li {
  border: 1px solid var(--border-subtle);
  background: var(--surface-subtle);
  border-radius: var(--radius-control);
  padding: 8px 10px;
  font-size: 12px;
}
.fu-tl-top { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.fu-tl-time { font-size: 11px; color: var(--text-muted); }
.fu-tl-meta { display: flex; gap: 10px; flex-wrap: wrap; font-size: 11px; color: var(--text-muted); margin-top: 2px; }
.fu-tl-note { margin: 4px 0 0; color: var(--text-main); line-height: 1.45; word-break: break-word; }
@media (max-width: 480px) {
  .fu-mask { align-items: flex-end; padding: 0; }
  .fu-dialog { width: 100%; border-radius: 14px 14px 0 0; max-height: 90dvh; padding-bottom: env(safe-area-inset-bottom); }
}
</style>
