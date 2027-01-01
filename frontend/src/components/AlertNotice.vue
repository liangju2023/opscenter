<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { request } from '../api/accounts'
import Icon from './Icon.vue'

const summary = ref<{active:number; recovered:number; pending:number}>()
const unavailable = ref(false)
let timer:number
let busy=false
async function refresh() {
  if (document.hidden || busy) return
  busy=true
  try {
    summary.value=await request('alerts/summary')
    unavailable.value=false
  } catch { unavailable.value=true }
  finally { busy=false }
}
onMounted(()=>{
  refresh()
  timer=window.setInterval(refresh,10000)
  document.addEventListener('visibilitychange',refresh)
})
onUnmounted(()=>{
  clearInterval(timer)
  document.removeEventListener('visibilitychange',refresh)
})
</script>

<template>
  <div role="status">
    <a v-if="unavailable || summary?.active || summary?.recovered" href="#alerts"
      class="wrap notice alert-banner" :class="{urgent:!unavailable && summary?.active}">
      <Icon name="bell" :size="17"/>
      <span v-if="unavailable">暂时无法更新主机告警</span>
      <span v-else-if="summary">
        <template v-if="summary.active">{{ summary.active }} 条主机告警未恢复，{{ summary.pending }} 条待认领</template>
        <template v-if="summary.recovered">{{ summary.active?' · ':'' }}{{ summary.recovered }} 条已恢复待确认</template>
      </span>
      <strong>查看告警</strong><Icon name="right" :size="15"/>
    </a>
  </div>
</template>

<style scoped>
.alert-banner { margin-top:16px; color:var(--accent); font-size:13px }
.alert-banner.urgent { color:var(--error); background:var(--danger-bg) }
.alert-banner strong { margin-left:auto; white-space:nowrap; font-weight:600 }
</style>
