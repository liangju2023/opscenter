<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'

const props = defineProps<{ endpoint:string; revision:string; label:string; grantId?:number }>()
defineEmits<{leave:[]}>()
const surface = ref<HTMLElement>()
const state = ref<'waiting'|'connected'|'closed'>('waiting')
const reason = ref('')
let socket: WebSocket
let observer: ResizeObserver
let term: Terminal

function disconnect() {
  socket?.close()
  term?.blur()
}
onMounted(() => {
  const target = surface.value!
  term = new Terminal({
    cursorBlink: true, scrollback: 1500, fontSize: 14,
    fontFamily: 'Menlo, Monaco, Consolas, monospace',
    theme: { background:'#201e1c', foreground:'#f7f0e8', cursor:'#ff9c59', selectionBackground:'#82441d' },
  })
  const fit = new FitAddon()
  term.loadAddon(fit)
  term.open(target)
  fit.fit()
  const url = new URL('/api/v1/'+props.endpoint+'/terminal',location.origin)
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('revision',props.revision)
  if (props.grantId) url.searchParams.set('grant_id', String(props.grantId))
  socket = new WebSocket(url)
  function send(data: object) {
    if (state.value==='connected' && socket.readyState===WebSocket.OPEN) socket.send(JSON.stringify(data))
  }
  function resize() {
    fit.fit()
    send({type:'resize',cols:Math.min(500,term.cols),rows:Math.min(200,term.rows)})
  }
  socket.onmessage = event => {
    const msg = JSON.parse(event.data)
    if (msg.type==='ready') {
      state.value='connected'
      resize()
      term.focus()
    } else if (msg.type==='output') term.write(msg.data)
  }
  socket.onclose = event => {
    reason.value = event.reason || (event.wasClean ? '已断开' : '连接中断，请检查权限和网络后重试')
    state.value='closed'
  }
  term.onData(data => {
    for (let i=0;i<data.length;i+=8192) send({type:'input',data:data.slice(i,i+8192)})
  })
  observer = new ResizeObserver(resize)
  observer.observe(target)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  if (socket) socket.onmessage = null
  disconnect()
  term?.dispose()
})
</script>

<template>
  <div class="terminal-box">
    <div><code>{{ label }}</code><span role="status">{{ state==='waiting'?'正在核对服务器身份…':state==='connected'?'已连接':reason }}</span></div>
    <div class="terminal-screen" ref="surface"></div>
  </div>
  <div class="terminal-footer">
    <small>闲置 15 分钟自动断开。关闭窗口将结束会话。</small>
    <button class="secondary" @click="$emit('leave')">{{ state==='closed'?(grantId?'返回详情':'返回配置'):'断开连接' }}</button>
  </div>
</template>

<style scoped>
.terminal-box { border-radius: 12px; overflow:hidden; background:#201e1c; padding:0 14px 12px }
.terminal-box>div:first-child,.terminal-footer { display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap }
.terminal-box>div:first-child { color:#ffac79; min-height:44px; font-size:13px; padding:8px 0 }
.terminal-box code { color:#f8ede5 }
.terminal-screen { height: min(54svh,535px); min-height:200px }
.terminal-footer { margin-top:12px }
</style>
