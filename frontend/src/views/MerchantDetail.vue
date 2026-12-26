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

/** 根据 URL 中的 merchant 参数自动匹配并预填商户选项 */
function applyMerchantFromQuery() {
  const target = String(routeQuery.value.merchant || '').trim()
  if (!target || !state.merchants.length) return
  const exact = state.merchants.find(m => m === target)
  const both = state.merchants.find(m => m.includes(target) && m.includes('农行+连连'))
  const partial = state.merchants.find(m => m.includes(target))
  const picked = exact || both || partial
  if (picked) state.merchantSelection = picked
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
})

async function onRefreshMerchants() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    await refreshMerchants()
    showToast('商户列表已刷新', 'success')
  } finally {
    refreshing.value = false
  }
}

async function run() {
  if (state.running || launching.value) return
  launching.value = true
  const ok = await launch('detail', {
    merchant_name: state.merchantSelection || '【全部商户】 (导出两渠道所有商户)',
    merge: isSingleChannel.value ? false : merge.value,
    split_by_month: splitByMonth.value
  })
  launching.value = false
  if (ok) showToast('商户对账单导出任务已启动', 'info')
}

watch(() => state.running, (running, prev) => {
  if (prev && !running) {
    if (state.lastSuccess === true) showToast('商户对账单导出已完成', 'success')
    else if (state.error) showToast('商户对账单导出失败：' + state.error, 'error', 4000)
  }
})
</script>

<template>
  <div class="report-form-wrap">
    <div v-if="state.error" class="error-banner">{{ state.error }}</div>
    <div class="card-title"><Icon name="receipt" :size="16" />商户订单与提款明细对账</div>

    <div class="audit-formula" role="note" aria-label="核对公式">
      <span class="formula-tag mono">AUDIT FORMULA</span>
      <code>商户金额 + 1% 服务费 = 净额</code>
      <span class="formula-desc">逐笔核对交易、退款与提款</span>
    </div>

    <section class="form-zone">
      <div class="zone-head"><Icon name="users" :size="14" />导出范围与商户</div>
      <div class="info-grid">
        <div class="k">导出渠道</div>
        <div class="v">
          <span class="tag active">农行订单流水明细</span>
          <span class="tag active">连连提款单明细</span>
        </div>

        <div class="k">商户筛选</div>
        <div class="v field-inline">
          <SearchSelect
            v-model="state.merchantSelection"
            :options="state.merchants"
            all-label="【全部商户】 (导出两渠道所有商户)"
            placeholder="输入商户名或渠道（农行/连连）筛选..."
          />
          <button class="icon-btn" type="button" title="刷新商户列表" :disabled="refreshing" @click="onRefreshMerchants">
            <Icon name="refresh" :size="15" :class="{ 'spin-icon': refreshing }" />
          </button>
          <span class="form-note">{{ state.merchantStatus }}</span>
        </div>

        <div class="k">命名规则</div>
        <div class="v">
          <span class="tag">商户名（农行）</span>
          <span class="tag">商户名（连连）</span>
          <span class="tag">商户名（农行+连连）</span>
          <span class="form-note">同名商户按渠道分别列出；选「农行+连连」可一次导出并合并。</span>
        </div>
      </div>
    </section>

    <section class="form-zone">
      <div class="zone-head"><Icon name="file" :size="14" />Excel 结构与合并策略</div>
      <div class="info-grid">
        <div class="k">工作表选项</div>
        <div class="v">
          <label class="check-row">
            <input type="checkbox" v-model="splitByMonth" />
            按月份拆分工作表（Sheet），附带全期月度汇总表
          </label>
        </div>

        <div class="k">合并选项</div>
        <div class="v">
          <label class="check-row" :class="{ 'is-disabled': isSingleChannel }">
            <input type="checkbox" v-model="merge" :disabled="isSingleChannel" />
            合并同一商户的农行与连连明细至单个 Excel（保留原拆分文件）
          </label>
          <span v-if="mergeDisabledReason" class="merge-reason"><Icon name="info" :size="12" />{{ mergeDisabledReason }}</span>
        </div>
      </div>
    </section>

    <div class="btn-group">
      <button
        class="btn-primary"
        :disabled="state.running || launching"
        :aria-busy="state.running || launching"
        @click="run"
      >
        <Icon v-if="state.running || launching" name="spin" :size="14" class="spin-icon" />
        <Icon v-else name="play" :size="14" />
        {{ state.running || launching ? '导出中...' : '导出商户对账单 Excel' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.field-inline :deep(.ss-wrap) {
  flex: 1 1 200px;
  min-width: 0;
}
.audit-formula {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 14px 0 16px;
  padding: 11px 14px;
  border-radius: var(--radius-control);
  background: #0F172A;
  border: 1px solid #1E293B;
  color: #E2E8F0;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
}
.formula-tag {
  font-size: 10px;
  letter-spacing: 0.08em;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: rgba(34, 211, 238, 0.14);
  color: #67E8F9;
  font-weight: 600;
}
.audit-formula code {
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
  color: #67E8F9;
  letter-spacing: 0.01em;
}
.formula-desc { font-size: 11px; color: #94A3B8; margin-left: auto; }
.form-zone {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-control);
  padding: 12px 16px 4px;
  margin-bottom: 14px;
  background: var(--surface-subtle);
}
.zone-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-main);
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}
.form-zone .info-grid { margin-top: 2px; }
.check-row.is-disabled { opacity: 0.58; cursor: not-allowed; }
.merge-reason {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-basis: 100%;
  margin-top: 4px;
  padding: 6px 10px;
  border-radius: var(--radius-control);
  background: var(--status-warn-bg);
  color: var(--status-warn);
  font-size: 11px;
}
@media (max-width: 768px) {
  .formula-desc { margin-left: 0; flex-basis: 100%; }
}
</style>
