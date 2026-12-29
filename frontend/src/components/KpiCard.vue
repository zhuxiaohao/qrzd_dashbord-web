<script setup>
import { computed } from 'vue'
import Icon from './Icon.vue'
import { useCountUp } from '../composables/useCountUp'

const props = defineProps({
  label: { type: String, default: '' },
  value: { type: [Number, String], default: 0 },
  prefix: { type: String, default: '' },
  unit: { type: String, default: '' },
  decimals: { type: Number, default: 0 },
  delta: { type: [Number, String, null], default: null },
  deltaLabel: { type: String, default: '' },
  invertDelta: { type: Boolean, default: false },
  badge: { type: String, default: '' },
  badgeTone: { type: String, default: 'neutral' },
  tone: { type: String, default: 'default' },
  caption: { type: String, default: '' },
  icon: { type: String, default: '' },
  danger: { type: Boolean, default: false },
  interactive: { type: Boolean, default: false },
  active: { type: Boolean, default: false },
  pulse: { type: Boolean, default: false },
  staggerIndex: { type: Number, default: 0 }
})
const emit = defineEmits(['click'])

const animated = useCountUp(
  () => (typeof props.value === 'number' ? props.value : NaN),
  { decimals: () => props.decimals }
)

const displayValue = computed(() => {
  if (typeof props.value !== 'number' || !Number.isFinite(props.value)) {
    return `${props.prefix}${typeof props.value === 'string' && props.value !== '' ? props.value : '-'}${props.unit}`
  }
  const n = Number(animated.value)
  const text = Number.isFinite(n)
    ? n.toLocaleString('zh-CN', {
        minimumFractionDigits: props.decimals,
        maximumFractionDigits: props.decimals
      })
    : '-'
  return `${props.prefix}${text}${props.unit}`
})

const deltaInfo = computed(() => {
  if (props.delta === null || props.delta === undefined || props.delta === '') return null
  let text
  let direction = 0
  if (typeof props.delta === 'number') {
    const n = Number(props.delta)
    if (!Number.isFinite(n)) return null
    const abs = Math.abs(n)
    const rounded = Number(abs.toFixed(1))
    direction = rounded === 0 ? 0 : (n > 0 ? 1 : -1)
    text = `${direction > 0 ? '+' : direction < 0 ? '-' : ''}${rounded.toFixed(1)}%`
  } else {
    text = String(props.delta)
    const signMatch = text.match(/([+-])\s*(\d+(?:\.\d+)?)\s*%?/)
    if (signMatch) {
      const mag = Number(Math.abs(parseFloat(signMatch[2])).toFixed(1))
      direction = mag === 0 ? 0 : (signMatch[1] === '+' ? 1 : -1)
    } else {
      const parsed = parseFloat(text.replace(/[^0-9.+-]/g, ''))
      if (Number.isFinite(parsed) && Number(Math.abs(parsed).toFixed(1)) === 0) direction = 0
      else if (/下降|减少|降低|跌|流失/.test(text)) direction = -1
      else if (/上升|增加|增长|涨|恢复/.test(text)) direction = 1
    }
  }
  // 默认上升为好（绿），下降为差（红）；invertDelta 用于退款率等指标反转极性
  const good = props.invertDelta ? direction <= 0 : direction >= 0
  const tone = direction === 0 ? 'flat' : (good ? 'up' : 'down')
  return { text, tone }
})
</script>

<template>
  <div
    class="kpi-card kpi-card-pro stagger-in"
    :class="[
      tone && tone !== 'default' ? 'tone-' + tone : '',
      {
        'is-interactive': interactive,
        'is-active': active,
        'is-danger': danger,
        'is-pulse': pulse
      }
    ]"
    :style="{ '--i': staggerIndex }"
    :role="interactive ? 'button' : undefined"
    :tabindex="interactive ? 0 : undefined"
    :aria-pressed="interactive ? active : undefined"
    @click="interactive && emit('click')"
    @keydown.enter.prevent="interactive && emit('click')"
    @keydown.space.prevent="interactive && emit('click')"
  >
    <div class="kpi-top">
      <div class="kpi-label-wrap">
        <span v-if="pulse" class="danger-dot" aria-hidden="true"></span>
        <Icon v-else-if="icon" :name="icon" :size="15" />
        <span class="kpi-label">{{ label }}</span>
      </div>
      <span
        v-if="badge"
        class="kpi-badge"
        :class="'badge-' + badgeTone"
      >{{ badge }}</span>
    </div>
    <div class="kpi-value" :title="displayValue">{{ displayValue }}</div>
    <div v-if="deltaInfo || caption" class="kpi-foot">
      <span v-if="deltaInfo" class="kpi-delta" :class="deltaInfo.tone">
        <span v-if="deltaInfo.tone === 'up'">▲</span>
        <span v-else-if="deltaInfo.tone === 'down'">▼</span>
        {{ deltaInfo.text }}
      </span>
      <span v-if="deltaLabel" class="kpi-delta-label">{{ deltaLabel }}</span>
      <span v-if="caption" class="kpi-caption">{{ caption }}</span>
    </div>
    <slot />
  </div>
</template>

<style scoped>
.kpi-card-pro {
  position: relative;
  box-shadow: var(--shadow-card);
  transition: transform 220ms var(--ease-out-expo), box-shadow 220ms var(--ease-out-expo), border-color 160ms var(--ease-out-expo);
}
.kpi-top { white-space: nowrap; }
.kpi-label-wrap { min-width: 0; white-space: nowrap; }
.kpi-label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kpi-badge {
  flex-shrink: 0;
  font-size: 10px;
  font-weight: 500;
  padding: 2px 7px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
  line-height: 1.4;
}
.badge-ok { background: var(--status-ok-bg); color: var(--status-ok); }
.badge-warn { background: var(--status-warn-bg); color: var(--status-warn); }
.badge-err { background: var(--status-err-bg); color: var(--status-err); }
.badge-info { background: var(--primary-soft); color: var(--primary); }
.badge-neutral { background: var(--surface-hover); color: var(--text-muted); }
.kpi-foot {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.5;
}
.kpi-delta {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  font-size: 11px;
  white-space: nowrap;
}
.kpi-delta.up { color: var(--status-ok); }
.kpi-delta.down { color: var(--status-err); }
.kpi-delta.flat { color: var(--text-muted); }
.kpi-delta-label { color: var(--text-muted); font-size: 11px; white-space: nowrap; }
.kpi-caption { color: var(--text-muted); font-size: 11px; }
.is-interactive { cursor: pointer; }
.is-interactive:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-card-hover);
  border-color: var(--primary-border);
}
.is-active {
  border-color: var(--status-err);
  box-shadow: 0 0 0 2px rgba(220, 38, 38, 0.14), var(--shadow-card-hover);
}
.is-danger::before {
  content: '';
  position: absolute;
  left: 0;
  top: 12px;
  bottom: 12px;
  width: 3px;
  border-radius: 0 var(--radius-xs) var(--radius-xs) 0;
  background: var(--status-err);
}
.is-interactive:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.tone-primary .kpi-value { color: var(--primary); }
.tone-ok .kpi-value { color: var(--status-ok); }
.tone-warn .kpi-value { color: var(--status-warn); }
.tone-err .kpi-value { color: var(--status-err-text); }
.tone-neutral .kpi-value { color: var(--text-sub); }
</style>
