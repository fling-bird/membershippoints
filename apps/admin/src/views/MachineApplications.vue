<script setup>
import {ref,onMounted} from 'vue'
import {useMessage} from 'naive-ui'
import {request,mutate,fmt} from '../api'
import {can} from '../auth'
import OpenAccountsModal from '../components/OpenAccountsModal.vue'
import CredentialsModal from '../components/CredentialsModal.vue'
const opening=ref(false),openingCustomer=ref(null),openingCount=ref(1),credentials=ref([]),showCredentials=ref(false)
function openAccounts(row){openingCustomer.value={...row.customer};openingCount.value=row.quantity;opening.value=true}
async function onCreated({items}){credentials.value=items;showCredentials.value=true;await load()}
const message=useMessage(),rows=ref([]),total=ref(0),page=ref(1),state=ref('ALL'),busy=ref(false),saving=ref(false),error=ref(''),form=ref(null)
const states={SUBMITTED:'待处理',PROCESSING:'处理中',COMPLETED:'已完成',REJECTED:'未通过'}
let serial=0
async function load(){const id=++serial;busy.value=true;error.value='';try{const data=await request(`/admin/services/machine-applications?page_no=${page.value}&state=${state.value}`);if(id===serial){rows.value=data.items;total.value=data.total}}catch(e){if(id===serial)error.value=e.message}finally{if(id===serial)busy.value=false}}
function edit(row){form.value={...row,status:row.status==='SUBMITTED'?'PROCESSING':row.status}}
async function save(){if(saving.value)return;saving.value=true;try{await mutate(`/admin/services/machine-applications/${form.value.id}`,{status:form.value.status,note:form.value.note,revision:form.value.revision},'PUT');form.value=null;message.success('处理结果已保存并通知会员');await load()}catch(e){message.error(e.message)}finally{saving.value=false}}
onMounted(load)
</script>
<template>
<div class="page"><div class="page-head"><div><h1>开通申请</h1><p>查看会员提交的联系方式和机器需求，记录处理进度。</p></div><n-button :loading="busy" @click="load">刷新</n-button></div><n-alert v-if="error" type="error">{{error}}</n-alert>
<n-space><n-select v-model:value="state" style="width:180px" :options="[{value:'ALL',label:'全部状态'},...Object.entries(states).map(([value,label])=>({value,label}))]" @update:value="page=1;load()"/></n-space>
<n-card><n-table><thead><tr><th>编号 / 申请账号</th><th>会员</th><th>已有账号数</th><th>手机号</th><th>收货地址</th><th>申请数量</th><th>提交时间</th><th>状态</th><th>完成时间</th><th>说明</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>#{{row.id}} / {{row.username}}</td><td>{{row.customer?.name || '—'}}</td><td>{{row.customer?.account_count ?? '—'}}</td><td>{{row.phone}}</td><td class="long-text">{{row.address}}</td><td>{{row.quantity}} 台</td><td>{{fmt(row.created_at)}}</td><td>{{states[row.status]}}</td><td>{{fmt(row.completed_at)}}</td><td class="long-text">{{row.note||'—'}}</td><td><n-button v-if="['SUBMITTED','PROCESSING'].includes(row.status) && row.customer && can('account:write')" @click="openAccounts(row)">开户</n-button> <n-button v-if="['SUBMITTED','PROCESSING'].includes(row.status)" @click="edit(row)">处理申请</n-button><span v-else>已结束</span></td></tr></tbody></n-table><n-empty v-if="!rows.length&&!busy" description="暂无对应状态的申请"/><n-pagination v-if="total>20" v-model:page="page" :item-count="total" :page-size="20" @update:page="load"/></n-card>
<OpenAccountsModal v-model:show="opening" :customer="openingCustomer" :initial-count="openingCount" @created="onCreated"/><CredentialsModal v-model:show="showCredentials" :items="credentials" :title="`${openingCustomer?.name || '会员'} 的新账号`" filename="开通申请_开户凭据"/>
<n-modal :show="!!form" @update:show="value=>{if(!value&&!saving)form=null}" preset="card" title="处理开通申请" :closable="!saving" :mask-closable="!saving" :close-on-esc="!saving" style="width:min(640px,94vw)"><template v-if="form"><p>申请 #{{form.id}} · {{form.username}} · {{form.quantity}} 台</p><p>{{form.phone}}</p><p class="long-text">{{form.address}}</p><n-form label-placement="top"><n-form-item label="处理状态"><n-select v-model:value="form.status" :options="['PROCESSING','COMPLETED','REJECTED'].map(value=>({value,label:states[value]}))"/></n-form-item><n-form-item label="处理说明（会员可见，未通过时必填）"><n-input v-model:value="form.note" type="textarea" :maxlength="2000"/></n-form-item><n-button type="primary" :loading="saving" :disabled="form.status==='REJECTED'&&!form.note.trim()" @click="save">保存处理结果</n-button></n-form></template></n-modal></div>
</template>
<style scoped>.long-text{max-width:280px;white-space:pre-wrap;overflow-wrap:anywhere}.n-card{margin-top:16px;overflow-x:auto}</style>
