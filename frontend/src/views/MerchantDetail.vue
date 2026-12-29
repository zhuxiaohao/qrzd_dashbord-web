<script setup>
import { ref, computed, watch } from 'vue'
import { useStore, showToast } from '../store'
import { useRouteState } from '../composables/useRouteState'
import Icon from '../components/Icon.vue'
import SearchSelect from '../components/SearchSelect.vue'

const { state, launch, refreshMerchants } = useStore()
const { routeQuery } = useRouteState()
const merge = ref(true)
const splitByMonth = ref(true)
const launching = ref(false)
const refreshing = ref(false)

/** 根据 URL 中的 merchant 参数自动匹配并预填商户选项（不覆盖用户手动切换） */
let appliedQueryMerchant = null
function applyMerchantFromQuery() {
  const target = String(routeQuery.value.merchant || '').trim()
  if (!target) {
    appliedQueryMerchant = null
    return
  }
  if (!state.merchants.length || appliedQueryMerchant === target) return
  const exact = state.merchants.find(m => m === target)
  const both = state.merchants.find(m => m.includes(target) && m.includes('农行+连连'))
  const partial = state.merchants.find(m => m.includes(target))
  const picked = exact || both || partial
  if (picked) {
    state.merchantSelection = picked
    appliedQueryMerchant = target
  }
}
watch([() => state.merchants, () => routeQuery.value.merchant], applyMerchantFromQuery, { immediate: true })

const isSingleChannel = computed(() => {
  const sel = String(state.merchantSelection || '')
  return /仅农行|仅连连/.test(sel) && !/农行\+连连/.test(sel)
})
const mergeDisabledReason = computed(() => {
  if (!isSingleChannel.value) return ''
  const channel = /仅农行/.test(state.merchantSelection) ? '农行' : '连连'
  return `当前商户仅有${channel}单渠道数据，不存在双渠道合并对象，已自动禁用双渠道合并。`
})
watch(isSingleChannel, (single) => {
  if (single) merge.value = false
}, { immediate: true })

async function onRefreshMerchants() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    const ok = await refreshMerchants()
    if (ok) showToast('商户列表已刷新', 'success')
    else showToast('商户列表刷新失败，请稍后重试', 'error')
  } finally {
    refreshing.value = false
  }
}

async function run() {
  if (state.running || launching.value) return
  launching.value = true
  const ok = await launch('detail', {
    merchant_name: state.merchantSelection || '【全部商户】（导出两渠道所有商户）',
    merge: isSingleChannel.value ? false : merge.value,
    split_by_month: splitByMonth.value
  })
  launching.value = false
  if (ok) showToast('商户对账单导出任务已启动', 'info')
}

watch(() => state.running, (running, prev) => {
  if (prev && !running && state.activeTaskKind === 'detail') {
    if (state.lastSuccess === true) showToast('商户对账单导出已完成', 'success')
    else if (state.lastSuccess === false) showToast('商户对账单导出失败：' + (state.error || state.statusText || '请查看下方日志'), 'error', 4000)
  }
})
</script>

<template>
  <div class="report-form-wrap detail-compact">
    <div v-if="state.error" class="error-banner" role="alert">{{ state.error }}</div>
    <div class="detail-head">
      <div class="card-title"><Icon name="receipt" :size="16" />商户订单与提款明细对账</div>
      <div class="detail-channels">
        <span class="tag active">农行订单流水明细</span>
        <span class="tag active">连连提款单明细</span>
      </div>
    </div>

    <div class="audit-formula" role="note" aria-label="核对公式">
      <span class="formula-tag">核对公式</span>
      <code>商户金额 + 1% 服务费 = 净额</code>
      <span class="formula-desc">逐笔核对交易、退款与提款</span>
    </div>

    <section class="form-zone">
      <div class="info-grid">
        <div class="k">商户筛选</div>
        <div class="v detail-merchant-v">
          <div class="field-inline">
            <SearchSelect
              v-model="state.merchantSelection"
              :options="state.merchants"
              all-label="【全部商户】（导出两渠道所有商户）"
              placeholder="输入商户名或渠道（农行/连连）筛选"
            />
            <button class="icon-btn" type="button" title="刷新商户列表" :disabled="refreshing" @click="onRefreshMerchants">
              <Icon name="refresh" :size="15" :class="{ 'spin-icon': refreshing }" />
            </button>
          </div>
          <span class="form-note detail-status-note">{{ state.merchantStatus }}</span>
        </div>

        <div class="k">导出规则</div>
        <div class="v">
          <span class="form-note detail-rule-line">命名：<b>商户名（农行）</b> / <b>（连连）</b> / <b>（农行+连连）</b>，同名按渠道区分，选「农行+连连」可一次导出并合并。</span>
        </div>

        <div class="k">表格选项</div>
        <div class="v detail-checks">
          <label class="check-row">
            <input type="checkbox" v-model="splitByMonth" />
            按月份拆分工作表（Sheet），附带全期月度汇总表
          </label>
          <label class="check-row" :class="{ 'is-disabled': isSingleChannel }">
            <input type="checkbox" v-model="merge" :disabled="isSingleChannel" />
            合并同一商户的农行与连连明细至单个 Excel（保留原拆分文件）
          </label>
          <span v-if="mergeDisabledReason" class="merge-reason"><Icon name="info" :size="12" />{{ mergeDisabledReason }}</span>
        </div>
      </div>
    </section>

    <div class="btn-group detail-btn-group">
      <button
        type="button"
        class="btn-primary"
        :disabled="state.running || launching"
        :aria-busy="state.running || launching"
        @click="run"
      >
        <Icon v-if="state.running || launching" name="spin" :size="14" class="spin-icon" />
        <Icon v-else name="play" :size="14" />
        {{ state.running || launching ? '导出中…' : '导出商户对账单 Excel' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.detail-head .card-title { margin-bottom: 0; }
.detail-channels { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.detail-channels .tag { font-size: 11px; padding: 2px 8px; }
.field-inline { display: flex; align-items: center; gap: 8px; width: 100%; }
.field-inline :deep(.ss-wrap) {
  flex: 1 1 200px;
  min-width: 0;
}
.detail-merchant-v { flex-direction: column; align-items: stretch; gap: 4px; }
.detail-status-note { font-size: 12px; line-height: 1.4; }
.detail-rule-line { font-size: 12px; line-height: 1.5; }
.detail-rule-line b { color: var(--text-sub); font-weight: 500; }
.detail-checks { flex-direction: column; align-items: flex-start; gap: 6px; }
.audit-formula {
  display: flex;
  align-items: center;
  gap: 4px 8px;
  flex-wrap: wrap;
  margin: 0 0 10px;
  padding: 7px 10px;
  border-radius: var(--radius-control);
  background: var(--dark-bg);
  border: 1px solid var(--dark-border);
  color: var(--dark-text);
  box-shadow: var(--dark-inset-highlight);
}
.formula-tag {
  font-size: 11px;
  letter-spacing: 0.08em;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--accent-cyan-soft);
  color: var(--accent-cyan-text);
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}
.audit-formula code {
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-cyan-text);
  letter-spacing: 0.01em;
  white-space: nowrap;
}
.formula-desc { font-size: 11px; color: var(--dark-text-muted); margin-left: auto; white-space: nowrap; }
.form-zone {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-control);
  padding: 2px 14px;
  margin-bottom: 10px;
  background: var(--surface-subtle);
}
.detail-compact .info-grid :deep(.k),
.detail-compact .info-grid :deep(.v) { padding: 8px 0; }
.detail-compact .info-grid :deep(.k) { font-size: 13px; }
.detail-btn-group { margin-top: 2px; }
.check-row.is-disabled { opacity: 0.58; cursor: not-allowed; }
.merge-reason {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-basis: 100%;
  margin-top: 2px;
  padding: 5px 9px;
  border-radius: var(--radius-control);
  background: var(--status-warn-bg);
  color: var(--status-warn);
  font-size: 11px;
}
@media (max-width: 768px) {
  .audit-formula { flex-wrap: wrap; }
  .formula-desc { margin-left: 0; flex-basis: 100%; }
}
</style>
