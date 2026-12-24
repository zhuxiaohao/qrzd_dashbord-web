<script setup>
import { ref } from 'vue'

const toast = ref('')
</script>

<template>
  <div v-if="toast" class="bottom-bar">
    <span style="font-size:12px;color:var(--primary)">{{ toast }}</span>
  </div>
</template>
