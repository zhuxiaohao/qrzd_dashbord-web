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
    <div class="card-title"><Icon name="shield" :size="16" />涉税信息报送（身份与收入表）</div>
    <p class="tax-summary">
      覆盖 <b>农行、连连</b> 双渠道全量，输出 <b>身份信息表</b> 与 <b>收入信息表</b>（GBK CSV）；全量生成时自动依次拉取两渠道并去重合并为最终报送文件。
    </p>
    <div class="btn-group tax-actions">
      <div class="tax-actions-primary">
        <button class="btn-primary" :disabled="state.running || launching" @click="run('all')">
          <Icon name="play" :size="14" />生成并合并全量报送表
        </button>
      </div>
      <div class="tax-actions-secondary">
        <button class="btn-outline" :disabled="state.running || launching" @click="run('abc')">仅生成农行税表</button>
        <button class="btn-outline" :disabled="state.running || launching" @click="run('ll')">仅生成连连税表</button>
        <button class="btn-outline" :disabled="state.running || launching" @click="run('merge')">仅合并现有表格</button>
      </div>
    </div>
  </div>
</template>
