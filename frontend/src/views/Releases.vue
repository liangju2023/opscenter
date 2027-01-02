<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { request, type User } from '../api/accounts'
import { environments, states, stamp, type Dashboard, type Details, type Target, type Env } from '../api/releases'
import Icon from '../components/Icon.vue'
import BuildPanel from '../components/BuildPanel.vue'
import '../releases.css'

const props = defineProps<{user:User}>()
const admin=props.user.role==='admin'
const data=ref<Dashboard>()
const appId=ref<number>()
const app=computed(()=>data.value?.apps.find(a=>a.id===appId.value))
const filter=ref<Env|''>('')
const loading=ref(false)
const error=ref('')
const issue=ref('')
const busy=ref(false)
const dialog=ref<HTMLDialogElement>()
const titles={create:'登记应用',setup:'接入部署环境',submit:'申请发布',rollback:'申请回滚',detail:'发版详情'}
const mode=ref<keyof typeof titles>('create')
const draft=ref({name:'',slug:'',repository:''})
const note=ref('')
const setupEnv=ref<Env>('test')
const target=ref<Target>()
const artifactId=ref(0)
const artifact=computed(()=>data.value?.artifacts.find(a=>a.id===artifactId.value))
const detail=ref<Details>()
const canReview=computed(()=>detail.value && (detail.value.requester_id!==props.user.id || ['dev','test'].includes(detail.value.environment)))
let seq=0
let ticket=0
let checking=false
let refreshError=false
let timer:number
function envTarget(env:Env) { return data.value?.targets.find(t=>t.environment===env) }
async function load(page=1) {
  const id=++seq
  loading.value=true
  const query=new URLSearchParams({page:String(page)})
  if (appId.value) query.set('app_id',String(appId.value))
  if (filter.value) query.set('environment',filter.value)
  try {
    const next=await request<Dashboard>('releases?'+query)
    if (id!==seq) return
    appId.value ??= next.apps[0]?.id
    data.value=next
    error.value=''
  } catch(e) { if (id===seq) error.value=(e as Error).message }
  finally { if (id===seq) loading.value=false }
}
function switchApp() {
  filter.value=''
  data.value=undefined
  load()
}
function open(action:keyof typeof titles) {
  refreshError=false
  issue.value=note.value=''
  mode.value=action
  if (action==='create') draft.value={name:'',slug:'',repository:''}
  if (!dialog.value?.open) dialog.value?.showModal()
}
function setup(env:Env) {
  setupEnv.value=env
  open('setup')
}
function propose(env:Env,rollback=false) {
  target.value=envTarget(env)
  if (!target.value) return
  artifactId.value=rollback ? target.value.rollback_id ?? 0 : 0
  open(rollback?'rollback':'submit')
}
async function inspect(id:number,silent=false) {
  if (silent && checking) return
  const current=++ticket
  checking=true
  if (!silent) {
    detail.value=undefined
    open('detail')
  }
  try {
    const item=await request<Details>('releases/'+id)
    if (ticket===current) {
      detail.value=item
      if (refreshError) issue.value=''
      refreshError=false
    }
  } catch(e) {
    if (ticket===current) {
      refreshError=true
      issue.value=(e as Error).message
    }
  } finally { checking=false }
}
async function run(action:()=>Promise<void>) {
  if (busy.value) return
  busy.value=true
  refreshError=false
  issue.value=''
  ticket++
  try { await action() }
  catch(e) { issue.value=(e as Error).message }
  finally { busy.value=false }
}
function create() {
  run(async()=>{
    const result=await request<{id:number}>('releases/apps',draft.value)
    appId.value=result.id
    data.value=undefined
    filter.value=''
    dialog.value?.close()
    await load()
  })
}
function submit() {
  const t=target.value
  if (!t || !artifact.value) return
  run(async()=>{
    detail.value=await request<Details>('releases',{
      target_id:t.id,current_id:t.current_id,config_hash:t.config_hash,
      artifact_id:artifactId.value,rollback:mode.value==='rollback',note:note.value.trim(),
    })
    open('detail')
    filter.value=''
    await load()
  })
}
function review(action:'approve'|'reject'|'cancel') {
  const item=detail.value
  if (!item) return
  if (action==='approve' && !window.confirm('确认批准 '+item.name+' 在'+environments[item.environment]+'环境（'+(item.docker_context || '本机')+'）'+(item.rollback?'回滚至':'发布')+item.version+'？运行中的执行器将自动接单。')) return
  if (action==='cancel' && !window.confirm('确认取消这张发版单？')) return
  run(async()=>{
    detail.value=await request<Details>('releases/'+item.id+'/review',{action,note:note.value.trim()})
    note.value=''
    await load(data.value?.page)
  })
}
let ticks=0
function refresh(force=false) {
  if (document.hidden || busy.value) return
  const polling=dialog.value?.open && mode.value==='detail' && detail.value
  if (polling && ['pending','approved','running','blocked'].includes(polling.status)) {
    inspect(polling.id,true)
  } else if (dialog.value?.open) return
  const building=data.value?.builds[0]?.status
  if (!loading.value && (force || ++ticks%5===0 || polling || building==='running' || building==='queued')) load(data.value?.page)
}
function visible() { refresh(true) }
onMounted(()=>{
  load()
  timer=window.setInterval(()=>refresh(),2000)
  document.addEventListener('visibilitychange',visible)
})
onUnmounted(()=>{
  clearInterval(timer)
  document.removeEventListener('visibilitychange',visible)
})
</script>

<template>
  <main class="wrap releases">
    <div class="page-top">
      <div class="page-title"><h1>发版中心</h1><p>管理应用版本、环境部署和回滚记录</p></div>
      <div class="actions">
        <button class="secondary" :disabled="loading" @click="refresh(true)"><Icon name="refresh" :size="16" :class="{spinning:loading}"/>刷新</button>
        <button v-if="admin" class="primary" @click="open('create')"><Icon name="plus" :size="16"/>登记应用</button>
      </div>
    </div>
    <p v-if="error" class="notice" role="alert">{{ error }}</p>
    <section v-if="data && !app" class="panel release-start">
      <div class="intro-package"><Icon name="package" :size="38"/></div>
      <h2>接入第一个应用</h2>
      <p>{{ admin?'绑定 Git 分支自动构建，或导入已有镜像，审批后发布到本机或远程环境。':'管理员登记应用后，可在这里查看版本和发布记录。' }}</p>
      <button v-if="admin" class="text-action" @click="open('create')">登记第一个应用 <Icon name="arrow" :size="16"/></button>
      <div class="release-steps">
        <div><Icon name="branch"/><strong>关联仓库</strong><small>从指定分支构建版本</small></div>
        <div><Icon name="layers"/><strong>接入环境</strong><small>选择本机或远程主机</small></div>
        <div><Icon name="shield"/><strong>审批发布</strong><small>核对版本并检查健康状态</small></div>
        <div><Icon name="history"/><strong>版本回滚</strong><small>恢复上次成功的镜像</small></div>
      </div>
    </section>
    <template v-else-if="data && app">
      <section class="panel release-app">
        <span class="tile"><Icon name="package" :size="23"/></span>
        <div class="app-id">
          <label class="control"><select v-model="appId" aria-label="选择应用" :disabled="busy" @change="switchApp">
            <option v-for="a in data.apps" :key="a.id" :value="a.id">{{ a.name }} · {{ a.slug }}</option>
          </select><Icon name="down" :size="16"/></label>
          <a :href="app.repository" target="_blank" rel="noopener noreferrer"><Icon name="branch" :size="15"/>{{ app.repository }}<Icon name="external" :size="14"/></a>
        </div>
        <div class="app-counts"><strong>{{ data.artifacts.length }}</strong> 个版本 <span>·</span> <strong>{{ data.targets.length }}</strong> 个环境</div>
        <button v-if="admin" class="secondary" @click="setup('test')"><Icon name="rules" :size="16"/>接入指南</button>
      </section>
      <BuildPanel :key="app.id" :app="app" :admin="admin" :source="data.source" :builds="data.builds"
                  @setup="setup('test')" @refresh="load(data?.page)"/>
      <div class="release-grid">
        <section v-for="(label,env) in environments" :key="env" class="panel release-env">
          <div class="env-title"><h2>{{ label }}环境</h2>
            <button v-if="envTarget(env)?.open_id" :class="['badge',envTarget(env)?.open_status]" @click="inspect(envTarget(env)!.open_id!)">
              {{ states[envTarget(env)!.open_status!] }}<Icon name="right" :size="13"/>
            </button>
            <span v-else class="badge" :class="{ok:envTarget(env)?.current_id}">{{ envTarget(env)?.current_id?'上次成功':envTarget(env)?'已接入':'未接入' }}</span>
          </div>
          <small class="destination"><Icon name="server" :size="13"/>{{ envTarget(env) ? envTarget(env)?.docker_context || '本机' : '未指定主机' }}</small>
          <strong :title="envTarget(env)?.version || ''" :class="{long:(envTarget(env)?.version?.length || 0)>13}">{{ envTarget(env)?.version || '—' }}</strong>
          <small>{{ envTarget(env)?.git_sha?.slice(0,12) || (envTarget(env)?'尚未成功发布':'等待绑定 Compose 配置') }}</small>
          <div class="release-controls" v-if="admin">
            <button v-if="!envTarget(env) || !data.artifacts.some(a=>a.id!==envTarget(env)?.artifact_id)" class="text-action" @click="setup(env)">{{ envTarget(env)?'导入镜像':'接入环境' }} <Icon name="right" :size="14"/></button>
            <button v-else-if="envTarget(env)?.open_id" class="text-action" @click="inspect(envTarget(env)!.open_id!)">查看发版单 #{{ envTarget(env)?.open_id }} <Icon name="right" :size="14"/></button>
            <template v-else>
              <button class="text-action" @click="propose(env)">申请发布 <Icon name="arrow" :size="14"/></button>
              <button v-if="envTarget(env)?.rollback_id" @click="propose(env,true)">回滚</button>
            </template>
          </div>
        </section>
      </div>
      <section class="panel release-history">
        <div class="section-head"><h2>发版记录</h2>
          <label class="control"><select v-model="filter" aria-label="筛选环境" @change="load()">
            <option value="">全部环境</option><option v-for="(name,key) in environments" :key="key" :value="key">{{ name }}</option>
          </select><Icon name="down" :size="14"/></label>
        </div>
        <table v-if="data.items.length"><thead><tr><th>发版单</th><th>版本</th><th>环境</th><th>状态</th><th class="release-wide">申请人 / 审批人</th><th class="release-wide">提交时间</th><th aria-label="详情"></th></tr></thead>
          <tbody><tr v-for="item in data.items" :key="item.id" @click="inspect(item.id)">
            <td><button>#{{ item.id }} · {{ item.rollback?'回滚':'发布' }}</button></td>
            <td :title="item.version">{{ item.version }}<small>{{ item.git_sha.slice(0,8) }}</small></td>
            <td>{{ environments[item.environment] }}</td><td><span :class="['badge',item.status]">{{ states[item.status] }}</span></td>
            <td class="release-wide">{{ item.requester }} / {{ item.reviewer || '—' }}</td>
            <td class="release-wide">{{ stamp(item.created_at) }}</td><td><Icon name="right" :size="15"/></td>
          </tr></tbody>
        </table>
        <p v-else>暂无{{ filter?environments[filter]:'' }}发版记录</p>
        <div v-if="data.total" class="pager">
          <span>共 {{ data.total }} 条</span>
          <button class="icon-btn" :disabled="data.page===1" aria-label="上一页" @click="load(data.page-1)"><Icon name="left"/></button>
          {{ data.page }} / {{ data.pages }}
          <button class="icon-btn" :disabled="data.page===data.pages" aria-label="下一页" @click="load(data.page+1)"><Icon name="right"/></button>
        </div>
      </section>
    </template>
    <p v-else-if="loading">正在加载应用…</p>
  </main>
  <dialog ref="dialog" class="release-dialog" aria-labelledby="release-title"
          @cancel="busy && $event.preventDefault()" @close="ticket++">
    <div class="section-head">
      <h2 id="release-title">{{ titles[mode] }}{{ mode==='detail' && detail ? ' #'+detail.id : '' }}</h2>
      <button class="icon-btn" aria-label="关闭" :disabled="busy" @click="dialog?.close()"><Icon name="close"/></button>
    </div>
    <p v-if="issue" class="notice" role="alert">{{ issue }}</p>
    <form v-if="mode==='create'" @submit.prevent="create">
      <label class="field">应用名称<input v-model.trim="draft.name" required maxlength="80" placeholder="例如 订单服务"/></label>
      <label class="field">应用标识<input v-model.trim="draft.slug" required pattern="[a-z][a-z0-9\-]{1,39}" maxlength="40" placeholder="order-api" title="小写字母开头，可用数字和短横线，共 2 到 40 位"/></label>
      <label class="field">Git 仓库<input v-model.trim="draft.repository" type="url" required maxlength="300" pattern="https://.+" placeholder="https://github.com/org/order-api.git"/></label>
      <p>请使用不含凭据的 HTTPS 地址。应用标识和仓库登记后固定，用于核对镜像来源。</p>
      <button class="primary" :disabled="busy || !draft.name">登记应用</button>
    </form>
    <div v-else-if="mode==='setup' && app" class="release-guide">
      <label class="field">{{ app.name }} · 目标环境
        <select v-model="setupEnv"><option v-for="(name,key) in environments" :key="key" :value="key">{{ name }}环境</option></select>
      </label>
      <strong>1　从 Git 构建或导入本地镜像</strong>
      <p>在宿主机指定可信仓库路径和分支，确保 origin 与登记地址一致，根目录有 Dockerfile。下面的执行器会每 30 秒检查新提交，构建成功后仍需申请发布。去掉 --auto 可改为手动申请构建。</p>
      <pre>python3 scripts/release.py source {{ app.slug }} /path/to/repo --branch main --auto
python3 scripts/release.py watch-builds</pre>
      <p>已有镜像可直接导入。OCI 标签 org.opencontainers.image.source 和 org.opencontainers.image.revision 应分别为仓库地址和完整提交号。</p>
      <pre>python3 scripts/release.py import {{ app.slug }} v1.0.0 your-image:tag</pre>
      <strong>2　准备独立的 Compose 配置</strong>
      <p>在运维中心宿主机的项目根目录运行。修改示例的端口和健康检查，保留 app 服务及镜像变量。</p>
      <pre>mkdir -p deploy/targets/{{ app.slug }}
cp -n deploy/releases/target.example.yaml deploy/targets/{{ app.slug }}/{{ setupEnv }}.yaml</pre>
      <p>在运维中心宿主机绑定环境。默认部署到本机。远程部署时，在命令末尾加上 --context 和已配置的 SSH Docker Context 名称。</p>
      <pre>python3 scripts/release.py bind {{ app.slug }} {{ setupEnv }}{{ envTarget(setupEnv)?.docker_context ? ' --context '+envTarget(setupEnv)?.docker_context : '' }}</pre>
      <strong>3　提交发版单，审批后执行</strong>
      <p>刷新页面后选择版本并申请发布。审批通过后，按详情中的命令执行。若要自动处理所有已批准的发版单，可在宿主机前台运行以下命令。</p>
      <pre>python3 scripts/release.py watch</pre>
    </div>
    <form v-else-if="(mode==='submit'||mode==='rollback') && target && app" @submit.prevent="submit">
      <strong>{{ app.name }} · {{ environments[target.environment] }}环境</strong>
      <p>部署目标　{{ target.docker_context || '本机' }}</p>
      <p>当前版本　{{ target.version || '尚未发布' }}</p>
      <label v-if="mode==='submit'" class="field">目标版本
        <select v-model="artifactId" required>
          <option disabled :value="0">请选择已登记的镜像版本</option>
          <option v-for="a in data?.artifacts.filter(a=>a.id!==target?.artifact_id)" :key="a.id" :value="a.id">{{ a.version }} · {{ a.git_sha.slice(0,12) }}</option>
        </select>
      </label>
      <strong v-else>回滚至 {{ artifact?.version }}</strong>
      <dl v-if="artifact"><dt>Git 提交</dt><dd>{{ artifact.git_sha }}</dd><dt>镜像 ID</dt><dd>{{ artifact.image_id }}</dd></dl>
      <label class="field">{{ mode==='rollback'?'回滚原因':'发布说明' }}<textarea v-model="note" required maxlength="500" rows="3" placeholder="说明本次变更及影响范围，请勿填写密钥或密码"></textarea></label>
      <p v-if="['prod','stage'].includes(target.environment)" class="notice">此环境需要另一名管理员审批。</p>
      <button class="primary" :disabled="busy || !artifact || !note.trim()">提交申请</button>
    </form>
    <div v-else-if="mode==='detail' && detail" class="release-detail">
      <div class="env-title">
        <strong>{{ detail.name }} · {{ environments[detail.environment] }}环境</strong>
        <span :class="['badge',detail.status]">{{ states[detail.status] }}</span>
      </div>
      <div class="release-change">{{ detail.rollback?'回滚':'发布' }}　{{ detail.previous_version || '首次发布' }} → {{ detail.version }}</div>
      <dl>
        <dt>部署目标</dt><dd>{{ detail.docker_context || '本机' }}</dd>
        <dt>申请人</dt><dd>{{ detail.requester }}</dd>
        <dt>审批人</dt><dd>{{ detail.reviewer || '—' }}</dd>
        <dt>变更说明</dt><dd>{{ detail.note }}</dd>
        <dt>Git 提交</dt><dd>{{ detail.git_sha }}</dd>
        <dt>镜像 ID</dt><dd>{{ detail.image_id }}</dd>
        <dt>配置摘要</dt><dd>{{ detail.config_hash }}</dd>
      </dl>
      <div class="env-title"><strong>部署日志</strong><small v-if="['pending','approved','running','blocked'].includes(detail.status)">每 2 秒更新</small></div>
      <ol aria-live="polite" aria-label="部署日志">
        <li v-for="entry in detail.logs" :key="entry.id">
          <small>{{ stamp(entry.created_at) }} · {{ entry.actor || '本机执行器' }}</small>{{ entry.message }}
        </li>
      </ol>
      <template v-if="admin && ['pending','approved'].includes(detail.status)">
        <p v-if="detail.status==='approved'">等待执行器接单。可在宿主机手动执行。</p>
        <pre v-if="detail.status==='approved'">python3 scripts/release.py deploy {{ detail.id }}</pre>
        <template v-else-if="canReview">
          <label class="field">审批意见<input v-model="note" maxlength="300" placeholder="驳回时必填"/></label>
        </template>
        <p v-else class="notice">请另一名管理员登录并审批此申请。</p>
        <div class="actions">
          <button :disabled="busy" @click="review('cancel')">取消申请</button>
          <template v-if="detail.status==='pending' && canReview">
            <button class="secondary" :disabled="busy || !note.trim()" @click="review('reject')">驳回</button>
            <button class="primary" :disabled="busy" @click="review('approve')">审批通过</button>
          </template>
        </div>
      </template>
      <template v-if="admin && ['running','blocked'].includes(detail.status)">
        <p>若执行器已中断，请先确认没有部署正在进行，检查容器状态后在宿主机核对结果。</p>
        <pre>python3 scripts/release.py reconcile {{ detail.id }}</pre>
      </template>
    </div>
    <p v-else-if="!issue">正在加载详情…</p>
  </dialog>
</template>
