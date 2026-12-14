<script setup>
import { onMounted, onBeforeUnmount, reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { can } from '../auth'
import { request, fmt, number } from '../api'
import EChart from '../components/EChart.vue'
const error = ref('')
const message = useMessage(), data = ref(null), busy = ref(false), filling = ref(false)
const batches = ref([]), batchesLoading = ref(false), batchesError = ref('')
const batchPagination = reactive({ page: 1, pageSize: 20, itemCount: 0, prefix: ({ itemCount }) => `共 ${itemCount} 个批次` })
const batchColumns = [
  { title: '补货批次', key: 'id', width: 120, render: row => `#${row.id}` },
  { title: '补货方式', key: 'replenishment_method', width: 130, render: row => ({ AUTO: '系统自动', MANUAL: '管理员手动' }[row.replenishment_method] || '—') },
  { title: '生成时间', key: 'created_at', width: 180, render: row => fmt(row.created_at) },
  { title: '生成数量', key: 'generated', width: 120, align: 'right', render: row => number(row.generated) },
  { title: '待领取', key: 'available', width: 110, align: 'right', render: row => number(row.counts?.AVAILABLE || 0) },
  { title: '已领取', key: 'claimed', width: 110, align: 'right', render: row => number(row.counts?.CLAIMED || 0) },
  { title: '已下架', key: 'removed', width: 110, align: 'right', render: row => number(row.counts?.REMOVED || 0) },
  { title: '配置版本', key: 'config_revision', width: 110, render: row => `v${row.config_revision}` },
]
let batchRequest = 0
async function loadBatches() {
  const current = ++batchRequest
  batchesLoading.value = true
  batchesError.value = ''
  try {
    const result = await request(`/admin/operations/batches?page_no=${batchPagination.page}`)
    if (current !== batchRequest) return
    batches.value = result.items
    batchPagination.itemCount = result.total
  } catch (error) {
    if (current === batchRequest) batchesError.value = error.message
  } finally {
    if (current === batchRequest) batchesLoading.value = false
  }
}
function changeBatchPage(page) { batchPagination.page = page; loadBatches() }
async function refresh() { await Promise.all([load(), loadBatches()]) }
let timer, pendingFill = null
function chart(items) {return {tooltip:{trigger:'axis'},grid:{left:50,right:20,bottom:45,top:20},xAxis:{type:'category',data:(items||[]).map(x=>x.bucket)},yAxis:{type:'value',minInterval:1},series:[{name:'成功接单',type:'bar',data:(items||[]).map(x=>x.count)}]}}
async function load(){if(busy.value)return;busy.value=true;error.value='';try{const result=await request('/admin/pool');data.value=result}catch(e){error.value=e.message}finally{busy.value=false}}
async function fill(){filling.value=true;pendingFill ||= crypto.randomUUID();try{const result=await request('/admin/pool/replenish',{method:'POST',headers:{'Idempotency-Key':pendingFill}});pendingFill=null;message.success(`本批生成 ${result.generated} 条订单`);batchPagination.page=1;await refresh()}catch(e){if(e.status>=400 && e.status<500 && e.code!=='REQUEST_IN_PROGRESS')pendingFill=null;message.error(e.message)}finally{filling.value=false}}
onMounted(()=>{refresh();timer=setInterval(()=>refresh(),20000)})
onBeforeUnmount(()=>clearInterval(timer))
</script>
<template>
  <div class="page">
    <div class="page-head"><div><h1>任务看板</h1><p>真实共享库存，一单只分配给一个账号。统计按北京时间计算，仅统计共享池订单；网络重试不重复计数。</p></div><n-button :loading="busy || batchesLoading" @click="refresh">刷新</n-button></div>
    <n-alert v-if="error" type="error" style="margin-bottom:16px">加载失败：{{error}}，请点击刷新重试。</n-alert>
    <template v-if="data">
      <n-alert v-if="data.scheduler_state==='NEEDS_CONFIG'" type="warning" style="margin-bottom:16px">尚未保存订单生成规则。请先进入任务配置填写时长和单价范围，再开始补货。<router-link to="/task-config">去配置</router-link></n-alert>
      <n-alert v-else-if="data.scheduler_state==='STALE'" type="error" style="margin-bottom:16px">自动补货已开启，{{data.scheduler_age_seconds == null ? '尚未收到补货检查记录' : `超过 ${data.scheduler_stale_seconds} 秒未更新补货检查记录`}}。{{data.scheduler_mode === 'inline' ? '请检查后端服务是否持续运行及服务日志；服务恢复后会自动继续补货。' : '请检查独立调度服务及消息队列是否正常运行。'}}</n-alert>
      <n-alert v-if="data.pool_last_error" type="error" style="margin-bottom:16px">最近补货失败：{{data.pool_last_error}}</n-alert>
      <n-alert v-if="data.available <= data.pool_low" type="warning" style="margin-bottom:16px">库存已达补货阈值。{{data.pool_auto ? '自动补货已开启，请关注最近检查时间和补货结果。' : '自动补货已关闭，请手动补货或开启自动补货。'}}</n-alert>
      <div class="metrics"><n-card v-for="item in [['可领取库存',data.available],['计时中',data.running],['到期待结算',data.pending_settlement],['已完成',data.completed],['已下架',data.removed],['最近一小时接单',data.last_hour_claims],['今日接单',data.today_claims],['今日生成',data.today_generated]]" :key="item[0]"><small>{{item[0]}}</small><h2>{{number(item[1])}}</h2></n-card></div>
      <p>库存预计可支撑 {{data.estimated_hours_remaining == null ? '—（最近一小时暂无接单）' : `${data.estimated_hours_remaining} 小时`}}，按最近一小时接单速度估算。最近补货检查：{{fmt(data.pool_last_run)}}。</p>
      <div class="charts"><n-card title="近24小时接单量"><EChart :option="chart(data.hourly)" /></n-card><n-card title="近30天接单量"><EChart :option="chart(data.daily)" /></n-card></div>
      <n-space style="margin:16px 0">
        <n-button v-if="can('rule:write')" :loading="filling" :disabled="!data.generation_configured || filling" @click="fill">按已保存策略补一批</n-button>
        <router-link to="/task-config">设置补货策略</router-link>
        <router-link to="/tasks?tab=inventory">管理待领取库存</router-link>
        <router-link to="/tasks">查看领取记录</router-link>
      </n-space>
    </template>
    <n-card title="任务生成记录（补货批次）" style="margin-top:24px">
      <template #header-extra><router-link to="/operations?tab=batches">配置快照与批次追溯</router-link></template>
      <p class="muted">每行代表一次实际生成订单的补货批次，按最新批次排序。自动补货与手动补货均包含在内；未生成订单的检查不产生记录。</p>
      <n-alert v-if="batchesError" type="error" style="margin-bottom:16px">补货记录加载失败：{{ batchesError }}<n-button text type="primary" @click="loadBatches">重试</n-button></n-alert>
      <n-data-table remote :columns="batchColumns" :data="batches" :loading="batchesLoading" :pagination="batchPagination" :row-key="row => row.id" :bordered="false" :scroll-x="990" @update:page="changeBatchPage">
        <template #empty><n-empty :description="batchesError ? '暂时无法加载补货记录，请重试' : '暂无补货批次，首次成功生成订单后会显示在这里'" /></template>
      </n-data-table>
    </n-card>

  </div>
</template>
<style scoped>
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}.metrics h2{margin:12px 0 0}.charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}@media(max-width:900px){.metrics,.charts{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
