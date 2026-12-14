<script setup>
import { h, onMounted, reactive, ref } from 'vue'
import { NTag, useMessage } from 'naive-ui'
import { downloadCsv, fetchAll, fmt, ledgerText, signed } from '../api'
import { useTable } from '../composables/useTable'
import Icon from '../components/Icon.vue'

const message = useMessage()
const filters = reactive({ entry_type: null, q: '' })
const table = useTable('/admin/ledger', filters)
const exporting = ref(false)

const typeOptions = Object.entries(ledgerText).map(([value, label]) => ({ label, value }))
const tagType = { CHECKIN_ISSUE: 'success', REDEEM_FREEZE: 'warning', REDEEM_RETURN: 'info', REDEEM_COMPLETE: 'default', ADJUSTMENT: 'error' }
const delta = value => h('span', { class: ['num', value > 0 ? 'pos' : value < 0 ? 'neg' : 'muted'] }, value ? signed(value) : '0')

const columns = [
  { title: '时间', key: 'created_at', width: 170, render: row => h('span', { class: 'muted' }, fmt(row.created_at)) },
  {
    title: '账号',
    key: 'username',
    minWidth: 160,
    render: row => h('div', [h('span', { class: 'username' }, row.username), h('span', { class: 'cell-sub' }, row.customer_name)]),
  },
  { title: '类型', key: 'type', width: 110, render: row => h(NTag, { size: 'small', bordered: false, type: tagType[row.type] }, { default: () => ledgerText[row.type] || row.type }) },
  { title: '可用变动', key: 'available_delta', width: 120, align: 'right', render: row => delta(row.available_delta) },
  { title: '冻结变动', key: 'frozen_delta', width: 120, align: 'right', render: row => delta(row.frozen_delta) },
  { title: '备注', key: 'note', minWidth: 180, ellipsis: { tooltip: true }, render: row => row.note || h('span', { class: 'muted' }, '—') },
  { title: '业务键', key: 'business_key', minWidth: 160, ellipsis: { tooltip: true }, render: row => h('span', { class: 'mono muted', style: 'font-size:12px' }, row.business_key) },
]

async function exportCsv() {
  exporting.value = true
  try {
    const rows = await fetchAll('/admin/ledger', { entry_type: filters.entry_type, q: filters.q })
    await downloadCsv(`积分流水_${new Date().toISOString().slice(0, 10)}`, [
      { title: '时间', value: r => fmt(r.created_at) },
      { title: '账号', value: r => r.username },
      { title: '会员', value: r => r.customer_name },
      { title: '类型', value: r => ledgerText[r.type] || r.type },
      { title: '可用变动', value: r => r.available_delta },
      { title: '冻结变动', value: r => r.frozen_delta },
      { title: '备注', value: r => r.note },
      { title: '业务键', value: r => r.business_key },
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
        <h1>积分流水</h1>
        <p>每一次积分变动都有一条只增不改的流水，用业务键保证不重复记账。</p>
      </div>
    </div>
    <div class="toolbar">
      <n-input v-model:value="filters.q" clearable placeholder="账号或会员姓名" style="width:240px" @keyup.enter="table.search" @clear="table.search">
        <template #prefix><Icon name="search" :size="15" /></template>
      </n-input>
      <n-select v-model:value="filters.entry_type" clearable placeholder="全部类型" style="width:150px" :options="typeOptions" @update:value="table.search" />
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
        :scroll-x="1040"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>
  </div>
</template>
