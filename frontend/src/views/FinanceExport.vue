<script setup>
import { ref, computed, watch } from 'vue'
import { useStore, showToast } from '../store'
import Icon from '../components/Icon.vue'

const { state, launch } = useStore()
const splitByMonth = ref(true)
const launching = ref(false)
const ALL_LABEL = '【全部商户】（农行与连连双渠道）'
const selection = ref(ALL_LABEL)

const usingDefaultMerchants = computed(() => !(state.config?.finance_merchants || []).length)
const merchantItems = computed(() => {
  const list = state.config?.finance_merchants || []
  if (!list.length) {
    return [
      { merchant_name: '杭州贝乐文化传播有限公司', abc: true, llpay: true },
      { merchant_name: '杭州经纬图书有限公司', abc: true, llpay: true },
      { merchant_name: '湖州微笑教育科技有限公司', abc: true, llpay: true },
      { merchant_name: '浙江博学好少年教育科技发展有限公司', abc: false, llpay: true }
    ]
  }
  return list.map(m => ({
    merchant_name: m.merchant_name,
    abc: Boolean(m.abc_id),
    llpay: Boolean(m.llpay_id)
  }))
})

const merchantLabels = computed(() => merchantItems.value.map(m => {
  const ch = m.abc && m.llpay ? '农行 + 连连' : (m.abc ? '仅农行' : '仅连连')
  return `${m.merchant_name}（${ch}）`
}))
const financeOptions = computed(() => [ALL_LABEL, ...merchantLabels.value])

watch(financeOptions, (opts) => {
  if (!opts.includes(selection.value)) selection.value = ALL_LABEL
})

function selectMerchant(label) {
  selection.value = label
}
function isSelected(label) {
  return selection.value === label
}

async function run() {
  if (state.running || launching.value) return
  launching.value = true
  const ok = await launch('finance', {
    finance_selection: selection.value,
    split_by_month: splitByMonth.value
  })
  launching.value = false
  if (ok) showToast('财务对账导出任务已启动', 'info')
}

watch(() => state.running, (running, prev) => {
  if (prev && !running && state.activeTaskKind === 'finance') {
    if (state.lastSuccess === true) showToast('财务对账导出已完成', 'success')
    else if (state.lastSuccess === false) showToast('财务对账导出失败：' + (state.error || state.statusText || '请查看下方日志'), 'error', 4000)
  }
})
</script>

<template>
  <div class="report-form-wrap finance-compact">
    <div v-if="state.error" class="error-banner" role="alert">{{ state.error }}</div>
    <div class="finance-head">
      <div class="card-title"><Icon name="file" :size="16" />财务对账导出（固定商户）</div>
      <div class="finance-channels">
        <span class="tag active">农行订单流水明细</span>
        <span class="tag active">连连提款单明细</span>
        <span class="tag locked"><Icon name="lock" :size="12" />无数据留空目录</span>
      </div>
    </div>
    <div class="section-banner finance-banner">
      按固定商户清单导出双渠道明细；若某渠道在选定周期内无数据，自动建立空目录留痕。
    </div>
    <div v-if="usingDefaultMerchants" class="config-fallback-note" role="status">
      <Icon name="info" :size="13" />配置暂未加载，当前展示默认商户列表
    </div>

    <div class="info-grid">
      <div class="k">导出范围</div>
      <div class="v">
        <select v-model="selection" class="control-select" aria-label="导出范围">
          <option v-for="o in financeOptions" :key="o" :value="o">{{ o }}</option>
        </select>
      </div>

      <div class="k">拆分选项</div>
      <div class="v">
        <label class="check-row">
          <input type="checkbox" v-model="splitByMonth" />
          按月份拆分工作表（Sheet），附带全期月度汇总表与总计行
        </label>
      </div>

      <div class="k">固定商户</div>
      <div class="v">
        <div class="merchant-chips" role="group" aria-label="选择固定商户导出范围">
          <button
            type="button"
            class="merchant-chip chip-all"
            :class="{ selected: isSelected(ALL_LABEL) }"
            :aria-pressed="isSelected(ALL_LABEL)"
            @click="selectMerchant(ALL_LABEL)"
          >
            <span class="chip-top">
              <span class="chip-dots"><i class="dot-abc"></i><i class="dot-llpay"></i></span>
              <span class="chip-name">全部商户</span>
            </span>
            <span class="chip-sub">双渠道汇总</span>
          </button>
          <button
            v-for="(m, i) in merchantItems"
            :key="m.merchant_name"
            type="button"
            class="merchant-chip"
            :class="{ selected: isSelected(merchantLabels[i]) }"
            :aria-pressed="isSelected(merchantLabels[i])"
            @click="selectMerchant(merchantLabels[i])"
          >
            <span class="chip-top">
              <span class="chip-dots">
                <i v-if="m.abc" class="dot-abc" title="农行"></i>
                <i v-if="m.llpay" class="dot-llpay" title="连连"></i>
              </span>
              <span class="chip-name" :title="m.merchant_name">{{ m.merchant_name }}</span>
            </span>
            <span class="chip-sub">{{ m.abc && m.llpay ? '农行 + 连连' : (m.abc ? '仅农行' : '仅连连') }}</span>
          </button>
        </div>
      </div>
    </div>

    <div class="btn-group finance-btn-group">
      <button
        type="button"
        class="btn-primary"
        :disabled="state.running || launching"
        :aria-busy="state.running || launching"
        @click="run"
      >
        <Icon v-if="state.running || launching" name="spin" :size="14" class="spin-icon" />
        <Icon v-else name="play" :size="14" />
        {{ state.running || launching ? '导出中…' : '导出财务双渠道对账单' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.finance-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.finance-head .card-title { margin-bottom: 0; }
.finance-channels { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.finance-channels .tag { font-size: 11px; padding: 2px 7px; }
.finance-banner { font-size: 12px; padding: 0 0 8px; margin-bottom: 2px; }
.config-fallback-note {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--status-warn);
  background: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  border-radius: var(--radius-control);
  padding: 4px 10px;
  margin-bottom: 8px;
}
.finance-compact .info-grid :deep(.k),
.finance-compact .info-grid :deep(.v) { padding: 8px 0; }
.finance-compact .info-grid :deep(.k) { font-size: 13px; }
.finance-compact .control-select { height: var(--control-h-md); font-size: 13px; }
.finance-btn-group { margin-top: 6px; }
.merchant-chips {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
  width: 100%;
}
.merchant-chip {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 7px 10px;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--card-bg);
  color: var(--text-main);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms var(--ease-out-expo), box-shadow 160ms var(--ease-out-expo), transform 180ms var(--ease-out-expo), background 160ms var(--ease-out-expo);
}
.merchant-chip:hover {
  transform: translateY(-1px);
  border-color: var(--primary-border);
  box-shadow: var(--shadow-card-hover);
}
.merchant-chip.selected {
  border-color: var(--primary);
  background: var(--primary-soft);
  box-shadow: 0 0 0 2px var(--primary-soft);
}
.merchant-chip:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.chip-top { display: flex; align-items: center; gap: 6px; width: 100%; min-width: 0; }
.chip-dots { display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; }
.chip-dots i { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.dot-abc { background: var(--primary); box-shadow: 0 0 0 2px var(--primary-soft); }
.dot-llpay { background: var(--channel-llpay); box-shadow: 0 0 0 2px var(--channel-llpay-soft); }
.chip-name {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.35;
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chip-sub { font-size: 11px; color: var(--text-muted); }
.chip-all .chip-name { color: var(--primary); }
@media (max-width: 768px) {
  .info-grid .v { min-width: 0; }
  .control-select { width: 100%; max-width: 100%; min-width: 0; text-overflow: ellipsis; }
  .merchant-chips { grid-template-columns: 1fr; }
}
</style>
