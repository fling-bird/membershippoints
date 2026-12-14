<script setup>
import { computed, h, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { NButton, NDropdown, NProgress, NTag, useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { downloadCsv, expiry, fetchAll, fmt, fmtDate, number, percent, request, statusText } from '../api'
import { useTable } from '../composables/useTable'
import ActionModal from './ActionModal.vue'
import AccountDrawer from './AccountDrawer.vue'
import CredentialsModal from './CredentialsModal.vue'
import Icon from './Icon.vue'

const props = defineProps({
  customerId: { type: Number, default: null },
  showSummary: { type: Boolean, default: true },
})
const emit = defineEmits(['changed'])
const message = useMessage()
const dialog = useDialog()
const filters = reactive({ customer_id: props.customerId, q: '', status: null, device: null, expiry: null })
const table = useTable('/admin/accounts', filters, { sort: 'username' })
const checked = ref([])
const current = ref(null)
const creds = reactive({ show: false, items: [], title: '' })
const exporting = ref(false)
const taskLimit = reactive({ show: false, account: null, value: null, busy: false, error: '' })
const validTaskLimit = computed(() => Number.isInteger(taskLimit.value) && taskLimit.value >= 1 && taskLimit.value <= 1000)
async function saveTaskLimit() {
  if (!validTaskLimit.value || taskLimit.busy || !writable.value) return
  taskLimit.busy = true
  taskLimit.error = ''
  try {
    await request(`/admin/accounts/${taskLimit.account.id}/task-limit`, { method: 'PATCH', body: JSON.stringify({ max_active_tasks: taskLimit.value }) })
    taskLimit.show = false
    message.success('同时接单上限已更新')
    reload()
  } catch (error) { taskLimit.error = error.message }
  finally { taskLimit.busy = false }
}
const visiblePasswords = reactive({}), passwordLoading = reactive({})
const passwordTimers = new Map()
let passwordGeneration = 0
function hidePassword(id) {
  delete visiblePasswords[id]
  clearTimeout(passwordTimers.get(id)); passwordTimers.delete(id)
}
function clearPasswords() {
  passwordGeneration++
  for (const id of Object.keys(visiblePasswords)) hidePassword(id)
}
async function revealPassword(row) {
  if (passwordLoading[row.id]) return
  const generation = passwordGeneration
  passwordLoading[row.id] = true
  try {
    const result = await request(`/admin/accounts/${row.id}/password/reveal`, {method:'POST'})
    if (generation !== passwordGeneration) return
    visiblePasswords[row.id] = result.password
    passwordTimers.set(String(row.id), setTimeout(() => hidePassword(String(row.id)), 60000))
  } catch (error) { message.error(error.message) }
  finally { delete passwordLoading[row.id] }
}
watch(table.rows, clearPasswords)
onBeforeUnmount(clearPasswords)
const writable = computed(() => can('account:write'))
const summary = computed(() => table.extra.value.summary || {})

const sortOptions = [
  { label: '按会员和编号', value: 'username' },
  { label: '最新开户', value: '-created_at' },
  { label: '已发放最多', value: '-issued_points' },
  { label: '可用最多', value: '-available_points' },
]

function rowActions(row) {
  const options = [
    { label: '设置同时接单上限', key: 'task-limit' },
    { label: '解绑设备', key: 'unbind', disabled: !row.device_bound },
    { label: '重置密码', key: 'reset' },
    { type: 'divider', key: 'd1' },
    { label: row.status === 'ACTIVE' ? '停用账号' : '启用账号', key: 'toggle' },
  ]
  return h('div', { class: 'row-actions' }, [
    h(NButton, { size: 'small', quaternary: true, type: 'primary', onClick: () => (current.value = row) }, { default: () => '详情' }),
    writable.value ? h(NDropdown, { trigger: 'click', options, onSelect: key => onRowAction(key, row) }, {
      default: () => h(NButton, { size: 'small', quaternary: true }, { icon: () => h(Icon, { name: 'more', size: 16 }) }),
    }) : null,
  ])
}

const columns = computed(() => [
  ...(writable.value ? [{ type: 'selection', width: 44 }] : []),
  {
    title: '账号',
    key: 'username',
    width: 170,
    render: row => h('a', { class: 'username', style: 'cursor:pointer', onClick: () => (current.value = row) }, row.username),
  },
  { title: '开户时间', key: 'created_at', width: 180, render: row => fmt(row.created_at) },
  {
    title: '密码', key: 'password', width: 240,
    render: row => {
      if (!can('password:read')) return h('span', {class:'muted'}, '无查看权限')
      if (!row.password_recorded) return h('div', [
        h('span', {class:'muted'}, '旧密码不可还原'),
        h(NButton, {size:'small',text:true,type:'primary',onClick:()=>onRowAction('reset',row)}, {default:()=> '重置后查看'}),
      ])
      return h('div', {style:'display:flex;align-items:center;gap:10px'}, [
        h('span', {class:'mono',style:'white-space:pre-wrap;overflow-wrap:anywhere'}, visiblePasswords[row.id] ?? '••••••••'),
        h(NButton, {size:'small',text:true,type:'primary',loading:passwordLoading[row.id],onClick:()=>visiblePasswords[row.id] ? hidePassword(String(row.id)) : revealPassword(row)}, {default:()=>visiblePasswords[row.id]?'隐藏':'查看'}),
      ])
    },
  },
  ...(props.customerId ? [] : [{
    title: '会员',
    key: 'customer_name',
    width: 120,
    render: row => h(RouterLink, { to: `/customers/${row.customer_id}`, class: 'cell-main', style: 'text-decoration:none' }, { default: () => row.customer_name }),
  }]),
  {
    title: '累计净发放', key: 'issued_points', minWidth: 140,
    render: row => h('span', number(row.issued_points)),
  },
  { title: '同时接单上限', key: 'max_active_tasks', width: 130, render: row => h('span', `${row.max_active_tasks} 个`) },
  {
    title: '可用',
    key: 'available_points',
    align: 'right',
    width: 100,
    render: row => h('span', { class: 'num' }, number(row.available_points)),
  },
  {
    title: '冻结',
    key: 'frozen_points',
    align: 'right',
    width: 90,
    render: row => h('span', { class: row.frozen_points ? 'num gold' : 'num muted' }, number(row.frozen_points)),
  },
  {
    title: '设备',
    key: 'device',
    width: 90,
    render: row => h(NTag, { size: 'small', bordered: false, type: row.device_bound ? 'success' : 'default' }, { default: () => (row.device_bound ? '已绑定' : '未绑定') }),
  },
  {
    title: '状态',
    key: 'status',
    width: 80,
    render: row => h(NTag, { size: 'small', type: row.status === 'ACTIVE' ? 'success' : 'error', bordered: false }, { default: () => statusText[row.status] }),
  },
  {
    title: '到期时间',
    key: 'expires_at',
    width: 150,
    render: row => row.expires_at ? h(NTag, { size: 'small', bordered: false, type: expiry(row.expires_at).type }, { default: () => expiry(row.expires_at).text }) : h('span', { class: 'muted' }, '未设置'),
  },
  { title: '', key: 'actions', width: 110, align: 'right', render: rowActions },
])

function reload() {
  checked.value = []
  table.load()
  emit('changed')
}

async function onRowAction(key, row) {
  if (key === 'task-limit') {
    if (!writable.value || taskLimit.busy) return
    Object.assign(taskLimit, { show: true, account: row, value: row.max_active_tasks, error: '' })
    return
  }

  if (key === 'unbind') return confirmRun('解绑设备', `确认解绑 ${row.username} 的设备？会员需重新登录。`, () => request(`/admin/accounts/${row.id}/unbind-device`, { method: 'POST' }), '设备已解绑')
  if (key === 'toggle') {
    const next = row.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE'
    return confirmRun(next === 'DISABLED' ? '停用账号' : '启用账号', `确认${next === 'DISABLED' ? '停用' : '启用'} ${row.username}？`, () => request(`/admin/accounts/${row.id}/status`, { method: 'PATCH', body: JSON.stringify({ status: next }) }), '账号状态已更新')
  }
  if (key === 'reset') {
    dialog.warning({
      title: '重置密码',
      content: `确认为 ${row.username} 生成新密码？旧密码会立即失效。`,
      positiveText: '重置',
      negativeText: '取消',
      onPositiveClick: async () => {
        try {
          const data = await request(`/admin/accounts/${row.id}/reset-password`, { method: 'POST', body: '{}' })
          Object.assign(creds, { show: true, title: '新密码', items: [{ account_id: row.id, username: row.username, initial_password: data.temporary_password }] })
          hidePassword(String(row.id)); await table.load()
        } catch (error) {
          message.error(error.message)
        }
      },
    })
  }
}

function confirmRun(title, content, fn, okText) {
  dialog.warning({
    title,
    content,
    positiveText: '确认',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await fn()
        message.success(okText)
        reload()
      } catch (error) {
        message.error(error.message)
      }
    },
  })
}

async function runBatch(action) {
  const result = await request('/admin/accounts/batch', { method: 'POST', body: JSON.stringify({ ids: checked.value, action }) })
  if (action === 'reset_password') {
    Object.assign(creds, { show: true, title: `已重置 ${result.credentials.length} 个账号的密码`, items: result.credentials })
  } else {
    message.success(`已处理 ${result.updated} 个账号`)
  }
  reload()
}

function batch(action) {
  const labels = { enable: '批量启用', disable: '批量停用', reset_password: '批量重置密码' }
  dialog.warning({
    title: labels[action],
    content: `将对选中的 ${checked.value.length} 个账号执行「${labels[action]}」。`,
    positiveText: '确认',
    negativeText: '取消',
    onPositiveClick: () => runBatch(action).catch(error => message.error(error.message)),
  })
}

async function exportCsv() {
  exporting.value = true
  try {
    const { page, page_size, ...params } = table.params()
    const rows = await fetchAll('/admin/accounts', params)
    await downloadCsv(`会员账号_${new Date().toISOString().slice(0, 10)}`, [
      { title: '账号', value: r => r.username },
      { title: '会员', value: r => r.customer_name },
      { title: '同时接单上限', value: r => r.max_active_tasks },
      { title: '已发放', value: r => r.issued_points },
      { title: '可用', value: r => r.available_points },
      { title: '冻结', value: r => r.frozen_points },
      { title: '已兑换', value: r => r.redeemed_points },
      { title: '设备', value: r => (r.device_bound ? '已绑定' : '未绑定') },
      { title: '状态', value: r => statusText[r.status] },
      { title: '开户时间', value: r => fmt(r.created_at) },
      { title: '到期时间', value: r => fmt(r.expires_at) },
    ], rows)
    message.success(`已导出 ${rows.length} 条`)
  } catch (error) {
    message.error(error.message)
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  table.load()
})

defineExpose({ reload: () => table.load() })
</script>

<template>
  <div>
    <div v-if="showSummary" class="stat-strip">
      <div><small>账号数</small><b>{{ number(table.pagination.itemCount) }}</b></div>
      <div v-if="!customerId"><small>涉及会员</small><b>{{ number(summary.customer_count) }}</b></div>
      <div><small>已发放</small><b>{{ number(summary.issued_points) }}</b><em>积分（无累计上限）</em></div>
      <div><small>可用 / 冻结</small><b>{{ number(summary.available_points) }}</b><em>/ {{ number(summary.frozen_points) }}</em></div>
    </div>

    <div class="toolbar">
      <n-input v-model:value="filters.q" clearable :placeholder="customerId ? '搜索账号' : '搜索账号或会员名'" style="width:220px" @keyup.enter="table.search" @clear="table.search">
        <template #prefix><Icon name="search" :size="15" /></template>
      </n-input>
      <n-select v-model:value="filters.status" clearable placeholder="全部状态" style="width:120px" :options="[{ label: '启用', value: 'ACTIVE' }, { label: '停用', value: 'DISABLED' }]" @update:value="table.search" />
      <n-select v-model:value="filters.device" clearable placeholder="设备绑定" style="width:120px" :options="[{ label: '已绑定', value: 'bound' }, { label: '未绑定', value: 'unbound' }]" @update:value="table.search" />
      <n-select v-model:value="filters.expiry" clearable placeholder="到期情况" style="width:130px" :options="[{ label: '已到期', value: 'expired' }, { label: '3 天内到期', value: 'soon' }]" @update:value="table.search" />
      <div class="spacer" />
      <n-select :value="table.sortKey.value" style="width:150px" :options="sortOptions" @update:value="table.onSort" />
      <n-button :loading="exporting" @click="exportCsv">
        <template #icon><Icon name="download" :size="15" /></template>
        导出
      </n-button>
    </div>
    <div v-if="checked.length" class="batch-bar">
      已选 <b>{{ checked.length }}</b> 个账号
      <n-divider vertical />
      <n-button size="small" @click="batch('enable')">启用</n-button>
      <n-button size="small" @click="batch('disable')">停用</n-button>
      <n-button size="small" @click="batch('reset_password')">重置密码并导出</n-button>
      <div style="flex:1" />
      <n-button size="small" quaternary @click="checked = []">取消选择</n-button>
    </div>
    <div class="table-card">
      <n-data-table
        remote
        :columns="columns"
        :data="table.rows.value"
        :loading="table.loading.value"
        :pagination="table.pagination"
        :row-key="row => row.id"
        :checked-row-keys="checked"
        :bordered="false"
        :scroll-x="1750"
        @update:checked-row-keys="keys => checked = keys"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>

    <ActionModal :show="taskLimit.show" title="设置同时接单上限" confirm-text="保存上限" :busy="taskLimit.busy" :disabled="!validTaskLimit" :error="taskLimit.error" @cancel="taskLimit.show = false" @confirm="saveTaskLimit">
      <p>账号：<strong>{{ taskLimit.account?.username }}</strong></p>
      <n-form label-placement="top" :disabled="taskLimit.busy" @submit.prevent="saveTaskLimit">
        <n-form-item label="同时接单上限" :validation-status="validTaskLimit ? undefined : 'error'" :feedback="validTaskLimit ? '可设置 1 至 1,000 个任务' : '请输入 1 至 1,000 的整数'">
          <n-input-number v-model:value="taskLimit.value" :min="1" :max="1000" :precision="0" style="width:100%" @keyup.enter="saveTaskLimit" />
        </n-form-item>
      </n-form>
      <n-alert type="info" :show-icon="false">调低上限不会取消已领取任务，已有任务继续计时和结算。</n-alert>
    </ActionModal>
    <AccountDrawer :account="current" @close="current = null" @changed="reload" />
    <CredentialsModal v-model:show="creds.show" :title="creds.title" :items="creds.items" filename="账号新密码" />

  </div>
</template>

<style scoped>
:deep(.row-actions) { display: inline-flex; gap: 2px; }
</style>
