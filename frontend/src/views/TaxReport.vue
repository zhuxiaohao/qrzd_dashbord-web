<script setup>
import { ref } from 'vue'
import { useStore } from '../store'
import Icon from '../components/Icon.vue'

const { state, launch } = useStore()
const launching = ref(false)

async function run(mode) {
  if (state.running || launching.value) return
  launching.value = true
  await launch('tax', { mode })
  launching.value = false
}
</script>

<template>
  <div class="report-form-wrap">
    <div v-if="state.error" class="error-banner">{{ state.error }}</div>

    <div class="card">
      <div class="card-title"><Icon name="shield" :size="16" />涉税信息报送（身份与收入表）</div>
      <div class="section-banner">
        提取选定周期内双渠道商户档案与交易汇总数据，按税务报送字段去重并生成标准 GBK 编码 CSV 文件。
      </div>

      <div class="info-grid">
        <div class="k">覆盖渠道</div>
        <div class="v">
          <span class="tag active">中国农业银行</span>
          <span class="tag active">连连支付</span>
          <span class="tag locked"><Icon name="lock" :size="12" />双渠道全量</span>
        </div>
        <div class="k">报送表格</div>
        <div class="v">
          <span class="tag">平台经营者身份信息表</span>
          <span class="tag">平台经营者收入信息表</span>
        </div>
        <div class="k">导出规则</div>
        <div class="v">
          <span class="form-note">执行「生成并合并全量报送表」将依次生成农行、连连身份与收入表，并自动去重合并为最终报送 CSV。</span>
        </div>
      </div>

      <div class="btn-group">
        <button class="btn-primary" :disabled="state.running || launching" @click="run('all')">
          <Icon name="play" :size="14" />生成并合并全量报送表
        </button>
        <button class="btn-outline" :disabled="state.running || launching" @click="run('abc')">仅生成农行税表</button>
        <button class="btn-outline" :disabled="state.running || launching" @click="run('ll')">仅生成连连税表</button>
        <button class="btn-outline" :disabled="state.running || launching" @click="run('merge')">仅合并现有表格</button>
      </div>
    </div>
  </div>
</template>
