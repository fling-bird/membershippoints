<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import OrderInventory from '../components/OrderInventory.vue'
import { NButton, NTag, useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { downloadCsv, fetchAll, fmt, number, request, statusText } from '../api'
import { useTable } from '../composables/useTable'
import Icon from '../components/Icon.vue'

const route = useRoute(), router = useRouter()
const section = computed({
  get: () => ['inventory', 'removed'].includes(route.query.tab) ? route.query.tab : 'records',
  set: value => router.replace({ query: { ...route.query, tab: value } }),
})
const message = useMessage()
const dialog = useDialog()
const filters = reactive({ status: '', q: '' })
const table = useTable('/admin/tasks', filters)
const exporting = ref(false)

const counts = computed(() => table.extra.value.status_counts || {})
const tabs = computed(() => ['CLAIMED', 'COMPLETED', 'EXPIRED', 'CANCELLED', ...(counts.value.AVAILABLE ? ['AVAILABLE'] : [])].map(name => ({ name, label: name === 'AVAILABLE' ? '历史待领取' : statusText[name] })))
const tagType = { CLAIMED: 'info', AVAILABLE: 'warning', COMPLETED: 'success', EXPIRED: 'error', CANCELLED: 'default' }

const columns = computed(() => [
  { title: '池中订单', key: 'pool_order_id', width: 120, render: row => row.pool_order_id ? `订单 #${row.pool_order_id}` : '历史任务' },
  { title: '任务', key: 'id', width: 90, render: row => h('span', { class: 'mono muted' }, `#${row.id}`) },
  {
    title: '账号',
    key: 'username',
    minWidth: 160,
    render: row => h('div', [h('span', { class: 'username' }, row.username), h('span', { class: 'cell-sub' }, row.customer_name)]),
  },
  { title: 'IP 线路', key: 'ip_line', width: 150, ellipsis: { tooltip: true }, render: row => row.ip_line || '—' },
  { title: '任务类型', key: 'task_type', width: 150, ellipsis: { tooltip: true }, render: row => row.task_type || '—' },
  { title: '单价（积分/小时）', key: 'unit_points', width: 150, render: row => row.unit_points ?? '历史固定积分' },
  { title: '积分', key: 'points', width: 110, align: 'right', render: row => h('span', { class: 'num' }, number(row.issued_points || row.points)) },
  { title: '时长', key: 'duration_seconds', width: 90, render: row => `${Math.round((row.duration_seconds || 0) / 3600)} 小时` },
  { title: '服务端进度', key: 'progress_percent', width: 140, render: row => row.settlement_pending ? '100% · 等待入账' : `${row.progress_percent ?? 0}%` },
  { title: '状态', key: 'status', width: 100, render: row => h(NTag, { size: 'small', bordered: false, type: tagType[row.status] }, { default: () => row.status === 'AVAILABLE' ? '历史待领取' : statusText[row.status] || row.status }) },
  { title: '领取时间', key: 'claimed_at', width: 170, render: row => h('span', { class: 'muted' }, fmt(row.claimed_at)) },
  { title: '完成 / 截止', key: 'completed_at', width: 170, render: row => h('span', { class: 'muted' }, row.completed_at ? fmt(row.completed_at) : row.due_at ? `截止 ${fmt(row.due_at)}` : '—') },
  {
    title: '',
    key: 'actions',
    width: 80,
    align: 'right',
    render: row => can('task:write') && (row.status === 'AVAILABLE' || row.status === 'CLAIMED')
      ? h(NButton, { size: 'small', quaternary: true, type: 'error', onClick: () => cancel(row) }, { default: () => '取消' })
      : null,
  },
])

function switchTab(name) {
  filters.status = name
  table.search()
}

function cancel(row) {
  dialog.warning({
    title: '取消任务',
    content: `确认取消 ${row.username} 的任务 #${row.id}？取消后不会发放积分。`,
    positiveText: '确认取消',
    negativeText: '再想想',
    async onPositiveClick() {
      try {
        await request(`/admin/tasks/${row.id}/cancel`, { method: 'POST', body: JSON.stringify({ reason: '运营后台取消' }) })
        message.success('任务已取消')
        await table.load()
      } catch (error) {
        message.error(error.message)
      }
    },
  })
}

async function exportCsv() {
  exporting.value = true
  try {
    const rows = await fetchAll('/admin/tasks', { status: filters.status, q: filters.q })
    await downloadCsv(`任务_${new Date().toISOString().slice(0, 10)}`, [
      { title: '任务', value: r => r.id },
      { title: '市场入口', value: r => r.market_slot || '' },
      { title: '账号', value: r => r.username },
      { title: '会员', value: r => r.customer_name },
      { title: 'IP 线路', value: r => r.ip_line || '—' },
      { title: '任务类型', value: r => r.task_type || '—' },
      { title: '积分', value: r => r.issued_points || r.points },
      { title: '状态', value: r => statusText[r.status] },
      { title: '领取时间', value: r => fmt(r.claimed_at) },
      { title: '完成时间', value: r => fmt(r.completed_at) },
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
        <div class="eyebrow">会员运营</div>
        <h1>任务管理</h1>
        <p>统一管理待领取库存、会员领取记录和已下架订单。</p>
      </div>
    </div>

    <n-tabs v-model:value="section" type="line" style="margin-bottom:16px">
      <n-tab name="inventory">待领取库存</n-tab>
      <n-tab name="records">领取记录</n-tab>
      <n-tab name="removed">已下架</n-tab>
    </n-tabs>
    <OrderInventory v-if="section !== 'records'" :key="section" :status="section === 'inventory' ? 'AVAILABLE' : 'REMOVED'" />
    <template v-else>
    <p class="muted">查看会员已领取任务的进度和积分发放状态；尚未分配给会员的订单请查看「待领取库存」。</p>
    <div class="status-tabs">
      <button :class="{ active: !filters.status }" @click="switchTab('')">全部</button>
      <button v-for="tab in tabs" :key="tab.name" :class="{ active: filters.status === tab.name }" @click="switchTab(tab.name)">
        {{ tab.label }}<span>{{ counts[tab.name] || 0 }}</span>
      </button>
    </div>

    <div class="toolbar">
      <n-input v-model:value="filters.q" clearable placeholder="账号或会员姓名" style="width:240px" @keyup.enter="table.search" @clear="table.search">
        <template #prefix><Icon name="search" :size="15" /></template>
      </n-input>
      <n-button @click="table.search">搜索</n-button>
      <div class="spacer" />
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
        :scroll-x="1680"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>
    </template>
  </div>
</template>
