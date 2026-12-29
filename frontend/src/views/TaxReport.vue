<script setup>
import { ref, computed, watch, onUnmounted, nextTick } from 'vue'
import { useStore, showToast } from '../store'
import Icon from '../components/Icon.vue'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'

const { state, launch } = useStore()
const launching = ref(false)
const pendingMode = ref('')
const currentMode = computed(() => state.activeTaskMode)
const TAX_MODE_LABELS = { all: '全部合并', abc: '农行渠道', ll: '连连渠道', merge: '汇总表' }
const runStartLogId = computed(() => state.runStartLogId)
const confirmDialogRef = ref(null)
const cancelBtnRef = ref(null)
let releaseScroll = null
let releaseEsc = null
let releaseTrap = null
let prevFocusEl = null
// 遮罩关闭需 mousedown 与 click 均落在遮罩本身，避免对话框内拖选到遮罩松手时误关
let downOnMask = false
function onMaskMouseDown(e) {
  downOnMask = e.target === e.currentTarget
}
function onMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeConfirm()
}

const PIPELINE = [
  { key: 'abc', index: 1, title: '农行拉取', desc: '生成农行身份信息表与收入信息表' },
  { key: 'll', index: 2, title: '连连拉取', desc: '生成连连身份信息表与收入信息表' },
  { key: 'merge', index: 3, title: '去重合并 GBK CSV', desc: '双渠道去重合并为最终报送文件' }
]

const activeSteps = computed(() => {
  if (currentMode.value === 'all') return ['abc', 'll', 'merge']
  if (currentMode.value === 'merge') return ['merge']
  return [currentMode.value].filter(Boolean)
})

const currentRunLogsText = computed(() => (state.logs || [])
  .filter(l => (l.id || 0) > runStartLogId.value)
  .map(l => String(l.msg || l.message || l.text || ''))
  .join('\n'))

function stepStatus(key) {
  const list = activeSteps.value
  if (!list.includes(key)) return 'idle'
  if (state.running) {
    // 按本次任务新增日志的阶段关键词点亮已完成节点，隔离历史日志
    const logs = currentRunLogsText.value
    if (key === 'abc' && /(查询到有效连连商户|开始.*连连|连连.*(?:拉取|开始)|去重合并|开始合并|GBK)/.test(logs)) return 'done'
    if (key === 'll' && /(去重合并|开始合并|GBK)/.test(logs)) return 'done'
    return 'active'
  }
  return state.lastSuccess === true ? 'done' : 'error'
}

function requestRun(mode) {
  if (state.running || launching.value) return
  if (mode === 'all' || mode === 'merge') {
    prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    pendingMode.value = mode
    if (!releaseScroll) releaseScroll = lockBodyScroll()
    if (!releaseEsc) releaseEsc = registerEscHandler(() => closeConfirm())
    if (!releaseTrap) releaseTrap = createFocusTrap(() => confirmDialogRef.value)
    nextTick(() => cancelBtnRef.value?.focus?.())
    return
  }
  run(mode)
}
function closeConfirm() {
  pendingMode.value = ''
  const dialogEl = confirmDialogRef.value
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (releaseScroll) { releaseScroll(); releaseScroll = null }
  const shouldRestore = !dialogEl || dialogEl.contains(document.activeElement) || document.activeElement === document.body
  if (shouldRestore && prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
    try { prevFocusEl.focus() } catch (_) {}
  }
  prevFocusEl = null
}
function confirmRun() {
  const mode = pendingMode.value
  closeConfirm()
  if (mode) run(mode)
}
onUnmounted(() => {
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (releaseScroll) { releaseScroll(); releaseScroll = null }
  prevFocusEl = null
})

async function run(mode) {
  if (state.running || launching.value) return
  launching.value = true
  const ok = await launch('tax', { mode })
  launching.value = false
  if (ok) showToast('税局报送任务已启动', 'info')
}

watch(() => state.running, (running, prev) => {
  if (prev && !running && state.activeTaskKind === 'tax') {
    if (state.lastSuccess === true) showToast('税局报送文件已生成', 'success')
    else if (state.lastSuccess === false) showToast('税局报送执行失败：' + (state.error || state.statusText || '请查看下方日志'), 'error', 4000)
  }
})
</script>

<template>
  <div class="report-form-wrap">
    <Transition name="slide-down">
      <div v-if="state.error" class="error-banner" role="alert">{{ state.error }}</div>
    </Transition>

    <div class="card-title"><Icon name="shield" :size="16" />税局报送 · 身份与收入表</div>
    <p class="tax-summary">
      覆盖 <b>农行、连连</b> 双渠道全量，输出 <b>身份信息表</b> 与 <b>收入信息表</b>（GBK CSV）；全量生成时自动依次拉取两渠道并去重合并为最终报送文件。
    </p>

    <div class="pipeline-card">
      <div class="pipeline-head">
        <span class="pipeline-title">报送流水线</span>
        <span class="pipeline-meta">{{ currentMode ? `模式：${TAX_MODE_LABELS[currentMode] || currentMode}` : '待执行' }}</span>
      </div>
      <div class="pipeline">
        <template v-for="(s, i) in PIPELINE" :key="s.key">
          <div class="pipeline-step" :class="['is-' + stepStatus(s.key), { 'is-dim': !activeSteps.includes(s.key) }]">
            <span class="step-node mono">
              <Icon v-if="stepStatus(s.key) === 'done'" name="check" :size="14" />
              <Icon v-else-if="stepStatus(s.key) === 'active'" name="spin" :size="14" class="spin-icon" />
              <template v-else>{{ s.index }}</template>
            </span>
            <div class="step-body">
              <b>{{ s.title }}</b>
              <span>{{ s.desc }}</span>
            </div>
          </div>
          <div v-if="i < PIPELINE.length - 1" class="pipeline-arrow" aria-hidden="true">
            <Icon name="chevron" :size="14" />
          </div>
        </template>
      </div>
    </div>

    <div class="btn-group tax-actions">
      <div class="tax-actions-primary">
        <button
          type="button"
          class="btn-primary"
          :disabled="state.running || launching"
          :aria-busy="state.running || launching"
          @click="requestRun('all')"
        >
          <Icon v-if="state.running || launching" name="spin" :size="14" class="spin-icon" />
          <Icon v-else name="play" :size="14" />
          {{ state.running || launching ? '生成中…' : '生成并合并全量报送表' }}
        </button>
      </div>
      <div class="tax-actions-secondary">
        <button type="button" class="btn-outline" :disabled="state.running || launching" @click="requestRun('abc')">仅生成农行税表</button>
        <button type="button" class="btn-outline" :disabled="state.running || launching" @click="requestRun('ll')">仅生成连连税表</button>
        <button type="button" class="btn-outline" :disabled="state.running || launching" @click="requestRun('merge')">仅合并现有表格</button>
      </div>
    </div>

    <Teleport to="body">
      <Transition name="modal-scale">
        <div v-if="pendingMode" class="confirm-mask" @mousedown="onMaskMouseDown" @click="onMaskClick">
          <div ref="confirmDialogRef" class="confirm-dialog card modal-panel" role="dialog" aria-modal="true" aria-label="确认覆盖现有终稿">
            <div class="card-title"><Icon name="alert" :size="16" />确认覆盖现有终稿</div>
            <p class="confirm-text">
              {{ pendingMode === 'merge' ? '即将重新合并现有农行与连连税表。' : '即将重新拉取双渠道税表并去重合并。' }}
              若已存在报送终稿文件，本次操作会<b>覆盖同名文件</b>，请确认已备份或无需保留旧版本。
            </p>
            <div class="confirm-actions">
              <button ref="cancelBtnRef" type="button" class="btn-outline" @click="closeConfirm">取消</button>
              <button type="button" class="btn-primary" @click="confirmRun">确认执行</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.pipeline-card {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  padding: 16px 20px;
  margin: 14px 0 18px;
}
.pipeline-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 14px; }
.pipeline-title { font-size: 12px; font-weight: 600; color: var(--text-main); }
.pipeline-meta { font-size: 11px; color: var(--text-muted); }
.pipeline { display: flex; align-items: stretch; gap: 8px; }
.pipeline-step {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px;
  border-radius: var(--radius-control);
  border: 1px solid var(--border);
  background: var(--card-bg);
  transition: border-color 180ms var(--ease-out-expo), box-shadow 180ms var(--ease-out-expo), opacity 180ms var(--ease-out-expo);
}
.pipeline-step.is-active { border-color: var(--primary); box-shadow: 0 0 0 2px var(--primary-soft); }
.pipeline-step.is-done { border-color: var(--status-ok-border); background: var(--status-ok-bg); }
.pipeline-step.is-error { border-color: var(--status-err-border); background: var(--status-err-bg); }
.pipeline-step.is-dim { opacity: 0.48; }
.step-node {
  flex: none;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  background: var(--surface-hover);
  color: var(--text-muted);
}
.is-active .step-node { background: var(--primary); color: var(--text-on-primary); }
.is-done .step-node { background: var(--status-ok); color: var(--text-on-primary); }
.is-error .step-node { background: var(--status-err); color: var(--text-on-primary); }
.step-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.step-body b { font-size: 12px; color: var(--text-main); }
.step-body span { font-size: 11px; color: var(--text-muted); line-height: 1.4; }
.pipeline-arrow { display: flex; align-items: center; color: var(--text-muted); flex: none; }
.confirm-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  background: var(--overlay-bg);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.confirm-dialog { width: min(440px, 100%); padding: 20px; box-shadow: var(--shadow-modal); }
.confirm-text { font-size: 13px; line-height: 1.7; color: var(--text-sub); margin: 14px 0 20px; }
.confirm-text b { color: var(--status-err); }
.confirm-actions { display: flex; justify-content: flex-end; gap: 8px; }
@media (max-width: 768px) {
  .pipeline { flex-direction: column; }
  .pipeline-arrow { transform: rotate(90deg); justify-content: center; }
  .tax-actions .btn-outline { flex: 1 1 auto; }
  .confirm-mask { align-items: flex-end; padding: 0; }
  .confirm-dialog { width: 100%; border-radius: var(--radius-modal) var(--radius-modal) 0 0; padding-bottom: calc(20px + env(safe-area-inset-bottom)); }
}
</style>
