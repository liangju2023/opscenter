<script setup lang="ts">
import { ref, watch } from 'vue'
import { request } from '../api/accounts'
import { template, type ImportResult } from '../api/assets'
import Icon from './Icon.vue'

const emit = defineEmits<{ done: [n: number]; close: []; busy: [value: boolean] }>()
const content = ref('')
const fileName = ref('')
const busy = ref(false)
watch(busy, value => emit('busy', value), { flush:'sync' })
const error = ref('')
const result = ref<ImportResult>()

async function validate(file?: File) {
  if (!file || busy.value) return
  fileName.value = file.name
  error.value = content.value = ''
  result.value = undefined
  if (file.size > 512 * 1024 || !file.size) {
    error.value = '请选择不超过 512 KB 的非空 CSV 文件'
    return
  }
  busy.value = true
  try {
    content.value = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer())
  } catch {
    error.value = '无法读取文件，请另存为 UTF-8 CSV 后重试'
  } finally { busy.value = false }
  if (content.value) await submit(false)
}
async function submit(confirm: boolean) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    result.value = await request<ImportResult>('assets/import', {content: content.value, confirm})
    if (result.value.imported) emit('done', result.value.count)
  } catch (e) {
    result.value = undefined
    error.value = (e as Error).message
  } finally { busy.value = false }
}
function pick(event: Event) {
  const input = event.target as HTMLInputElement
  validate(input.files?.[0])
  input.value = ''
}
</script>

<template>
  <section class="asset-import">
    <div class="import-help">
      <button class="text-action" @click="template"><Icon name="download" :size="16"/>下载 CSV 模板</button>
      <p>必填资产名称、IP 地址和环境。环境填写生产、预发、测试、开发或其他。状态可填使用中、维护中或已下线，留空默认使用中。</p>
      <p>新分组会自动创建。同一环境内名称不能重复，发现错误时整批不写入。请勿上传任何凭据。</p>
    </div>
    <label class="file-field" @dragover.prevent @drop.prevent="validate($event.dataTransfer?.files[0])">
      <Icon name="upload" :size="24"/>
      <strong>{{ busy ? '正在处理…' : fileName || '选择或拖入 CSV 文件' }}</strong>
      <small>UTF-8 · 最多 500 条 · 512 KB</small>
      <input type="file" accept=".csv,text/csv" :disabled="busy" aria-label="选择 CSV 文件" @change="pick"/>
    </label>
    <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    <div v-if="result?.errors.length" class="import-errors" role="alert">
      <strong>发现 {{ result.errors.length }} 处错误，未导入数据</strong>
      <p v-for="issue in result.errors" :key="issue">{{ issue }}</p>
    </div>
    <div v-else-if="result?.count">
      <p class="preview-title">待导入 {{ result.count }} 台服务器{{ result.count>5 ? '，预览前 5 条' : '' }}</p>
      <div class="account-table">
        <table>
          <thead><tr><th>资产名称</th><th>IP 地址</th><th>环境</th><th>分组</th></tr></thead>
          <tbody><tr v-for="(s,i) in result.preview" :key="i"><td>{{ s.name }}</td><td>{{ s.ip }}</td><td>{{ s.environment }}</td><td>{{ s.group_name }}</td></tr></tbody>
        </table>
      </div>
    </div>
    <div class="asset-footer">
      <button class="secondary" :disabled="busy" @click="emit('close')">取消</button>
      <button class="primary" :disabled="busy || !result?.count" @click="submit(true)">确认导入</button>
    </div>
  </section>
</template>
