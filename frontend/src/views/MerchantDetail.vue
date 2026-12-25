<script setup>
import { ref, watch } from 'vue'
import { useStore } from '../store'
import { useRouteState } from '../composables/useRouteState'
import Icon from '../components/Icon.vue'
import SearchSelect from '../components/SearchSelect.vue'

const { state, launch, refreshMerchants } = useStore()
const { routeQuery } = useRouteState()
const merge = ref(true)
const splitByMonth = ref(true)
const launching = ref(false)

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

async function run() {
  if (state.running || launching.value) return
  launching.value = true
  await launch('detail', {
    merchant_name: state.merchantSelection || '【全部商户】 (导出两渠道所有商户)',
    merge: merge.value,
    split_by_month: splitByMonth.value
  })
  launching.value = false
}
</script>

<template>
  <div class="report-form-wrap">
    <div v-if="state.error" class="error-banner">{{ state.error }}</div>
    <div class="card-title"><Icon name="receipt" :size="16" />商户订单与提款明细对账</div>
      <div class="section-banner">
        导出逐笔订单交易、退款、商户金额与 1% 平台服务费（严格满足商户金额 + 服务费 = 净额）。
      </div>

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
          <button class="icon-btn" type="button" title="刷新商户列表" @click="refreshMerchants">
            <Icon name="refresh" :size="15" />
          </button>
          <span class="form-note">{{ state.merchantStatus }}</span>
        </div>

        <div class="k">工作表选项</div>
        <div class="v">
          <label class="check-row">
            <input type="checkbox" v-model="splitByMonth" />
            按月份拆分工作表（Sheet），附带全期月度汇总表
          </label>
        </div>

        <div class="k">合并选项</div>
        <div class="v">
          <label class="check-row">
            <input type="checkbox" v-model="merge" />
            合并同一商户的农行与连连明细至单个 Excel（保留原拆分文件）
          </label>
        </div>

        <div class="k">命名规则</div>
        <div class="v">
          <span class="tag">商户名（农行）</span>
          <span class="tag">商户名（连连）</span>
          <span class="tag">商户名（农行+连连）</span>
          <span class="form-note">同名商户按渠道分别列出；选「农行+连连」可一次导出并合并。</span>
        </div>
      </div>

      <div class="btn-group">
        <button class="btn-primary" :disabled="state.running || launching" @click="run">
          <Icon name="play" :size="14" />导出商户对账单 Excel
        </button>
      </div>
  </div>
</template>

<style scoped>
.field-inline :deep(.ss-wrap) {
  flex: 1 1 200px;
  min-width: 0;
}
</style>
