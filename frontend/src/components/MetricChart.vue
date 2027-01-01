<script setup lang="ts">
import { computed } from 'vue'
import Icon from './Icon.vue'
import { clock, volume, type Metric, type Reading } from '../api/metrics'

const props = defineProps<{
  kind: Metric; data: Reading[]; start: number; end: number; cursor?: number
}>()
const emit = defineEmits<{seek:[time?: number]}>()
const labels = { cpu:'CPU 使用率', memory:'内存使用率', disk:'磁盘占用率', traffic:'网络速率' }
const network = props.kind === 'traffic'
const index = computed(() => {
  const i = props.cursor == null ? -1 : props.data.findIndex(r => r.time === props.cursor)
  return i < 0 ? props.data.length-1 : i
})
const current = computed(() => props.data[index.value])
const info = computed(() => {
  const r = current.value
  if (props.kind === 'cpu') return r.cores + ' 个逻辑核心'
  if (props.kind === 'memory') return '可用 ' + volume(r.memory_available) + ' / ' + volume(r.memory_total)
  if (props.kind === 'disk') return '可用 ' + volume(r.disk_free) + ' / ' + volume(r.disk_total)
  return r.interface
})
const ceiling = computed(() => {
  if (!network) return 100
  return Math.max(1024, ...props.data.map(r => Math.max(r.rx ?? 0, r.tx ?? 0))) * 1.1
})
const x = (t:number) => (t - props.start) * 100 / (props.end - props.start)
const y = (v:number) => 100 - 100 * v / ceiling.value
function paths(key: 'rx'|'tx'|'cpu'|'memory'|'disk') {
  const groups: { start:number; end:number; line:string }[] = []
  let previous: Reading | undefined
  for (const r of props.data) {
    const value = r[key]
    if (value === null) { previous=undefined; continue }
    const px=x(r.time)
    const point = px.toFixed(3)+' '+y(value).toFixed(3)
    if (!previous || r.time-previous.time>35000 || (network && r.interface!==previous.interface)) {
      groups.push({start:px, end:px, line:'M'+point+'l0.01 0'})
    } else {
      const part=groups[groups.length-1]
      part.line+='L'+point
      part.end=px
    }
    previous=r
  }
  return { key, line:groups.map(g=>g.line).join(''), area:groups.map(g=>g.line+'V100H'+g.start+'Z').join('') }
}
const series = computed(() => props.kind === 'traffic' ? [paths('rx'), paths('tx')] : [paths(props.kind)])
const rate = (bytes:number|null) => bytes === null ? '—' : volume(bytes) + '/s'
function seek(e:PointerEvent) {
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
  const time = props.start+(e.clientX-rect.left)/rect.width*(props.end-props.start)
  emit('seek', props.data.reduce((a,b)=>Math.abs(a.time-time)<=Math.abs(b.time-time)?a:b).time)
}
</script>

<template>
  <section class="panel metric-card" :class="kind">
    <div class="metric-title">
      <span class="tile"><Icon :name="kind" :size="20"/></span>
      <h2>{{ labels[kind] }}</h2><small>{{ info }}</small>
    </div>
    <div v-if="kind==='traffic'" class="metric-value network-values">
      <span><i/>接收 <b>{{ rate(current.rx) }}</b></span>
      <span><i/>发送 <b>{{ rate(current.tx) }}</b></span>
    </div>
    <div v-else class="metric-value">
      <strong>{{ current[kind].toFixed(1) }}<em>%</em></strong>
      <small>峰值 {{ Math.max(...data.map(r=>kind==='traffic' ? 0 : r[kind])).toFixed(1) }}%</small>
    </div>
    <div class="metric-plot" tabindex="0" role="group" :aria-label="labels[kind]+'，左右键查看不同时间的指标'"
      @pointermove="seek" @pointerdown="seek" @pointerleave="emit('seek')" @blur="emit('seek')"
      @keydown.left.prevent="emit('seek', data[Math.max(index-1,0)].time)"
      @keydown.right.prevent="emit('seek', data[Math.min(index+1,data.length-1)].time)">
      <div v-for="n in [0,50,100]" :key="n" class="gridline" :style="{top:n+'%'}">
        <span>{{ n===100 ? '0' : network ? volume(ceiling*(1-n/100))+'/s' : (100-n)+'%' }}</span>
      </div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <linearGradient :id="'shade-'+kind" x2="0" y2="1">
            <stop stop-color="currentColor" stop-opacity=".2"/>
            <stop offset="1" stop-color="currentColor" stop-opacity=".025"/>
          </linearGradient>
        </defs>
        <g v-for="s in series" :key="s.key">
          <path v-if="s.key!=='tx'" :d="s.area" :fill="'url(#shade-'+kind+')'"/>
          <path :d="s.line" fill="none" :class="s.key" stroke="currentColor" vector-effect="non-scaling-stroke"
            stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
        </g>
      </svg>
      <div v-if="cursor!=null" class="crosshair" :style="{left:x(current.time)+'%'}"></div>
      <template v-for="s in series" :key="s.key">
        <i v-if="current[s.key]!=null" class="point" :class="s.key" :style="{left:x(current.time)+'%',top:y(current[s.key]!)+'%'}"/>
      </template>
      <div class="ticks"><span>{{ clock(start) }}</span><span>{{ clock((start+end)/2) }}</span><span>{{ clock(end) }}</span></div>
    </div>
  </section>
</template>

<style scoped>
.metric-card { --tint:var(--hot); padding:20px var(--inset); min-width:0 }
.memory { --tint:#b15477 }
.disk { --tint:#c18414 }
.traffic { --secondary:#a65676 }
.dark .memory { --tint:#ec8daf }
.dark .disk { --tint:#e9b84c }
.dark .traffic { --secondary:#ef94b2 }
.metric-title, .metric-value, .network-values span { display:flex; align-items:center; gap:10px; flex-wrap:wrap }
.metric-title .tile { width:36px; height:36px; border-radius:10px }
.metric-title h2 { font-size:16px }
.metric-title small { margin-left:auto; font-size:12px }
.metric-value { margin:10px 0 19px; gap:14px; min-height:44px; align-items:baseline }
.metric-value strong { font-size:31px; font-weight:620; line-height:44px; letter-spacing:-.8px }
.metric-value em { font-size:18px; font-weight:500; color:var(--text); font-style:normal; margin-left:4px }
.network-values { align-items:center; gap:5px 22px }
.network-values span { font-size:12px; color:var(--text); gap:6px }
.network-values b { font-size:17px; color:var(--ink); font-weight:600 }
.network-values i { background:var(--tint); width:9px; height:9px; border-radius:50% }
.network-values span+span i { background:var(--secondary) }
.metric-plot { position:relative; margin:0 4px 29px 45px; height:115px; color:var(--tint); cursor:crosshair }
.traffic .metric-plot { margin-left:81px }
.metric-plot svg { width:100%; height:100%; overflow:visible; position:relative }
.gridline { position:absolute; width:100%; border-top:1px dashed var(--line) }
.gridline span, .ticks { font-size:11px; color:var(--muted); white-space:nowrap; position:absolute }
.gridline span { right:calc(100% + 11px); transform:translateY(-50%) }
.ticks { top:calc(100% + 10px); display:flex; width:100%; justify-content:space-between }
.crosshair { position:absolute; top:0; bottom:0; border-left:1px dashed currentColor; opacity:.75 }
.point { position:absolute; background:currentColor; border:2px solid var(--surface); width:10px; height:10px; border-radius:50%; transform:translate(-50%,-50%) }
.tx { color:var(--secondary) }
@media (max-width:940px) {
  .network-values { gap:4px 12px }
  .network-values b { font-size:14px }
  .metric-title { gap:6px }
}
@media (max-width:400px) {
  .metric-title small { font-size:11px }
  .metric-title h2 { font-size:14px }
  .metric-title .tile { width:29px; height:29px }
}
</style>
