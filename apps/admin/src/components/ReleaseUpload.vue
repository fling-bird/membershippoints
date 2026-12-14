<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request } from '../api'
const props = defineProps({ version: String, locked: Boolean, disabled: Boolean })
const emit = defineEmits(['uploaded', 'busy'])
const config = ref(null), error = ref(''), busy = ref(false), stage = ref(''), progress = ref(0), filename = ref(''), pending = ref(null)
const validVersion = computed(() => /^\d+\.\d+\.\d+$/.test(props.version || ''))
let xhr, generation = 0
async function loadConfig() {
  error.value = ''
  try { config.value = await request('/admin/services/releases/upload-config') }
  catch (e) { error.value = e.message }
}
function setBusy(value) { busy.value = value; emit('busy', value) }
function putFile(url, headers, file) {
  return new Promise((resolve, reject) => {
    xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    xhr.timeout = 3600000
    for (const [key, value] of Object.entries(headers)) xhr.setRequestHeader(key, value)
    xhr.upload.onprogress = event => { if (event.lengthComputable) progress.value = Math.round(event.loaded / event.total * 100) }
    xhr.onload = () => xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(`OSS 上传失败（${xhr.status}），请重试或检查存储权限`))
    xhr.onerror = () => reject(new Error('上传连接失败，请检查网络及 OSS 跨域配置；也可点击“校验上传结果”确认文件是否已上传'))
    xhr.ontimeout = () => reject(new Error('上传超时，请校验上传结果或重新上传'))
    xhr.onabort = () => reject(new Error('上传已取消'))
    // No application Authorization header or cookie is sent to OSS.
    xhr.send(file)
  })
}
async function verify() {
  if (!pending.value || busy.value) return
  const current = ++generation
  setBusy(true); error.value = ''; stage.value = '正在校验上传结果'
  try {
    const result = await request('/admin/services/releases/verify-upload', { method: 'POST', body: JSON.stringify({ upload_token: pending.value.upload_token }) })
    if (current !== generation) return
    emit('uploaded', { ...result, upload_token: pending.value.upload_token })
    stage.value = '上传完成，保存版本后生效'; pending.value = null
  } catch (e) { if (current === generation) error.value = e.message }
  finally { if (current === generation) setBusy(false) }
}
async function selectFile(event) {
  const file = event.target.files?.[0]; event.target.value = ''
  if (!file || busy.value || props.disabled || props.locked) return
  error.value = ''
  if (!validVersion.value) { error.value = '请先填写版本号，例如 1.2.0'; return }
  if (!config.value?.configured) { error.value = 'OSS 尚未配置'; return }
  if (!config.value.extensions.some(ext => file.name.toLowerCase().endsWith(ext)) || !file.size || file.size > config.value.max_bytes) {
    error.value = `请选择 EXE、MSI 或 ZIP 文件，大小不超过 ${Math.floor(config.value.max_bytes / 1024 / 1024)} MB`; return
  }
  const current = ++generation
  const version = props.version
  pending.value = null; filename.value = file.name; progress.value = 0; stage.value = '正在计算 SHA-256'; setBusy(true)
  try {
    if (!crypto.subtle) throw new Error('请通过 HTTPS 或 localhost 打开后台，以计算安装包校验值')
    const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
    if (current !== generation) return
    const sha256 = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
    const ticket = await request('/admin/services/releases/presign', { method: 'POST', body: JSON.stringify({ version, filename: file.name, size: file.size, sha256 }) })
    if (current !== generation) return
    pending.value = ticket; stage.value = '正在直传至 OSS'
    await putFile(ticket.upload_url, ticket.upload_headers, file)
    if (current !== generation) return
    setBusy(false)
    await verify()
  } catch (e) { if (current === generation) { error.value = e.message; setBusy(false) } }
}
watch(() => props.version, () => { generation++; xhr?.abort(); setBusy(false); pending.value = null; stage.value = ''; filename.value = ''; error.value = ''; progress.value = 0 })
onMounted(loadConfig)
onBeforeUnmount(() => { generation++; xhr?.abort(); emit('busy', false) })
</script>
<template>
  <div class="release-upload">
    <p v-if="locked">该版本已经发布，安装包不可替换；请创建新版本。</p>
    <template v-else>
      <n-alert v-if="config && !config.configured" type="warning" :show-icon="false">尚未配置 OSS，配置完成后可上传安装包。<n-button text @click="loadConfig">重新检查</n-button></n-alert>
      <label class="upload-picker">
        <span>{{ busy ? '正在处理安装包…' : '选择安装包并上传' }}</span>
        <input type="file" accept=".exe,.msi,.zip" :disabled="disabled || busy || !config?.configured || !validVersion" @change="selectFile" />
      </label>
      <p class="upload-help">{{ validVersion ? '支持 EXE、MSI、ZIP' : '先填写版本号，再选择安装包' }}<template v-if="config"> · 最大 {{ Math.floor(config.max_bytes / 1024 / 1024) }} MB</template>。安装包直接上传至 OSS。</p>
      <p v-if="filename">{{ filename }}</p>
      <n-skeleton v-if="busy && stage === '正在计算 SHA-256'" text :repeat="2" />
      <n-progress v-else-if="busy" type="line" :percentage="progress" :processing="true" />
      <p v-if="stage" role="status">{{ stage }}</p>
      <n-button v-if="busy && stage === '正在直传至 OSS'" size="small" @click="xhr?.abort()">取消上传</n-button>
      <n-button v-if="pending && !busy" size="small" @click="verify">校验上传结果</n-button>
    </template>
    <n-alert v-if="error" type="error" style="margin-top:12px">{{ error }}<n-button v-if="!config" text @click="loadConfig">重试</n-button></n-alert>
  </div>
</template>
<style scoped>
.release-upload { padding:16px; border:1px solid #e7e3da; border-radius:8px; width:100%; }
.upload-picker { display:grid; gap:8px; font-size:14px; line-height:20px; font-weight:500; }
.upload-picker input { max-width:100%; }
.upload-picker input:focus-visible { outline:2px solid #1d3f6e; outline-offset:2px; }
.upload-help { color:#6b7280; font-size:12px; line-height:16px; }
.release-upload p { overflow-wrap:anywhere; }
</style>
