<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { NButton, NTag, useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { downloadCsv, fetchAll, fmt, number, request, statusText } from '../api'
import { useTable } from '../composables/useTable'
import Icon from '../components/Icon.vue'

const message = useMessage()
const dialog = useDialog()
const filters = reactive({ status: 'SUBMITTED', q: '' })
const table = useTable('/admin/points/redemptions', filters)
const completing = reactive({ show: false, row: null, reference: '', loading: false })
const exporting = ref(false)

const counts = computed(() => table.extra.value.status_counts || {})
const tabs = [
  { name: 'SUBMITTED', label: '待审核' },
  { name: 'APPROVED', label: '已批准待兑换' },
  { name: 'COMPLETED', label: '已兑换' },
  { name: 'REJECTED', label: '已退回' },
  { name: '', label: '全部' },
]
const tagType = { SUBMITTED: 'warning', APPROVED: 'info', COMPLETED: 'success', REJECTED: 'default' }

const columns = computed(() => [
  { title: '编号', key: 'id', width: 80, render: row => h('span', { class: 'mono muted' }, `#${row.id}`) },
  {
    title: '账号',
    key: 'username',
    minWidth: 160,
    render: row => h('div', [h('span', { class: 'username' }, row.username), h('span', { class: 'cell-sub' }, row.customer_name)]),
  },
  { title: '兑换商品', key: 'product_name', minWidth: 160, render: row => row.product_name || '历史兑换' },
  { title: '兑换积分', key: 'points', width: 130, align: 'right', render: row => h('b', { class: 'num' }, number(row.points)) },
  { title: '状态', key: 'status', width: 110, render: row => h(NTag, { size: 'small', bordered: false, type: tagType[row.status] }, { default: () => statusText[row.status] }) },
  { title: '申请时间', key: 'created_at', width: 170, render: row => h('span', { class: 'muted' }, fmt(row.created_at)) },
  { title: '兑换流水号', key: 'reference_no', minWidth: 140, render: row => h('span', { class: 'mono' }, row.reference_no || '—') },
  {
    title: '',
    key: 'actions',
    width: 220,
    align: 'right',
    render: row => {
      if (!can('redemption:write') && !can('redemption:complete')) return null
      const buttons = []
      if (row.status === 'SUBMITTED' && can('redemption:write')) buttons.push(h(NButton, { size: 'small', type: 'primary', secondary: true, onClick: () => review(row, 'approve') }, { default: () => '批准' }))
      if (row.status === 'APPROVED' && can('redemption:complete')) buttons.push(h(NButton, { size: 'small', type: 'primary', onClick: () => Object.assign(completing, { show: true, row, reference: '' }) }, { default: () => '登记完成' }))
      if (can('redemption:write') && (row.status === 'SUBMITTED' || row.status === 'APPROVED')) buttons.push(h(NButton, { size: 'small', quaternary: true, type: 'error', onClick: () => review(row, 'reject') }, { default: () => row.status === 'APPROVED' ? '撤销并退回' : '退回' }))
      return h('div', { style: 'display:inline-flex; gap:6px' }, buttons)
    },
  },
])

function switchTab(name) {
  filters.status = name
  table.search()
}

function review(row, action) {
  const titles = { approve: '批准兑换', reject: row.status === 'APPROVED' ? '撤销批准并退回积分' : '退回申请' }
  dialog.warning({
    title: titles[action],
    content: `${row.username}（${row.customer_name}）兑换 ${number(row.points)} 积分，确认${titles[action]}？`,
    positiveText: '确认',
    negativeText: '取消',
    onPositiveClick: () => submit(row, action),
  })
}

async function submit(row, action, reference_no) {
  try {
    await request(`/admin/points/redemptions/${row.id}/review`, { method: 'POST', body: JSON.stringify({ action, reference_no }) })
    message.success('处理成功')
    await table.load()
    return true
  } catch (error) {
    message.error(error.message)
    return false
  }
}

async function confirmComplete() {
  completing.loading = true
  const ok = await submit(completing.row, 'complete', completing.reference.trim())
  completing.loading = false
  if (ok) completing.show = false
}

async function exportCsv() {
  exporting.value = true
  try {
    const rows = await fetchAll('/admin/points/redemptions', { status: filters.status, q: filters.q })
    await downloadCsv(`积分兑换_${new Date().toISOString().slice(0, 10)}`, [
      { title: '编号', value: r => r.id },
      { title: '账号', value: r => r.username },
      { title: '会员', value: r => r.customer_name },
      { title: '兑换商品', value: r => r.product_name || '历史兑换' },
      { title: '兑换积分', value: r => r.points },
      { title: '状态', value: r => statusText[r.status] },
      { title: '申请时间', value: r => fmt(r.created_at) },
      { title: '兑换流水号', value: r => r.reference_no },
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
        <div class="eyebrow">积分管理</div>
        <h1>兑换审核</h1>
        <p>会员申请兑换后积分先冻结。批准后线下完成兑换，再登记全局唯一的兑换流水号。</p>
      </div>
    </div>

    <div class="status-tabs">
      <button v-for="tab in tabs" :key="tab.name" :class="{ active: filters.status === tab.name }" @click="switchTab(tab.name)">
        {{ tab.label }}
        <span v-if="tab.name">{{ counts[tab.name] || 0 }}</span>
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
        :scroll-x="980"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>

    <n-modal v-model:show="completing.show" preset="card" title="登记兑换完成" style="width:440px">
      <div v-if="completing.row" class="preview-box" style="margin-bottom:16px">
        <span class="username">{{ completing.row.username }}</span>（{{ completing.row.customer_name }}）兑换 <b>{{ number(completing.row.points) }}</b> 积分
      </div>
      <n-input v-model:value="completing.reference" placeholder="兑换流水号（全局唯一）" @keyup.enter="completing.reference.trim() && confirmComplete()" />
      <p class="field-hint">登记后冻结积分转为已兑换，不能撤销。</p>
      <template #footer>
        <n-space justify="end">
          <n-button @click="completing.show = false">取消</n-button>
          <n-button type="primary" :disabled="!completing.reference.trim()" :loading="completing.loading" @click="confirmComplete">确认登记</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>
