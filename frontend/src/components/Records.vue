<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { clock, date, services, labels, type Sample, type Service } from '../api/status'
import Icon from './Icon.vue'
import StatusRow from './StatusRow.vue'

const props = defineProps<{ history: Sample[]; compact?: boolean }>()
const emit = defineEmits<{ inspect: [service: Service, sample: Sample] }>()
const serviceId = ref('')
const status = ref('')
const page = ref(1)
const size = 12

const rows = computed(() => (props.compact ? props.history.slice(0, 2) : props.history).flatMap(sample =>
  services.map(service => ({ service, sample, row: sample.readings[service.id] }))
).filter(({row, service}) => props.compact ||
  ((!status.value || row.status === status.value) && (!serviceId.value || service.id === serviceId.value))))
const pages = computed(() => Math.max(1, Math.ceil(rows.value.length / size)))
const visible = computed(() => props.compact ? rows.value.slice(0, 3) : rows.value.slice((page.value-1)*size, page.value*size))
watch([serviceId, status, () => props.compact], () => { page.value = 1 })
watch(pages, n => { page.value = Math.min(n, page.value) })

function download() {
  const lines = ['检查时间,服务名称,请求路径,状态,HTTP,响应时间(ms),检查方式',
    ...rows.value.map(({service,row,sample}) => [
      date(sample.time)+' '+clock(sample.time),service.name,service.path,labels[row.status],
      row.code || '-',row.ms,sample.manual ? '手动' : '自动',
    ].join(','))]
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\uFEFF' + lines.join('\r\n')], {type:'text/csv;charset=utf-8'}))
  link.download = 'opscenter-' + date(Date.now()) + '.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
</script>

<template>
  <section class="panel records">
    <div v-if="compact" class="section-head">
      <h2>最近检查</h2>
      <a href="#history">全部记录 <Icon name="arrow" :size="16"/></a>
    </div>
    <div v-else class="filters">
      <label class="control">
        <select v-model="serviceId" aria-label="筛选服务">
          <option value="">全部服务</option>
          <option v-for="s in services" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select><Icon name="down" :size="15"/>
      </label>
      <label class="control">
        <select v-model="status" aria-label="筛选状态">
          <option value="">全部状态</option>
          <option v-for="(label,key) in labels" :key="key" :value="key">{{ label }}</option>
        </select><Icon name="down" :size="15"/>
      </label>
      <button class="secondary" :disabled="!rows.length" @click="download"><Icon name="download" :size="16"/>导出 CSV</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr>
          <th>服务名称</th><th class="wide">检查路径</th><th>检查状态</th><th>响应时间</th>
          <th class="wide">检查方式</th><th>检查时间</th><th aria-label="详情"></th>
        </tr></thead>
        <tbody>
          <tr v-for="{service,row,sample} in visible" :key="sample.time + service.id" @click="emit('inspect', service, sample)">
            <td><button class="row-name" :aria-label="'查看' + service.name + '检查详情'">
              <Icon :name="service.icon" :size="17"/>{{ service.name }}
            </button></td>
            <td class="wide"><code>{{ service.path }}</code></td>
            <td><StatusRow :status="row.status"/></td>
            <td>{{ row.ms }} ms</td>
            <td class="wide">{{ sample.manual ? '手动检查' : '自动检查' }}</td>
            <td><span v-if="!compact" class="record-date">{{ date(sample.time) }} </span>{{ clock(sample.time) }}</td>
            <td><Icon name="right" :size="16"/></td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!rows.length" class="empty">{{ !history.length ? '正在检查服务…' : '没有符合筛选条件的检查记录' }}</p>
    <div v-if="!compact" class="pager">
      <span>共 {{ rows.length }} 条</span>
      <button class="icon-btn" :disabled="page===1" aria-label="上一页" @click="page--"><Icon name="left"/></button>
      {{ page }} / {{ pages }}
      <button class="icon-btn" :disabled="page===pages" aria-label="下一页" @click="page++"><Icon name="right"/></button>
    </div>
  </section>
</template>
