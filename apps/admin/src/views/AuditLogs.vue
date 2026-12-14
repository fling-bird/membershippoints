<script setup>
import { h, onMounted, reactive, ref } from 'vue'
import { NTag, useMessage } from 'naive-ui'
import { auditText, downloadCsv, fetchAll, fmt } from '../api'
import { useTable } from '../composables/useTable'
import Icon from '../components/Icon.vue'

const message = useMessage()
const filters = reactive({ action: null, actor_type: null })
const table = useTable('/admin/audit-logs', filters)
const exporting = ref(false)

const actionOptions = Object.entries(auditText).map(([value, label]) => ({ label, value }))
const actorText = { ADMIN: '管理员', CLIENT: '会员', SYSTEM: '系统' }
const targetText = { task_settings: '统一任务配置', customer: '会员', login_account: '账号', points_plan: '方案', task_order: '任务', admin_user: '管理员', points_redemption: '兑换', points_adjustment: '积分调整', export: '导出' }

function actor(row) {
  if (row.actor_type === 'ADMIN') return row.actor_name || (row.actor_id ? `管理员 #${row.actor_id}` : '系统')
  return `${actorText[row.actor_type] || row.actor_type}${row.actor_id ? ` #${row.actor_id}` : ''}`
}

function details(value) {
  if (!value || !Object.keys(value).length) return '—'
  return Object.entries(value).map(([key, v]) => `${key}: ${Array.isArray(v) ? v.join('、') : typeof v === 'object' && v !== null ? JSON.stringify(v) : v}`).join('；')
}

const columns = [
  { title: '时间', key: 'created_at', width: 170, render: row => h('span', { class: 'muted' }, fmt(row.created_at)) },
  { title: '操作者', key: 'actor', width: 150, render: row => actor(row) },
  {
    title: '动作',
    key: 'action',
    width: 150,
    render: row => h(NTag, { size: 'small', bordered: false, type: row.action.includes('PII') ? 'warning' : row.action.includes('ADJUSTMENT') ? 'error' : 'default' }, { default: () => auditText[row.action] || row.action }),
  },
  { title: '对象', key: 'target', width: 130, render: row => row.target_type ? `${targetText[row.target_type] || row.target_type} #${row.target_id || '-'}` : '—' },
  { title: '详情', key: 'details', minWidth: 260, ellipsis: { tooltip: true }, render: row => h('span', { class: 'muted', style: 'font-size:12px' }, details(row.details)) },
]

async function exportCsv() {
  exporting.value = true
  try {
    const rows = await fetchAll('/admin/audit-logs', filters)
    await downloadCsv(`审计日志_${new Date().toISOString().slice(0, 10)}`, [
      { title: '时间', value: r => fmt(r.created_at) },
      { title: '操作者', value: actor },
      { title: '动作', value: r => auditText[r.action] || r.action },
      { title: '对象', value: r => `${r.target_type || ''} ${r.target_id || ''}` },
      { title: '详情', value: r => details(r.details) },
    ], rows)
  } catch (error) {
    message.error(error.message)
  } finally {
    exporting.value = false
  }
}

onMounted(table.load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <div class="eyebrow">系统</div>
        <h1>审计日志</h1>
        <p>敏感操作只追加、不修改，查看身份信息和调整积分都会留痕。</p>
      </div>
    </div>
    <div class="toolbar">
      <n-select v-model:value="filters.action" clearable filterable placeholder="全部动作" style="width:200px" :options="actionOptions" @update:value="table.search" />
      <n-select v-model:value="filters.actor_type" clearable placeholder="全部操作者" style="width:140px" :options="Object.entries(actorText).map(([value, label]) => ({ label, value }))" @update:value="table.search" />
      <div class="spacer" />
      <n-button @click="table.load">
        <template #icon><Icon name="refresh" :size="15" /></template>
        刷新
      </n-button>
      <n-button :loading="exporting" @click="exportCsv">
        <template #icon><Icon name="download" :size="15" /></template>
        导出
      </n-button>
    </div>
    <div class="table-card">
      <n-data-table
        remote
        :columns="columns"
        :data="table.rows.value"
        :loading="table.loading.value"
        :pagination="table.pagination"
        :row-key="row => row.id"
        :bordered="false"
        :scroll-x="900"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>
  </div>
</template>
