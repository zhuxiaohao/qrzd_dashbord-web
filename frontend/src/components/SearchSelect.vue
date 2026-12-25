<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import Icon from './Icon.vue'

const props = defineProps({
  modelValue: { type: String, default: '' },
  options: { type: Array, default: () => [] }, // string[]
  allLabel: { type: String, default: '【全部商户】 (导出两渠道所有商户)' },
  placeholder: { type: String, default: '输入关键字搜索...' }
})
const emit = defineEmits(['update:modelValue'])

const rootRef = ref(null)
const inputRef = ref(null)
const open = ref(false)
const openUp = ref(false)
const keyword = ref('')
const activeIdx = ref(0)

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
}

function onKeydown(e) {
  if (!open.value) return
  if (e.key === 'Escape') {
    open.value = false
  } else if (e.key === 'ArrowDown') {
    e.preventDefault()
    activeIdx.value = Math.min(filtered.value.length - 1, activeIdx.value + 1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    activeIdx.value = Math.max(0, activeIdx.value - 1)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    const item = filtered.value[activeIdx.value]
    if (item) select(item.value)
  }
}

function onDocClick(e) {
  if (open.value && rootRef.value && !rootRef.value.contains(e.target)) {
    open.value = false
  }
}

onMounted(() => document.addEventListener('pointerdown', onDocClick))
onUnmounted(() => document.removeEventListener('pointerdown', onDocClick))
</script>

<template>
  <div ref="rootRef" class="ss-wrap">
    <button
      type="button"
      class="ss-trigger"
      :class="{ open }"
      @click="toggle"
    >
      <span class="ss-text" :title="displayText">{{ displayText }}</span>
      <span v-if="modelValue" class="ss-clear" title="恢复全部商户" @click.stop="select('')">×</span>
      <Icon name="chevron" :size="14" class="ss-arrow" :class="{ open }" />
    </button>

    <div v-if="open" class="ss-panel" :class="{ 'open-up': openUp }">
      <div class="ss-search-box">
        <input
          ref="inputRef"
          v-model="keyword"
          type="text"
          :placeholder="placeholder"
          @keydown="onKeydown"
        />
        <span class="ss-count mono">{{ filtered.length - 1 }}</span>
      </div>

      <div class="ss-list">
        <div
          v-for="(item, idx) in filtered"
          :key="item.value || '__all__'"
          class="ss-item"
          :class="{
            selected: item.value === modelValue,
            highlighted: idx === activeIdx
          }"
          @mouseenter="activeIdx = idx"
          @click="select(item.value)"
        >
          {{ item.label }}
        </div>
        <div v-if="filtered.length <= 1 && keyword.trim()" class="ss-empty">
          未找到匹配「{{ keyword.trim() }}」的商户
        </div>
      </div>
    </div>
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
  height: 36px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--card-bg);
  color: var(--text-main);
  padding: 0 10px 0 12px;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s;
}
.ss-trigger:hover,
.ss-trigger.open {
  border-color: var(--primary);
}
.ss-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ss-clear {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1;
  flex-shrink: 0;
}
.ss-clear:hover {
  background: var(--border-subtle);
  color: var(--text-main);
}
.ss-arrow {
  color: var(--text-muted);
  transform: rotate(90deg);
  transition: transform 0.15s;
  flex-shrink: 0;
}
.ss-arrow.open {
  transform: rotate(-90deg);
}
.ss-panel {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 60;
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-pop);
  overflow: hidden;
}
.ss-panel.open-up {
  top: auto;
  bottom: calc(100% + 4px);
}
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
  height: 30px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 0 10px;
  font-size: 12px;
  color: var(--text-main);
  background: var(--card-bg);
  outline: none;
}
.ss-search-box input:focus {
  border-color: var(--primary);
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
  font-size: 12.5px;
  color: var(--text-main);
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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
