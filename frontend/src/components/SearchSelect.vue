<script>
let instanceSeq = 0
</script>
<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import Icon from './Icon.vue'
import { registerEscHandler } from '../composables/useScrollLock'

const props = defineProps({
  modelValue: { type: String, default: '' },
  options: { type: Array, default: () => [] }, // string[]
  allLabel: { type: String, default: '【全部商户】（导出两渠道所有商户）' },
  placeholder: { type: String, default: '输入关键词搜索' },
  emptyText: { type: String, default: '未找到匹配项' }
})
const emit = defineEmits(['update:modelValue'])

const uid = `ss-${++instanceSeq}`
const listboxId = `${uid}-listbox`
const rootRef = ref(null)
const triggerRef = ref(null)
const inputRef = ref(null)
const listRef = ref(null)
const open = ref(false)
const openUp = ref(false)
const keyword = ref('')
const activeIdx = ref(0)
let releaseEsc = null

function closeDropdown(refocus = true) {
  if (!open.value) return
  open.value = false
  if (refocus) nextTick(() => triggerRef.value && triggerRef.value.focus())
}

watch(open, (isOpen) => {
  if (isOpen) {
    if (!releaseEsc) releaseEsc = registerEscHandler(() => closeDropdown(true))
  } else if (releaseEsc) {
    releaseEsc()
    releaseEsc = null
  }
})

function updateDirection() {
  if (!rootRef.value) return
  const rect = rootRef.value.getBoundingClientRect()
  const below = window.innerHeight - rect.bottom
  openUp.value = below < 280 && rect.top > below
}

const displayText = computed(() => props.modelValue || props.allLabel)

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  const base = [{ value: '', label: props.allLabel }]
  const list = kw
    ? props.options.filter(o => String(o).toLowerCase().includes(kw))
    : props.options
  return base.concat(list.map(o => ({ value: o, label: o })))
})

watch(keyword, () => { activeIdx.value = 0 })
watch(activeIdx, () => {
  if (!open.value || !listRef.value) return
  nextTick(() => {
    const el = listRef.value?.querySelector('.ss-item.highlighted')
    if (el) el.scrollIntoView({ block: 'nearest' })
  })
})

function toggle() {
  if (!open.value) updateDirection()
  open.value = !open.value
  if (open.value) {
    keyword.value = ''
    activeIdx.value = Math.max(0, filtered.value.findIndex(x => x.value === props.modelValue))
    nextTick(() => inputRef.value && inputRef.value.focus())
  }
}

function select(val) {
  emit('update:modelValue', val)
  open.value = false
  keyword.value = ''
  nextTick(() => triggerRef.value && triggerRef.value.focus())
}

function onTriggerKeydown(e) {
  if (!open.value && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    e.preventDefault()
    toggle()
  }
}

function onKeydown(e) {
  if (!open.value) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    closeDropdown(true)
  } else if (e.key === 'ArrowDown') {
    e.preventDefault()
    activeIdx.value = Math.min(filtered.value.length - 1, activeIdx.value + 1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    activeIdx.value = Math.max(0, activeIdx.value - 1)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    if (keyword.value.trim() && filtered.value.length <= 1) return
    const item = filtered.value[activeIdx.value]
    if (item) select(item.value)
  }
}

function onDocClick(e) {
  if (open.value && rootRef.value && !rootRef.value.contains(e.target)) {
    open.value = false
  }
}

function onFocusOut(e) {
  if (open.value && rootRef.value && !rootRef.value.contains(e.relatedTarget)) {
    open.value = false
  }
}

onMounted(() => document.addEventListener('pointerdown', onDocClick))
onUnmounted(() => {
  document.removeEventListener('pointerdown', onDocClick)
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
})
</script>

<template>
  <div ref="rootRef" class="ss-wrap" @focusout="onFocusOut">
    <button
      ref="triggerRef"
      type="button"
      class="ss-trigger"
      :class="{ open, 'has-clear': Boolean(modelValue) }"
      aria-haspopup="listbox"
      :aria-controls="listboxId"
      :aria-expanded="open"
      @click="toggle"
      @keydown="onTriggerKeydown"
    >
      <span class="ss-text" :title="displayText">{{ displayText }}</span>
      <Icon name="chevron" :size="14" class="ss-arrow" :class="{ open }" />
    </button>
    <Transition name="fade">
      <button v-if="modelValue" type="button" class="ss-clear" title="恢复全部商户" aria-label="恢复全部商户" @click="select('')">×</button>
    </Transition>

    <Transition name="ss-pop">
      <div v-if="open" class="ss-panel" :class="{ 'open-up': openUp }">
        <div class="ss-search-box">
          <input
            ref="inputRef"
            v-model="keyword"
            type="text"
            role="combobox"
            aria-autocomplete="list"
            :aria-expanded="open"
            :aria-controls="listboxId"
            :aria-activedescendant="(keyword.trim() && filtered.length <= 1) || !filtered[activeIdx] ? undefined : `${uid}-opt-${activeIdx}`"
            :placeholder="placeholder"
            :aria-label="placeholder"
            @keydown="onKeydown"
          />
          <span class="ss-count mono">{{ filtered.length - 1 }}</span>
        </div>

        <div :id="listboxId" ref="listRef" class="ss-list" role="listbox" aria-label="商户选项">
          <div
            v-for="(item, idx) in filtered"
            :id="`${uid}-opt-${idx}`"
            :key="item.value || '__all__'"
            class="ss-item"
            role="option"
            :aria-selected="item.value === modelValue"
            :title="item.label"
            :class="{
              selected: item.value === modelValue,
              highlighted: idx === activeIdx
            }"
            @mouseenter="activeIdx = idx"
            @mousedown.prevent
            @click="select(item.value)"
          >
            {{ item.label }}
          </div>
          <div v-if="filtered.length <= 1 && keyword.trim()" class="ss-empty" role="status" aria-live="polite">
            {{ emptyText }}「{{ keyword.trim() }}」
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.ss-wrap {
  position: relative;
  flex: 1;
  min-width: 0;
  max-width: 440px;
}
.ss-trigger {
  width: 100%;
  height: var(--control-h-md);
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--card-bg);
  color: var(--text-main);
  padding: 0 32px 0 12px;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  text-align: left;
  transition: border-color 150ms var(--ease-out-expo);
}
.ss-trigger:hover,
.ss-trigger.open {
  border-color: var(--primary);
}
.ss-trigger.has-clear {
  padding-right: 56px;
}
.ss-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ss-clear {
  position: absolute;
  top: 50%;
  right: 28px;
  transform: translateY(-50%);
  width: 24px;
  height: 24px;
  border: none;
  background: transparent;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1;
  flex-shrink: 0;
  cursor: pointer;
  padding: 0;
  z-index: var(--z-sticky);
  transition: background 140ms var(--ease-out-expo), color 140ms var(--ease-out-expo), transform 120ms var(--ease-out-expo);
}
.ss-clear:hover {
  background: var(--border-subtle);
  color: var(--text-main);
}
.ss-clear:active {
  transform: translateY(-50%) scale(0.92);
}
.ss-arrow {
  position: absolute;
  top: 50%;
  right: 10px;
  margin-top: -7px;
  color: var(--text-muted);
  transform: rotate(90deg);
  transition: transform 150ms var(--ease-out-expo);
  flex-shrink: 0;
  pointer-events: none;
}
.ss-arrow.open {
  transform: rotate(-90deg);
}
.ss-panel {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: var(--z-popover);
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-pop);
  overflow: hidden;
}
.ss-panel.open-up {
  top: auto;
  bottom: calc(100% + 4px);
  transform-origin: bottom center;
}
.ss-pop-enter-active, .ss-pop-leave-active {
  transition: opacity 180ms var(--ease-out-expo), transform 180ms var(--ease-out-expo);
  transform-origin: top center;
}
.ss-pop-enter-from, .ss-pop-leave-to { opacity: 0; transform: scale(0.97) translateY(-4px); }
.ss-panel.open-up.ss-pop-enter-from, .ss-panel.open-up.ss-pop-leave-to { transform: scale(0.97) translateY(4px); }
.ss-search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--surface-subtle);
}
.ss-search-box input {
  flex: 1;
  min-width: 0;
  height: var(--control-h-sm);
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 0 10px;
  font-size: 12px;
  color: var(--text-main);
  background: var(--card-bg);
  outline: none;
}
.ss-search-box input:focus-visible {
  border-color: var(--primary);
  box-shadow: var(--focus-ring);
}
.ss-count {
  font-size: 11px;
  color: var(--text-muted);
  flex-shrink: 0;
  padding-right: 2px;
}
.ss-list {
  max-height: min(260px, 45dvh);
  overflow-y: auto;
  padding: 4px;
}
.ss-item {
  padding: 8px 10px;
  border-radius: var(--radius-control);
  font-size: 12px;
  color: var(--text-main);
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: background 120ms var(--ease-out-expo), color 120ms var(--ease-out-expo);
}
.ss-item.highlighted {
  background: var(--surface-subtle);
}
.ss-item.selected {
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 500;
}
.ss-empty {
  padding: 16px 10px;
  text-align: center;
  font-size: 12px;
  color: var(--text-muted);
}
@media (max-width: 768px) {
  .ss-wrap {
    max-width: 100%;
  }
}
</style>
