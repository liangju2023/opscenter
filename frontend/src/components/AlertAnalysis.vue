<script setup lang="ts">
import { computed, ref } from 'vue'
import { request } from '../api/accounts'
import type { Analysis, Detail } from '../api/alerts'
import Icon from './Icon.vue'

const props=defineProps<{detail:Detail; admin:boolean}>()
const result=ref<Analysis>()
const loading=ref(false)
const error=ref('')
const stale=computed(()=>result.value && (result.value.version!==props.detail.version || result.value.last_hit!==props.detail.last_hit))
async function analyze() {
  if (loading.value) return
  loading.value=true
  error.value=''
  try { result.value=await request<Analysis>('ai/analyze',{alert_id:props.detail.id}) }
  catch(e) { error.value=(e as Error).message }
  finally { loading.value=false }
}
</script>

<template>
  <aside class="diagnosis">
    <details>
      <summary>现场数据与排查建议 <Icon name="down" :size="15"/></summary>
      <ul><li v-for="(text,key) in detail.facts" :key="key">{{ text }}</li></ul>
    </details>
    <p>{{ detail.check }}</p>
    <template v-if="admin && detail.analysis_enabled">
      <div class="analysis-launch">
        <small>仅发送脱敏指标和事件统计，结果仅供参考。</small>
        <button class="secondary" :disabled="loading" @click="analyze">
          <Icon :name="loading?'refresh':'pulse'" :class="{spinning:loading}" :size="16"/>
          {{ loading?'分析中…':result?'重新分析':'AI 分析告警' }}
        </button>
      </div>
      <p v-if="error" class="failure" role="alert">{{ error }}</p>
      <div v-if="result" class="inference" aria-live="polite">
        <small v-if="stale" class="failure">告警状态或数值已更新，以下为上一次分析。</small>
        <strong>模型摘要</strong><p>{{ result.summary }}</p>
        <strong>可能原因与依据</strong>
        <p v-if="!result.possible_causes.length">现有数据不足以推断原因。</p>
        <div v-for="(cause,i) in result.possible_causes" :key="i">
          <p>{{ cause.reason }}</p>
          <ul><li v-for="text in cause.evidence" :key="text">{{ text }}</li></ul>
        </div>
        <template v-if="result.suggested_checks.length">
          <strong>建议检查</strong>
          <ol><li v-for="(text,i) in result.suggested_checks" :key="i">{{ text }}</li></ol>
        </template>
        <template v-if="result.missing_information.length">
          <strong>还需补充</strong><p>{{ result.missing_information.join('、') }}</p>
        </template>
        <small>{{ result.model }} · {{ result.request_id }}</small>
      </div>
    </template>
  </aside>
</template>

<style scoped>
.diagnosis { padding:14px; border:1px solid var(--line); border-radius:12px; background:var(--subtle); margin:18px 0; font-size:13px; color:var(--text) }
.diagnosis summary,.analysis-launch { display:flex; align-items:center; gap:8px; justify-content:space-between }
.diagnosis summary { color:var(--ink); font-weight:600; font-size:14px; cursor:pointer; margin-bottom:6px }
.diagnosis summary::-webkit-details-marker { display:none }
.diagnosis details[open] svg { transform:rotate(180deg) }
.diagnosis ul,.diagnosis ol { padding-left:18px; margin:6px 0; line-height:1.7 }
.analysis-launch { padding-top:12px; margin-top:12px; border-top:1px solid var(--line); flex-wrap:wrap }
.diagnosis small { font-size:12px; color:var(--muted) }
.diagnosis .failure { color:var(--error); margin-top:10px }
.inference { margin-top:12px; line-height:1.7 }
.inference strong { display:block; margin:14px 0 2px; color:var(--ink) }
.inference small { display:block; margin-top:10px }
</style>
