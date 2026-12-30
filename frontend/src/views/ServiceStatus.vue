<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { clock, date, historyLimit, intervals, services, useMonitor, type Sample, type Service } from '../api/status'
import Landscape from '../components/Landscape.vue'
import Records from '../components/Records.vue'
import StatusRow from '../components/StatusRow.vue'
import Trend from '../components/Trend.vue'
import Icon from '../components/Icon.vue'

const props = defineProps<{ page: string; userId: number }>()
const { history, current, interval, checking, total, refresh, setIntervalSeconds } = useMonitor(props.userId)
const overview = computed(() => props.page === 'overview')
const healthy = computed(() => total.value === services.length)
const problems = computed(() => services.filter(s => current.value?.readings[s.id].status !== 'ok'))
const dialog = ref<HTMLDialogElement>()
const selected = ref<Service>(services[0])
const sample = ref<Sample>()
const reading = computed(() => sample.value?.readings[selected.value.id])

function inspect(service: Service, snapshot = current.value) {
  selected.value = service
  sample.value = snapshot
  dialog.value?.showModal()
}
watch(() => props.page, () => dialog.value?.close())
</script>

<template>
  <main class="wrap">
    <div :class="overview ? 'banner' : 'page-top'">
      <section v-if="overview" class="hero">
        <Landscape/>
        <div class="hero-content" aria-live="polite">
          <h1>
            <span class="seal" :class="{danger: current && !healthy}">
              <Icon :name="!current ? 'pulse' : healthy ? 'check' : 'alert'" :size="26"/>
            </span>
            {{ !current ? '正在检查服务' : healthy ? '所有服务运行正常' : problems.length + ' 项服务需要关注' }}
          </h1>
          <p v-if="current" class="summary">
            <span v-if="healthy">共 {{ services.length }} 项服务</span>
            <span v-else>{{ total }} 项正常，{{ problems.length }} 项异常或未知</span>
            <span>最近检查 {{ clock(current.time) }}</span>
          </p>
          <p v-else class="summary">正在检测 {{ services.length }} 项服务的连接状态…</p>
        </div>
      </section>
      <div v-else class="page-title">
        <h1>{{ page==='services' ? '服务监控' : '检查记录' }}</h1>
        <p v-if="page==='history'">此浏览器最近 {{ historyLimit }} 轮检查，仅在页面打开且可见时自动采样。</p>
        <p v-else>每项耗时包含网络往返，趋势按最近 24 次检查绘制。</p>
      </div>
      <div class="actions" :class="{ over: overview }">
        <button class="primary" :disabled="checking" @click="refresh(true)">
          <Icon name="refresh" :class="{spinning: checking}" :size="16"/>{{ checking ? '检查中…' : '立即检查' }}
        </button>
        <label class="control interval">
          <Icon name="clock" :size="16"/>
          <select aria-label="自动检查间隔" :value="interval" @change="setIntervalSeconds(Number(($event.target as HTMLSelectElement).value))">
            <option v-for="n in intervals" :key="n" :value="n">{{ n ? '每 ' + n + ' 秒检查' : '关闭自动检查' }}</option>
          </select>
          <Icon name="down" :size="15"/>
        </label>
      </div>

    </div>
    <template v-if="page!=='history'">
      <div v-if="overview" class="section-head services-head">
        <h2>服务状态</h2><a href="#services">服务监控 <Icon name="arrow" :size="16"/></a>
      </div>
      <div class="cards">
        <button v-for="service in services" :key="service.id" :disabled="!current"
          :class="['panel','service',service.id]" @click="inspect(service)">
          <span class="service-top">
            <span class="tile"><Icon :name="service.icon" :size="23"/></span>
            <span class="service-name">{{ service.name }}<small>{{ service.tech }}</small></span>
            <StatusRow :status="current?.readings[service.id].status"/>
          </span>
          <div class="metrics">
            <span><small>响应时间</small>
              <strong>{{ current?.readings[service.id].ms ?? '—' }}</strong> ms
            </span>
            <Trend v-if="current" :service="service" :data="history"/>
          </div>
          <span v-if="!overview" class="more"><code>{{ service.path }}</code>查看详情 <Icon name="right" :size="14"/></span>
        </button>
      </div>
      <section v-if="!overview" class="panel monitor">
        <div class="section-head"><h2>响应时间趋势</h2>
          <label class="control">
            <select v-model="selected" aria-label="选择趋势服务">
              <option v-for="s in services" :key="s.id" :value="s">{{ s.name }}</option>
            </select><Icon name="down" :size="14"/>
          </label>
        </div>
        <div :class="['detail-chart', selected.id]" v-if="history.length">
          <p>最近 {{ Math.min(24,history.length) }} 次检查 · 最高 {{ Math.max(...history.slice(0,24).map(s=>s.readings[selected.id].ms)) }} ms</p>
          <Trend :service="selected" :data="history" expanded/>
          <div class="axis"><span v-if="history.length>=8">{{ clock(history[Math.min(23, history.length-1)].time) }}</span><span>{{ clock(history[0].time) }}</span></div>
        </div>
      </section>
    </template>
    <Records v-if="page!=='services'" :history="history" :compact="overview" @inspect="inspect"/>
    <footer>OpsCenter <span>·</span> 运维中心</footer>
  </main>

  <dialog ref="dialog" aria-labelledby="service-title" @click.self="dialog?.close()">
    <article v-if="sample && reading" :class="selected.id">
      <div class="service-top">
        <span class="tile"><Icon :name="selected.icon" :size="23"/></span>
        <h2 id="service-title" class="service-name">{{ selected.name }}<small>{{ selected.tech }}</small></h2>
        <button class="icon-btn" @click="dialog?.close()" aria-label="关闭"><Icon name="close"/></button>
      </div>
      <p>{{ selected.test }}</p>
      <dl>
        <dt>检查状态</dt><dd><StatusRow :status="reading.status"/></dd>
        <dt>检查时间</dt><dd>{{ date(sample.time) }} {{ clock(sample.time) }}</dd>
        <dt>检查方式</dt><dd>{{ sample.manual ? '手动检查' : '自动检查' }}</dd>
        <dt>请求路径</dt><dd><code>GET {{ selected.path }}</code></dd>
        <dt>HTTP 状态码</dt><dd>{{ reading.code || '未收到响应' }}</dd>
        <dt>响应时间</dt><dd>{{ reading.ms }} ms</dd>
      </dl>
      <p v-if="reading.status!=='ok'" class="warning">
        {{ reading.status === 'unknown' ? '未能从后端确认数据库状态，请先检查接口连接。' :
          selected.id === 'db' ? '请检查 PostgreSQL 服务及数据库连接配置。' :
          selected.id === 'api' ? '请检查 FastAPI 容器及 Nginx 转发配置。' : '请检查网络连接和前端服务。' }}
      </p>
      <a v-if="page !== 'history'" class="secondary" href="#history" @click="dialog?.close()">查看检查记录 <Icon name="arrow" :size="16"/></a>
    </article>
  </dialog>
</template>
