<script setup>
import { ref } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { openOutputDir } = useStore()
const toast = ref('')

async function open(category) {
  const res = await openOutputDir(category)
  toast.value = res.ok ? '已打开目录' : (res.msg || '目标目录尚未生成')
  setTimeout(() => { toast.value = '' }, 2600)
}
</script>

<template>
  <div v-if="toast" class="bottom-bar">
    <span style="font-size:12px;color:var(--primary)">{{ toast }}</span>
  </div>
</template>
