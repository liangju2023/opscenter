<script setup lang="ts">
import { ref } from 'vue'
import { request } from '../api/accounts'
import { labels, stamp, type Metric } from '../api/alerts'
import Icon from './Icon.vue'

type Report = {
  name:string; generated_at:string; count:number; first:string|null; last_seen:string|null
  gap_count:number; longest_gap:number; active:number; rule_version:number; state:string; checks:string[]
  metrics:{metric:Exclude<Metric,'timeout'>; latest:number; average:number; peak:number; threshold:number; hits:number; peak_at:string}[]
}
const props=defineProps<{assetId:number}>()
const dialog=ref<HTMLDialogElement>()
const report=ref<Report>()
const error=ref('')
const busy=ref(false)
const percent=(value:number)=>value.toFixed(2)+'%'
async function inspect() {
  if (busy.value) return
  if (!dialog.value?.open) dialog.value?.showModal()
  busy.value=true
  error.value=''
  report.value=undefined
  try { report.value=await request<Report>('hosts/'+props.assetId+'/inspection') }
  catch(e) { error.value=(e as Error).message }
  finally { busy.value=false }
}
function download(item:Report) {
  const lines=[
    'OpsCenter 主机巡检报告', item.name+' · '+stamp(item.generated_at)+' · '+item.state,
    '最近 1 小时 · '+item.count+' 个样本 · 生效规则 #'+item.rule_version,
    '首次样本 '+(item.first?stamp(item.first):'无')+' · 上次上报 '+(item.last_seen?stamp(item.last_seen):'无'),
    '采集间隔超过 35 秒 '+item.gap_count+' 段 · 最长 '+item.longest_gap+' 秒 · 未恢复告警 '+item.active+' 条','',
    ...item.metrics.map(m=>[labels[m.metric],'末次 '+percent(m.latest),'均值 '+percent(m.average),
      '峰值 '+percent(m.peak)+'（'+stamp(m.peak_at)+'）','达到当前阈值 '+m.threshold+'% 的样本 '+m.hits+' 个'].join(' · ')),
    '',...item.checks.map((text,i)=>(i+1)+'. '+text),
    '按当前阈值回看已有样本。采样达到阈值的次数和实际告警数量分别统计。',
  ]
  const href=URL.createObjectURL(new Blob(['\uFEFF'+lines.join('\n')],{type:'text/plain;charset=utf-8'}))
  const link=document.createElement('a')
  link.href=href
  link.download='inspection-'+props.assetId+'-'+Date.parse(item.generated_at)+'.txt'
  link.click()
  window.setTimeout(()=>URL.revokeObjectURL(href),1000)
}
</script>

<template>
  <button class="secondary inspection-open" @click="inspect"><Icon name="rules" :size="16"/>主机巡检</button>
  <dialog ref="dialog" class="inspection" aria-labelledby="inspection-heading">
    <div class="section-head">
      <h2 id="inspection-heading">主机巡检</h2>
      <button class="icon-btn" aria-label="关闭巡检" @click="dialog?.close()"><Icon name="close"/></button>
    </div>
    <p v-if="busy" role="status">正在汇总最近一小时的采样…</p>
    <p v-else-if="error" class="notice" role="alert">{{ error }}</p>
    <template v-else-if="report">
      <div class="inspection-intro">
        <div><strong>{{ report.name }}</strong><small>最近 1 小时 · {{ stamp(report.generated_at) }} 生成</small></div>
        <span class="badge" :class="report.state==='未发现异常'?'ok':'attention'">{{ report.state }}</span>
      </div>
      <div class="inspection-totals">
        <div><small>有效样本</small><b>{{ report.count }}</b></div>
        <div><small>采集空档</small><b>{{ report.gap_count }}</b> 段</div>
        <div><small>未恢复告警</small><b>{{ report.active }}</b> 条</div>
      </div>
      <small>超过 35 秒未采到数据计作空档{{ report.longest_gap?'，最长 '+report.longest_gap+' 秒':'' }}。上次上报 {{ report.last_seen?stamp(report.last_seen):'暂无' }}</small>
      <div v-if="report.metrics.length" class="inspection-data">
        <table>
          <thead><tr><th>指标</th><th>末次</th><th>均值</th><th>峰值</th><th>超限样本</th></tr></thead>
          <tbody><tr v-for="m in report.metrics" :key="m.metric">
            <td>{{ {cpu:'CPU',memory:'内存',disk:'磁盘'}[m.metric] }}<small>≥ {{ m.threshold }}%</small></td>
            <td>{{ percent(m.latest) }}</td><td>{{ percent(m.average) }}</td>
            <td :class="{hit:m.hits}">{{ percent(m.peak) }}<small>{{ new Date(m.peak_at).toLocaleTimeString('zh-CN',{hour12:false}) }}</small></td>
            <td>{{ m.hits }}</td>
          </tr></tbody>
        </table>
        <small>按当前规则 #{{ report.rule_version }} 回看。达到阈值的样本数与实际告警数分别统计。</small>
      </div>
      <template v-if="report.checks.length">
        <h3>建议检查</h3>
        <ul><li v-for="check in report.checks" :key="check">{{ check }}</li></ul>
      </template>
    </template>
    <div class="asset-footer">
      <a v-if="report?.active" href="#alerts" class="text-action">查看告警</a>
      <button class="secondary" :disabled="busy" @click="inspect">重新巡检</button>
      <button v-if="report" class="primary" @click="download(report)"><Icon name="download" :size="16"/>导出报告</button>
    </div>
  </dialog>
</template>

<style scoped>
.inspection { width:min(620px,95vw); max-height:92dvh; padding:var(--inset); overflow-wrap:anywhere }
.inspection .section-head { margin-bottom:16px }
.inspection-intro,.inspection-totals { display:flex; justify-content:space-between; align-items:center; gap:12px }
.inspection-intro strong { font-size:17px }
.inspection small { display:block; color:var(--muted); font-size:12px; line-height:1.7 }
.attention { background:var(--pale); color:var(--accent) }
.inspection-totals { background:var(--subtle); padding:16px; margin:18px 0 8px; border-radius:12px; color:var(--muted); font-size:12px }
.inspection-totals div { flex:1; text-align:center }
.inspection-totals div+div { border-left:1px solid var(--line) }
.inspection-totals b { color:var(--ink); font-size:24px }
.inspection-data { margin:18px 0 }
.inspection table { margin-bottom:10px }
.inspection :is(td,th) { padding:4px; text-align:right; width:auto }
.inspection :is(td,th):first-child { text-align:left }
.inspection tr { cursor:default }
.inspection .hit { color:var(--accent); font-weight:600 }
.inspection h3 { font-size:15px; margin-bottom:6px }
.inspection ul { margin:0; padding-left:18px; color:var(--text); line-height:1.8 }
.inspection .asset-footer { flex-wrap:wrap; align-items:center }
.inspection .text-action { margin-right:auto }
@media(max-width:520px) {
  .inspection :is(td,th) { padding:2px; display:table-cell; font-size:11px }
  .inspection :is(td,th) small { font-size:10px }
  .inspection-totals { gap:2px; padding:12px 4px }
  .inspection-open { font-size:12px; padding:0 8px }
}
</style>
