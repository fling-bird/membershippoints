<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { downloadCsv, fetchAll, fmt, number, qs, request, signed } from '../api'
import { useTable } from '../composables/useTable'
import Icon from '../components/Icon.vue'

const message = useMessage()
const dialog = useDialog()
const table = useTable('/admin/adjustments', {})
const exporting = ref(false)
const create = reactive({ show: false, account_id: null, direction: 'add', points: null, reason: '', loading: false })
const accountOptions = ref([])
const accountLoading = ref(false)

const selectedAccount = computed(() => accountOptions.value.find(item => item.value === create.account_id)?.raw)
const signedDelta = computed(() => Math.round(Number(create.points || 0)) * (create.direction === 'add' ? 1 : -1))

const columns = [
  { title: '编号', key: 'id', width: 70, render: row => h('span', { class: 'mono muted' }, `#${row.id}`) },
  {
    title: '账号',
    key: 'username',
    minWidth: 150,
    render: row => h('div', [h('span', { class: 'username' }, row.username), h('span', { class: 'cell-sub' }, row.customer_name)]),
  },
  {
    title: '调整',
    key: 'delta_points',
    width: 120,
    align: 'right',
    render: row => h('b', { class: ['num', row.delta_points > 0 ? 'pos' : 'neg'] }, signed(row.delta_points)),
  },
  { title: '原因', key: 'reason', minWidth: 220, ellipsis: { tooltip: true } },
  { title: '操作人', key: 'requested_by_name', width: 120, render: row => row.requested_by_name || `#${row.requested_by}` },
  { title: '时间', key: 'created_at', width: 170, render: row => h('span', { class: 'muted' }, fmt(row.created_at)) },
]

async function searchAccounts(q) {
  accountLoading.value = true
  try {
    const data = await request(`/admin/accounts${qs({ q, page_size: 20 })}`)
    accountOptions.value = data.items.map(item => ({ label: `${item.username} · ${item.customer_name}`, value: item.id, raw: item }))
  } catch (error) {
    message.error(error.message)
  } finally {
    accountLoading.value = false
  }
}

function openCreate() {
  Object.assign(create, { show: true, account_id: null, direction: 'add', points: null, reason: '' })
  searchAccounts('')
}

function submitCreate() {
  if(create.loading)return
  const payload={ account_id: create.account_id, delta_points: signedDelta.value, reason: create.reason.trim() }
  const storageKey="pending_adjustment:"+JSON.stringify(payload)
  const key=localStorage.getItem(storageKey)||crypto.randomUUID()
  localStorage.setItem(storageKey,key)
  dialog.warning({
    title: signedDelta.value > 0 ? '确认补发积分' : '确认扣减积分',
    content: `${selectedAccount.value?.username} ${signed(signedDelta.value)} 积分，立即生效并记录到流水和审计日志。`,
    positiveText: '确认调整',
    negativeText: '取消',
    async onPositiveClick() {
      create.loading = true
      try {
        await request('/admin/adjustments', { method: 'POST', headers:{'Idempotency-Key':key}, body: JSON.stringify(payload) })
        localStorage.removeItem(storageKey)
        message.success('积分已调整')
        create.show = false
        table.search()
      } catch (error) {
        message.error(error.message)
      } finally {
        create.loading = false
      }
    },
  })
}

async function exportCsv() {
  exporting.value = true
  try {
    const rows = await fetchAll('/admin/adjustments')
    await downloadCsv(`积分调整_${new Date().toISOString().slice(0, 10)}`, [
      { title: '编号', value: r => r.id },
      { title: '账号', value: r => r.username },
      { title: '会员', value: r => r.customer_name },
      { title: '调整积分', value: r => r.delta_points },
      { title: '原因', value: r => r.reason },
      { title: '操作人', value: r => r.requested_by_name },
      { title: '时间', value: r => fmt(r.created_at) },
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
        <h1>积分调整</h1>
        <p>人工补发或扣减积分，提交即生效。每次调整都会记录操作人、原因和调整前后余额，写入积分流水与审计日志。</p>
      </div>
      <n-button v-if="can('adjustment:write')" type="primary" @click="openCreate">
        <template #icon><Icon name="plus" :size="16" /></template>
        调整积分
      </n-button>
    </div>

    <div class="toolbar">
      <span class="muted" style="font-size:13px">补发会同时增加该账号的已发放和可用积分；扣减不能超过当前可用积分。</span>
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
        :scroll-x="900"
        @update:page="table.onPage"
        @update:page-size="table.onPageSize"
      />
    </div>

    <n-modal v-model:show="create.show" preset="card" title="调整积分" style="width:480px">
      <n-form label-placement="top">
        <n-form-item label="账号">
          <n-select
            v-model:value="create.account_id"
            filterable
            remote
            clearable
            placeholder="输入账号或会员姓名搜索"
            :options="accountOptions"
            :loading="accountLoading"
            @search="searchAccounts"
          />
        </n-form-item>
        <div v-if="selectedAccount" class="preview-box" style="margin:-8px 0 16px">
          当前可用 <b>{{ number(selectedAccount.available_points) }}</b>，净发放 {{ number(selectedAccount.issued_points) }}
        </div>
        <n-form-item label="调整积分">
          <n-input-group>
            <n-select v-model:value="create.direction" style="width:110px" :options="[{ label: '补发 +', value: 'add' }, { label: '扣减 −', value: 'sub' }]" />
            <n-input-number v-model:value="create.points" :min="1" :max="10000000" placeholder="积分数" style="flex:1" />
          </n-input-group>
        </n-form-item>
        <n-form-item label="原因">
          <n-input v-model:value="create.reason" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" placeholder="例如：任务异常漏发积分，关联任务 #123" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="create.show = false">取消</n-button>
          <n-button type="primary" :disabled="!create.account_id || !create.points || create.reason.trim().length < 2" :loading="create.loading" @click="submitCreate">
            确认调整 {{ create.points ? signed(signedDelta) : '' }}
          </n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>
