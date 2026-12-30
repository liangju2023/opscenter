<script setup lang="ts">
import { computed, ref } from 'vue'
import { clock, date, labels, type Sample, type Service } from '../api/status'

const props = defineProps<{ data: Sample[]; service: Service; expanded?: boolean }>()
const items = computed(() => props.data.slice(0, 24).reverse())
const max = computed(() => Math.max(2, ...items.value.map(s => s.readings[props.service.id].ms)))
const points = computed(() => items.value.map((s, i) => {
  const reading = s.readings[props.service.id]
  return {
    x: 196 - (items.value.length - 1 - i) * (192 / Math.max(7, items.value.length - 1)),
    y: 52 - 43 * reading.ms / max.value,
    time: s.time, ...reading,
  }
}))
const line = computed(() => points.value.map(({x,y},i) => (i ? 'L' : 'M') + x + ' ' + y).join(' '))
const gradient = computed(() => 'fill-' + props.service.id + (props.expanded ? '-large' : ''))
const focus = ref<number>()
const index = computed(() => Math.min(focus.value ?? points.value.length-1, points.value.length-1))
const point = computed(() => points.value[index.value])
function track(event: PointerEvent) {
  if (!props.expanded) return
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const x = 200 * (event.clientX - box.left) / box.width
  focus.value = Math.max(0, Math.round((x - points.value[0].x) / 192 * Math.max(7, points.value.length-1)))
}
</script>

<template>
  <div v-if="points.length" :class="['chart', { expanded }]"
    :tabindex="expanded ? 0 : undefined" :role="expanded ? 'group' : 'img'"
    :aria-label="service.name + '最近 ' + points.length + ' 次响应时间' + (expanded ? '，左右键切换检查点' : '')"
    @pointermove="track" @pointerdown="track" @pointerleave="focus=undefined"
    @keydown.left.prevent="focus=Math.max(0,index-1)" @keydown.right.prevent="focus=index+1" @blur="focus=undefined">
    <div v-if="expanded" class="readout" aria-live="polite">
      <span>{{ date(point.time) }} {{ clock(point.time) }}</span>
      <strong>{{ point.ms }} ms · {{ labels[point.status] }}</strong>
    </div>
    <svg viewBox="0 0 200 60" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient :id="gradient" x2="0" y2="1">
          <stop stop-color="currentColor" stop-opacity=".21"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/>
        </linearGradient>
      </defs>
      <path v-if="points.length < 8 || expanded" d="M3 52H197 M3 30.5H197 M3 9H197" vector-effect="non-scaling-stroke" stroke="currentColor" stroke-opacity=".22" stroke-dasharray="4 5" fill="none"/>
      <path :d="line + 'V60H' + points[0].x + 'Z'" :fill="'url(#' + gradient + ')'"/>
      <path :d="line" stroke="currentColor" fill="none" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
      <path v-if="expanded" :d="'M'+point.x+' 6V56'" stroke="currentColor" stroke-opacity=".4" vector-effect="non-scaling-stroke"/>
      <circle v-for="(p,i) in points" :key="p.time" :cx="p.x" :cy="p.y" :r="p.status!=='ok' || i===index || points.length<8 ? 3.3 : 0"
        :fill="p.status==='ok' ? 'currentColor' : 'var(--error)'"/>
    </svg>
  </div>
</template>
