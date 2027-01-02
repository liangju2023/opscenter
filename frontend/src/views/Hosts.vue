<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { request } from '../api/accounts'
import { clock, reading, type Dashboard, type Metric } from '../api/metrics'
import Icon from '../components/Icon.vue'
import HostInspection from '../components/HostInspection.vue'
import MetricChart from '../components/MetricChart.vue'

const props = defineProps<{ assetId?: number; admin: boolean }>()
const kinds: Metric[] = ['cpu','memory','disk','traffic']
const data = ref<Dashboard>()
const error = ref('')
const loading = ref(false)
const minutes = ref(5)
const cursor = ref<number>()
const host = computed(() => props.assetId ? data.value?.hosts.find(h=>h.id===props.assetId) : data.value?.hosts[0])
const end = computed(() => Date.parse(data.value?.now ?? ''))
const samples = computed(() => (data.value?.samples ?? []).map(reading).filter(s=>s.time>=end.value-minutes.value*60000))
const start = computed(() => Math.max(end.value-minutes.value*60000, Math.min(end.value-60000,samples.value[0]?.time)))
const status = computed(() => {
  const item = host.value
  if (error.value) return '刷新失败'
  if (item?.lifecycle==='已下线') return '已下线'
  if (!item?.paired) return '未接入'
  if (!item.last_seen) return '等待上报'
  return item.fresh ? '采集中' : '数据过期'
})
function choose(event:Event) {
  location.hash='hosts/'+(event.target as HTMLSelectElement).value
}
let timer: number
async function refresh() {
  if (loading.value || document.hidden) return
  loading.value = true
  try {
    data.value = await request<Dashboard>('hosts'+(props.assetId ? '?asset_id='+props.assetId : ''))
    error.value=''
    if (!samples.value.some(r=>r.time===cursor.value)) cursor.value=undefined
  } catch (e) {
    error.value=(e as Error).message
  } finally { loading.value=false }
}
onMounted(() => {
  refresh()
  timer=window.setInterval(refresh,10000)
  document.addEventListener('visibilitychange', refresh)
})
onUnmounted(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refresh)
})
</script>

<template>
  <main class="wrap hosts">
    <div class="page-top">
      <div class="page-title"><h1>主机监控</h1></div>
      <div class="actions">
        <div class="windows" aria-label="时间范围" role="group">
          <button v-for="n in [5,15,60]" :key="n" :aria-pressed="minutes===n" @click="minutes=n;cursor=undefined">{{ n===60?'1 小时':n+' 分钟' }}</button>
        </div>
        <button class="secondary" :disabled="loading" @click="refresh"><Icon name="refresh" :size="16" :class="{spinning:loading}"/>刷新</button>
      </div>
    </div>
    <p v-if="error" class="notice" role="alert">{{ error }}{{ data ? '，保留上次刷新结果。' : '' }}</p>
    <template v-if="host">
      <section class="panel host-bar">
        <span class="tile"><Icon name="monitor" :size="23"/></span>
        <div class="identity">
          <div class="host-picker">
            <label class="control">
              <select aria-label="选择主机" :value="host.id" @change="choose">
                <option v-for="h in data?.hosts" :key="h.id" :value="h.id">{{ h.name }} · {{ h.environment }}</option>
              </select><Icon name="down" :size="15"/>
            </label>
            <span :class="['badge',{ok:status==='采集中',failed:status==='数据过期'||error}]" role="status">{{ status }}</span>
          </div>
          <small>{{ host.ip }} · {{ host.os || '系统未登记' }}</small>
        </div>
        <HostInspection :key="host.id" :asset-id="host.id"/>
        <div class="last-report">
          <div>{{ host.last_seen?'上次上报 '+new Date(host.last_seen).toLocaleString('zh-CN',{hour12:false}):'暂无采集记录' }}</div>
          <small>每 10 秒刷新 · 最近 1 小时</small>
        </div>
      </section>
      <template v-if="samples.length">
        <div class="plot-header">
          <h2>资源趋势</h2>
          <span v-if="cursor!=null">查看 {{ clock(cursor) }}</span>
          <span v-else>{{ samples.length }} 个采样点 · {{ host.fresh && !error ? '最新读数' : '历史读数' }}</span>
        </div>
        <div class="metric-grid">
          <MetricChart v-for="kind in kinds" :key="kind" :kind="kind" :data="samples" :start="start" :end="end"
            :cursor="cursor" @seek="value=>cursor=value"/>
        </div>
        <p class="hint">移动指针或按左右键对照各项读数。断采时段留空，网络速率仅统计标注的网卡。</p>
      </template>
      <div v-else class="panel inventory-empty">
        <span class="rack"><Icon name="pulse" :size="30"/></span>
        <h2>{{ host.lifecycle==='已下线'?'主机已下线':!host.paired?'尚未接入采集器':'该时段暂无数据' }}</h2>
        <p v-if="host.lifecycle==='已下线'">重新上线并绑定采集器后可查看监控。</p>
        <p v-else-if="!host.paired">{{ admin ? '请按部署文档为资产 #'+host.id+' 绑定采集器。' : '请联系管理员接入采集器。' }}</p>
        <p v-else>请检查采集器运行状态，或选择更长的时间范围。</p>
        <a class="text-action" href="#assets">返回资产中心 <Icon name="arrow" :size="16"/></a>
      </div>
    </template>
    <div v-else class="panel inventory-empty">
      <h2>{{ loading?'正在读取监控数据…':error?'无法获取主机信息':'还没有主机' }}</h2>
      <a v-if="!loading" class="text-action" href="#assets">前往资产中心 <Icon name="arrow" :size="16"/></a>
    </div>
  </main>
</template>

<style scoped>
.hosts { --tint:var(--hot); padding-bottom:32px }
.hosts .notice { margin-bottom:16px }
.windows, .host-bar, .host-picker, .plot-header { display:flex; align-items:center }
.windows { padding:3px; border:1px solid var(--line); background:var(--surface); border-radius:10px }
.windows button { padding:5px 13px; font-size:13px; border-radius:7px; color:var(--text) }
.windows [aria-pressed=true] { background:var(--pale); color:var(--accent); font-weight:600 }
.host-bar { gap:14px; padding:16px var(--inset); margin-bottom:24px }
.identity { flex:1; min-width:0; overflow-wrap:anywhere }
.host-picker { gap:10px; flex-wrap:wrap }
.host-picker .control { border:0; box-shadow:none; min-height:28px; min-width:0 }
.host-picker select { font-size:17px; padding:0 25px 0 0; font-weight:630; min-height:28px; max-width:100%; text-overflow:ellipsis; color:var(--ink) }
.host-picker svg { right:3px }
.last-report { margin-left:auto; text-align:right; flex:none; color:var(--text); font-size:13px }
.last-report small { margin-top:6px; font-size:12px }
.plot-header { justify-content:space-between; margin:0 1px 14px }
.plot-header span, .hint { font-size:13px; color:var(--muted) }
.metric-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:18px }
.hint { margin:16px 0 }
@media(max-width:800px) {
  .metric-grid { grid-template-columns: minmax(0,1fr); gap:12px }
  .host-bar { margin-bottom:18px }
}
@media(max-width:640px) {
  .host-bar { flex-wrap:wrap; gap:9px }
  .identity { flex:1 }
  .last-report { width:100%; display:flex; justify-content:space-between; flex-wrap:wrap; text-align:left; font-size:12px; gap:5px }
  .last-report small { margin:0 }
  .windows button { padding:5px 10px }
  .hosts .actions { width:100%; justify-content:space-between }
}
</style>
