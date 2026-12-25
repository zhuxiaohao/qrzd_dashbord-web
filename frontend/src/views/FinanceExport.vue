<script setup>
import { ref, computed } from 'vue'
import { useStore } from '../store'
import Icon from '../components/Icon.vue'

const { state, launch } = useStore()
const splitByMonth = ref(true)
const launching = ref(false)
const selection = ref('【全部商户】(农行与连连双渠道)')

const merchantLabels = computed(() => {
  const list = state.config?.finance_merchants || []
  if (!list.length) {
    return [
      '杭州贝乐文化传播有限公司（农行+连连）',
      '杭州经纬图书有限公司（农行+连连）',
      '湖州微笑教育科技有限公司（农行+连连）',
      '浙江博学好少年教育科技发展有限公司（仅连连）'
    ]
  }
  return list.map(m => {
    const ch = m.abc_id && m.llpay_id ? '农行+连连' : (m.abc_id ? '仅农行' : '仅连连')
    return `${m.merchant_name}（${ch}）`
  })
})

const financeOptions = computed(() => ['【全部商户】(农行与连连双渠道)', ...merchantLabels.value])

async function run() {
  if (state.running || launching.value) return
  launching.value = true
  await launch('finance', {
    finance_selection: selection.value,
    split_by_month: splitByMonth.value
  })
  launching.value = false
}
</script>

<template>
  <div class="report-form-wrap">
    <div v-if="state.error" class="error-banner">{{ state.error }}</div>
    <div class="card-title"><Icon name="file" :size="16" />财务账单对账导出（固定商户）</div>
      <div class="section-banner">
        按财务固定商户清单导出农行订单流水与连连提款单明细；若某渠道在选定周期内无数据，自动建立空目录留痕。
      </div>

      <div class="info-grid">
        <div class="k">覆盖渠道</div>
        <div class="v">
          <span class="tag active">农行订单流水</span>
          <span class="tag active">连连提款单明细</span>
          <span class="tag locked"><Icon name="lock" :size="12" />无数据保留空目录</span>
        </div>

        <div class="k">导出范围</div>
        <div class="v">
          <select v-model="selection" class="control-select">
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
          <span v-for="m in merchantLabels" :key="m" class="tag">{{ m }}</span>
        </div>
      </div>

      <div class="btn-group">
        <button class="btn-primary" :disabled="state.running || launching" @click="run">
          <Icon name="play" :size="14" />导出财务双渠道对账单
        </button>
      </div>
  </div>
</template>

<style scoped>
@media (max-width: 768px) {
  .info-grid .v { min-width: 0; }
  .control-select { width: 100%; max-width: 100%; min-width: 0; text-overflow: ellipsis; }
  .tag { max-width: 100%; white-space: normal; word-break: break-word; line-height: 1.4; }
}
</style>
