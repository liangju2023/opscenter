<script setup lang="ts">
import { labels, type Result } from '../api/status'
import Icon from './Icon.vue'
defineProps<{ status?: Result }>()
</script>
<template>
  <span :class="['badge', status]">
    <i v-if="status"><Icon :name="status==='ok' ? 'check' : status==='failed' ? 'alert' : 'unknown'" :size="11" /></i>
    {{ status ? labels[status] : '检查中' }}
  </span>
</template>
