<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { NButton, NTag, useMessage } from 'naive-ui'
import { can } from '../auth'
import { downloadCsv, fetchAll, fmt, number, percent } from '../api'
import { useTable } from '../composables/useTable'
import CredentialsModal from '../components/CredentialsModal.vue'
import CustomerFormModal from '../components/CustomerFormModal.vue'
import Icon from '../components/Icon.vue'
import OpenAccountsModal from '../components/OpenAccountsModal.vue'

const router = useRouter()
const message = useMessage()
const filters = reactive({ q: '' })
const table = useTable('/admin/customers', filters, { sort: '-created_at' })
const form = reactive({ show: false, customer: null })
const opener = reactive({ show: false, customer: null })
const creds = reactive({ show: false, items: [], title: '', filename: '' })
const exporting = ref(false)

const totals = computed(() => table.rows.value.reduce((acc, row) => {
  acc.accounts += row.account_count
  acc.total += row.total_points
  acc.issued += row.issued_points
  return acc
}, { accounts: 0, total: 0, issued: 0 }))

const sortOptions = [
  { label: '最新建档', value: '-created_at' },
  { label: '最早建档', value: 'created_at' },
  { label: '账号最多', value: '-account_count' },
  { label: '按姓名', value: 'name' },
]

const columns = computed(() => [
  {
    title: '会员',
    key: 'name',
    minWidth: 170,
    render: row => h('div', [
      h(RouterLink, { to: `/customers/${row.id}`, class: 'cell-main', style: 'text-decoration:none' }, { default: () => row.name }),
      row.tags?.length
        ? h('div', { style: 'display:flex; gap:4px; margin-top:4px; flex-wrap:wrap' }, row.tags.map(tag => h(NTag, { size: 'tiny', bordered: false, type: 'warning' }, { default: () => tag })))
        : null,
    ]),
  },
  {
    title: '手机号',
    key: 'phone',
    width: 150,
    render: row => h('span', { style: 'white-space:nowrap' }, row.phone || '—'),
  },
  {
    title: '地区', key: 'region', minWidth: 160, render: row => [row.province, row.city].filter(Boolean).join(' / ') || '—',
  },
  {
    title: '账号前缀',
    key: 'account_prefix',
    width: 130,
    render: row => row.account_prefix
      ? h('span', { class: 'prefix-chip' }, `${row.account_prefix}_`)
      : h('span', { class: 'muted' }, '未设置'),
  },
  {
    title: '账号数',
    key: 'account_count',
    width: 90,
    align: 'right',
    render: row => h('span', { class: 'num cell-main' }, row.account_count),
  },
  {
    title: '累计净发放', key: 'points', minWidth: 150,
    render: row => h('span', {class:'num'}, number(row.issued_points)),
  },
  {
    title: '可用积分',
    key: 'available_points',
    width: 110,
    align: 'right',
    render: row => h('span', { class: 'num' }, number(row.available_points)),
  },
  {
    title: '建档时间',
    key: 'created_at',
    width: 200,
    render: row => h('span', { style: 'white-space:nowrap' }, fmt(row.created_at)),
  },
  {
    title: '',
    key: 'actions',
    width: 200,
    align: 'right',
    render: row => h('div', { style: 'display:inline-flex; gap:2px' }, [
      can('account:write') ? h(NButton, { size: 'small', quaternary: true, type: 'primary', disabled: !row.account_prefix, onClick: () => Object.assign(opener, { show: true, customer: row }) }, { default: () => '开户' }) : null,
      can('customer:write') ? h(NButton, { size: 'small', quaternary: true, onClick: () => Object.assign(form, { show: true, customer: row }) }, { default: () => '编辑' }) : null,
      h(NButton, { size: 'small', quaternary: true, onClick: () => router.push(`/customers/${row.id}`) }, { default: () => '详情' }),
    ]),
  },
])

function onCreated(customer) {
  table.search()
  if (can('account:write')) Object.assign(opener, { show: true, customer })
}

function onOpened({ customer, items }) {
  Object.assign(creds, { show: true, items, title: `${customer.name} 的新账号`, filename: `${customer.name}_开户凭据` })
  table.load()
}

async function exportCsv() {
  exporting.value = true
  try {
    const { page, page_size, ...params } = table.params()
    const rows = await fetchAll('/admin/customers', params)
    await downloadCsv(`会员档案_${new Date().toISOString().slice(0, 10)}`, [
      { title: '姓名', value: r => r.name },
      { title: '手机号', value: r => r.phone },
      { title: '省份', value: r => r.province },
      { title: '市区', value: r => r.city },
      { title: '账号前缀', value: r => r.account_prefix },
      { title: '标签', value: r => (r.tags || []).join('/') },
      { title: '账号数', value: r => r.account_count },
      { title: '启用账号', value: r => r.active_account_count },
      { title: '已发放', value: r => r.issued_points },
      { title: '可用', value: r => r.available_points },
      { title: '已兑换', value: r => r.redeemed_points },
      { title: '建档时间', value: r => fmt(r.created_at) },
      { title: '备注', value: r => r.notes },
    ], rows)
    message.success(`已导出 ${rows.length} 条`)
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
        <h1>会员档案</h1>
        <p>每位会员有一个唯一的账号前缀，开户时按 前缀_01、前缀_02 顺序编号。前缀一经保存不能修改。</p>
      </div>
      <n-space>
        <n-button v-if="can('account:write')" @click="Object.assign(opener, { show: true, customer: null })">批量开户</n-button>
        <n-button v-if="can('customer:write')" type="primary" @click="Object.assign(form, { show: true, customer: null })">
          <template #icon><Icon name="plus" :size="16" /></template>
          新增会员
        </n-button>
      </n-space>
    </div>

    <div class="stat-strip">
      <div><small>会员总数</small><b>{{ number(table.pagination.itemCount) }}</b></div>
      <div><small>本页账号</small><b>{{ number(totals.accounts) }}</b></div>
      <div><small>本页已发放</small><b>{{ number(totals.issued) }}</b><em>{{ percent(totals.issued, totals.total) }}%</em></div>
    </div>

    <div class="toolbar">
      <n-input v-model:value="filters.q" clearable placeholder="姓名、前缀或完整手机号" style="width:260px" @keyup.enter="table.search" @clear="table.search">
        <template #prefix><Icon name="search" :size="15" /></template>
      </n-input>
      <n-button @click="table.search">搜索</n-button>
      <div class="spacer" />
      <n-select :value="table.sortKey.value" style="width:150px" :options="sortOptions" @update:value="table.onSort" />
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
        :scroll-x="1200"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>

    <CustomerFormModal v-model:show="form.show" :customer="form.customer" @saved="form.customer ? table.load() : onCreated($event)" />
    <OpenAccountsModal v-model:show="opener.show" :customer="opener.customer" @created="onOpened" />
    <CredentialsModal v-model:show="creds.show" :title="creds.title" :items="creds.items" :filename="creds.filename" />
  </div>
</template>
