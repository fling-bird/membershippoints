<script setup>
import { h, onMounted, reactive, ref } from 'vue'
import { NTag, useMessage } from 'naive-ui'
import { can } from '../auth'
import { request, fmt, number } from '../api'
import { useTable } from '../composables/useTable'
import ActionModal from './ActionModal.vue'
const props = defineProps({ status: { type: String, default: 'AVAILABLE' } })
const message = useMessage()
const table = useTable('/admin/pool/orders', { status: props.status })
const selected = ref([])
const remove = reactive({ show: false, reason: '', busy: false, error: '' })
const columns = [
  {type:'selection', disabled: row => row.status !== 'AVAILABLE' || !can('task:write')},
  {title:'订单编号',key:'id',render:row=>`#${row.id}`},
  {title:'IP 线路',key:'ip_line',width:150,ellipsis:{tooltip:true},render:row=>row.ip_line || '—'},
  {title:'任务类型',key:'task_type',width:150,ellipsis:{tooltip:true},render:row=>row.task_type || '—'},
  {title:'时长',key:'duration_seconds',render:row=>`${row.duration_seconds/3600} 小时`},
  {title:'单价（积分/小时）',key:'unit_points',render:row=>row.unit_points ?? '历史固定积分'},
  {title:'完成积分',key:'points',render:row=>number(row.points)},
  {title:'配置版本',key:'config_revision'},
  {title:'状态',key:'status',render:row=>h(NTag,{type:row.status==='AVAILABLE'?'success':'default'},{default:()=>({AVAILABLE:'可领取',CLAIMED:'已领取',REMOVED:'已下架'}[row.status])})},
  {title:'生成时间',key:'created_at',render:row=>fmt(row.created_at)},
  {title:'领取时间',key:'claimed_at',render:row=>fmt(row.claimed_at)},
]
async function reload() { selected.value = []; await table.load() }
async function removeSelected() {
  if (remove.busy || remove.reason.trim().length < 2 || !selected.value.length || !can('task:write')) return
  remove.busy = true
  remove.error = ''
  try {
    const result = await request('/admin/pool/remove', { method: 'POST', body: JSON.stringify({ ids: selected.value, reason: remove.reason.trim() }) })
    message.success(`已下架 ${result.removed} 条订单`)
    remove.show = false
    await reload()
  } catch (error) { remove.error = error.message }
  finally { remove.busy = false }
}
onMounted(table.load)
</script>
<template>
  <div>
    <p class="muted">{{ status === 'AVAILABLE' ? '这些订单尚未分配给会员，领取后会进入领取记录。数量为全部共享库存，不是客户端展示数量。' : '已下架订单不再供会员领取，保留记录供查询。' }}</p>
    <div class="toolbar">
      <n-button :loading="table.loading.value" @click="reload">刷新库存</n-button>
      <n-button v-if="status === 'AVAILABLE' && can('task:write')" :disabled="!selected.length || table.loading.value" @click="remove.show = true; remove.reason = ''; remove.error = ''">下架所选 {{ selected.length }} 条</n-button>
      <div class="spacer" /><router-link to="/pool">查看任务看板与补货</router-link>
    </div>
    <div class="table-card">
      <n-data-table remote :columns="columns" :data="table.rows.value" :loading="table.loading.value" :pagination="table.pagination" :row-key="row => row.id" :checked-row-keys="selected" :bordered="false" :scroll-x="1400" @update:checked-row-keys="value => selected = value" @update:page="value => { selected = []; table.onPage(value) }" @update:page-size="value => { selected = []; table.onPageSize(value) }" />
    </div>
    <ActionModal :show="remove.show" title="下架待领取订单" confirm-text="确认下架" :busy="remove.busy" :error="remove.error" :disabled="remove.reason.trim().length < 2" @cancel="remove.show = false" @confirm="removeSelected">
      <p>将下架 {{ selected.length }} 条订单。若其中有订单已被领取，本次操作将全部取消。自动补货开启时，库存不足会重新生成订单。</p>
      <n-input v-model:value="remove.reason" :disabled="remove.busy" placeholder="填写下架原因（至少 2 个字）" aria-label="下架原因" />
    </ActionModal>
  </div>
</template>
