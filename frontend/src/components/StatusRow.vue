<script setup lang="ts">
import type { Result } from '../api/status'

defineProps<{ name: string; detail: string; status: Result }>()
const labels = { ok: '正常', failed: '未就绪', unknown: '无法确认', checking: '检查中' }
</script>

<template>
  <li>
    <div><strong>{{ name }}</strong><small>{{ detail }}</small></div>
    <span class="state" :class="status">{{ labels[status] }}</span>
  </li>
</template>
