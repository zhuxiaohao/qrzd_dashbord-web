<script setup>
import { ref, watch, onUnmounted, nextTick } from 'vue'
import Icon from './Icon.vue'
import EmptyState from './EmptyState.vue'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  columns: { type: Array, required: true }, // [{ key, label, align, mono, format, className }]
  rows: { type: Array, default: () => [] },
  total: { type: Number, default: 0 },
  page: { type: Number, default: 1 },
  pageSize: { type: Number, default: 20 },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  searchPlaceholder: { type: String, default: '搜索关键词' },
  searchable: { type: Boolean, default: true },
  rowClickable: { type: Boolean, default: false },
  width: { type: String, default: '760px' }
})

const emit = defineEmits(['close', 'update:page', 'update:pageSize', 'search', 'rowClick'])

const query = ref('')
const closeBtnRef = ref(null)
const panelRef = ref(null)
let timer = null
let unlockScroll = null
let unregisterEsc = null
let unregisterTrap = null
let prevFocusEl = null
// 遮罩关闭需 mousedown 与 click 均落在遮罩本身，避免面板内拖选文字到遮罩松手时误关
let downOnMask = false
function onMaskMouseDown(e) {
  downOnMask = e.target === e.currentTarget
}
function onMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) emit('close')
}

function lockScroll(locked) {
  if (locked) {
    if (!unlockScroll) unlockScroll = lockBodyScroll()
    if (!unregisterEsc) unregisterEsc = registerEscHandler(() => emit('close'))
    if (!unregisterTrap) unregisterTrap = createFocusTrap(() => panelRef.value)
    prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
    nextTick(() => closeBtnRef.value?.focus())
  } else {
    if (unregisterTrap) { unregisterTrap(); unregisterTrap = null }
    if (unregisterEsc) { unregisterEsc(); unregisterEsc = null }
    if (unlockScroll) { unlockScroll(); unlockScroll = null }
    const containerEl = panelRef.value
    const shouldRestore = !containerEl || containerEl.contains(document.activeElement) || document.activeElement === document.body
    if (shouldRestore && prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
      try { prevFocusEl.focus() } catch (_) {}
    }
    prevFocusEl = null
  }
}

watch(() => props.open, (v) => {
  lockScroll(v)
  if (!v) {
    query.value = ''
    if (timer) { clearTimeout(timer); timer = null }
  }
}, { immediate: true })

onUnmounted(() => {
  if (timer) { clearTimeout(timer); timer = null }
  lockScroll(false)
})

function onSearchInput() {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => emit('search', query.value.trim()), 260)
}

function clearSearch() {
  if (timer) { clearTimeout(timer); timer = null }
  query.value = ''
  emit('search', '')
}
function submitSearch() {
  if (timer) { clearTimeout(timer); timer = null }
  emit('search', query.value.trim())
}

function totalPages() {
  return Math.max(1, Math.ceil((props.total || 0) / (props.pageSize || 20)))
}

function goPage(p) {
  const max = totalPages()
  const next = Math.max(1, Math.min(p, max))
  if (next !== props.page) emit('update:page', next)
}

function onSizeChange(e) {
  emit('update:pageSize', Number(e.target.value))
}

function cellText(col, row) {
  const val = row[col.key]
  if (col.format) return col.format(val, row)
  if (val === null || val === undefined || val === '') return '—'
  return val
}
</script>

<template>
  <Teleport to="body">
    <Transition name="drawer-slide">
      <div
        v-if="open"
        class="drawer-mask"
        @click.stop="onMaskClick"
        @mousedown.stop="onMaskMouseDown"
        @wheel.prevent.stop
        @touchmove.prevent.stop
      >
        <aside
          ref="panelRef"
          class="drawer-panel"
          role="dialog"
          aria-modal="true"
          :aria-label="title || '明细抽屉'"
          :style="{ width }"
          @click.stop @mousedown.stop @wheel.stop @touchmove.stop
        >
          <header class="drawer-head">
            <div>
              <h3 :title="title">{{ title }}</h3>
              <p v-if="subtitle" :title="subtitle">{{ subtitle }}</p>
            </div>
            <button ref="closeBtnRef" class="icon-btn" type="button" title="关闭" aria-label="关闭" @click="emit('close')">
              <Icon name="close" :size="16" />
            </button>
          </header>

        <div class="drawer-toolbar">
          <div v-if="searchable" class="drawer-search">
            <input
              v-model="query"
              type="text"
              :placeholder="searchPlaceholder"
              @input="onSearchInput"
              @keyup.enter="submitSearch"
            />
            <button v-if="query" type="button" class="drawer-clear" @click="clearSearch">清空</button>
          </div>
          <div class="drawer-tools-right">
            <slot name="tools" />
          </div>
        </div>

        <div class="drawer-body">
          <Transition name="fade" mode="out-in">
          <div v-if="loading && !rows.length" key="loading" class="drawer-skeleton" aria-hidden="true">
            <div v-for="i in 8" :key="i" class="drawer-skeleton-row">
              <div class="skeleton-shimmer sk-col-wide"></div>
              <div class="skeleton-shimmer sk-col"></div>
              <div class="skeleton-shimmer sk-col"></div>
              <div class="skeleton-shimmer sk-col-narrow"></div>
            </div>
          </div>
          <div v-else-if="error" key="error" class="error-banner drawer-error" role="alert">{{ error }}</div>
          <EmptyState v-else-if="!rows.length" key="empty" compact title="暂无匹配数据" description="可尝试调整搜索关键词或筛选条件" />
          <table v-else key="table" class="data-table" :class="{ 'is-refetching': loading }">
            <thead>
              <tr>
                <th
                  v-for="col in columns"
                  :key="col.key"
                  :class="{ num: col.align === 'right' }"
                >{{ col.label }}</th>
                <th v-if="$slots['row-action']" class="drawer-action-col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, idx) in rows"
                :key="row.id ?? row.order_no ?? row.uid ?? row.school_id ?? row.merchant_no ?? idx"
                :class="{ 'row-click': rowClickable }"
                :tabindex="rowClickable ? 0 : undefined"
                @click="rowClickable && emit('rowClick', row)"
                @keydown.enter.self="rowClickable && emit('rowClick', row)"
              >
                <td
                  v-for="col in columns"
                  :key="col.key"
                  :title="cellText(col, row) !== '—' ? String(cellText(col, row)) : undefined"
                  :class="[
                    col.align === 'right' ? 'num' : '',
                    col.mono ? 'mono' : '',
                    col.className ? (typeof col.className === 'function' ? col.className(row) : col.className) : ''
                  ]"
                >{{ cellText(col, row) }}</td>
                <td v-if="$slots['row-action']" class="drawer-action-col">
                  <slot name="row-action" :row="row" />
                </td>
              </tr>
            </tbody>
          </table>
          </Transition>
        </div>

        <footer class="drawer-foot">
          <span class="mono drawer-total">共 {{ Number(total || 0).toLocaleString('zh-CN') }} 条</span>
          <div class="drawer-pager">
            <select class="btn-mini mono" aria-label="每页显示条数" :value="pageSize" :disabled="loading" @change="onSizeChange">
              <option :value="20">20 / 页</option>
              <option :value="50">50 / 页</option>
              <option :value="100">100 / 页</option>
            </select>
            <button type="button" class="btn-mini" :disabled="page <= 1 || loading" @click="goPage(page - 1)">上一页</button>
            <span class="mono drawer-page-info">{{ page }} / {{ totalPages() }}</span>
            <button type="button" class="btn-mini" :disabled="page >= totalPages() || loading" @click="goPage(page + 1)">下一页</button>
          </div>
        </footer>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.drawer-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-drawer);
  background: var(--backdrop-dim);
  backdrop-filter: blur(3px);
  -webkit-backdrop-filter: blur(3px);
  display: flex;
  justify-content: flex-end;
  pointer-events: auto;
  overscroll-behavior: contain;
}
.drawer-panel {
  max-width: 100vw;
  height: 100vh;
  height: 100dvh;
  background: var(--card-bg);
  border-left: 1px solid var(--border);
  box-shadow: var(--shadow-drawer);
  display: flex;
  flex-direction: column;
  overscroll-behavior: contain;
}
.drawer-error { margin: 12px 0; }
.drawer-action-col { text-align: right; white-space: nowrap; }
.drawer-skeleton { display: flex; flex-direction: column; gap: 12px; padding: 16px 0; }
.drawer-skeleton-row { display: flex; align-items: center; gap: 16px; height: 32px; }
.sk-col-wide { flex: 2; height: 12px; }
.sk-col { flex: 1; height: 12px; }
.sk-col-narrow { flex: 0.5; height: 12px; }
.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
}
.drawer-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-main);
}
.drawer-head p {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.drawer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}
.drawer-search {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 200px;
}
.drawer-search input {
  width: 100%;
  max-width: 300px;
  height: var(--control-h-sm);
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 0 10px;
  font-size: 12px;
  color: var(--text-main);
  outline: none;
}
.drawer-search input:focus-visible { border-color: var(--primary); box-shadow: var(--focus-ring); }
.drawer-clear {
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  cursor: pointer;
}
.drawer-clear:hover { color: var(--primary); }
.drawer-tools-right { display: flex; align-items: center; gap: 8px; }
.drawer-body {
  flex: 1;
  overflow: auto;
  padding: 0 20px;
  overscroll-behavior: contain;
}
.drawer-empty {
  padding: 48px 0;
  text-align: center;
  color: var(--text-muted);
  font-size: 12px;
}
.drawer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  border-top: 1px solid var(--border);
  background: var(--surface-subtle);
}
.drawer-total { font-size: 12px; color: var(--text-muted); }
.drawer-pager { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.drawer-page-info { font-size: 12px; color: var(--text-sub); min-width: 56px; text-align: center; }

@media (max-width: 768px) {
  .drawer-panel {
    width: 100% !important;
    max-width: 100vw;
    border-left: none;
  }
  .drawer-head,
  .drawer-toolbar,
  .drawer-foot {
    padding: 12px 14px;
  }
  .drawer-body {
    padding: 0 12px;
  }
  .drawer-foot {
    flex-wrap: wrap;
    gap: 8px;
    padding-bottom: calc(12px + env(safe-area-inset-bottom));
  }
  .drawer-search {
    flex: 1 1 100%;
    min-width: 0;
  }
  .drawer-search input {
    max-width: 100%;
    height: var(--control-h-md);
  }
  .drawer-tools-right {
    width: 100%;
    justify-content: flex-end;
  }
  /* 移动端抽屉表格：不挤压列宽，整表横向滑动 */
  .drawer-body .data-table {
    width: max-content;
    min-width: 100%;
  }
  .drawer-body .data-table th,
  .drawer-body .data-table td {
    white-space: nowrap;
    padding: 8px 10px;
  }
}
</style>
