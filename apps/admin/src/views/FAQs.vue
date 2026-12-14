<script setup>
import {ref,onMounted} from 'vue'
import {useMessage} from 'naive-ui'
import {request,mutate,fmt} from '../api'
const message=useMessage(),rows=ref([]),total=ref(0),page=ref(1),busy=ref(false),saving=ref(false),error=ref(''),open=ref(false),form=ref({})
const states={DRAFT:'草稿',PUBLISHED:'已发布',OFFLINE:'已下架'}
let serial=0
async function load(){const id=++serial;busy.value=true;error.value='';try{const data=await request(`/admin/services/faqs?page_no=${page.value}`);if(id===serial){rows.value=data.items;total.value=data.total}}catch(e){if(id===serial)error.value=e.message}finally{if(id===serial)busy.value=false}}
function edit(row){form.value=row?{...row}:{question:'',answer:'',status:'DRAFT',sort_order:0,revision:0};open.value=true}
async function save(){if(saving.value)return;saving.value=true;try{await mutate(`/admin/services/faqs${form.value.id?'/'+form.value.id:''}`,form.value,form.value.id?'PUT':'POST');open.value=false;message.success('已保存');await load()}catch(e){message.error(e.message)}finally{saving.value=false}}
onMounted(load)
</script>
<template>
<div class="page">
 <div class="page-head"><div><h1>常见问题</h1><p>发布后显示在客户端平台帮助中；草稿和已下架内容不展示。</p></div><n-space><n-button :loading="busy" @click="load">刷新</n-button><n-button type="primary" @click="edit()">新增问题</n-button></n-space></div>
 <n-alert v-if="error" type="error">{{error}}</n-alert>
 <n-card><n-table><thead><tr><th>排序</th><th>问题</th><th>状态</th><th>更新时间</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.sort_order}}</td><td>{{row.question}}</td><td>{{states[row.status]}}</td><td>{{fmt(row.updated_at)}}</td><td><n-button @click="edit(row)">编辑 / 发布</n-button></td></tr></tbody></n-table><n-empty v-if="!busy && !rows.length" description="暂无常见问题，请新增问题并发布"/><n-pagination v-model:page="page" :page-size="20" :item-count="total" @update:page="load"/></n-card>
 <n-modal v-model:show="open" preset="card" title="编辑常见问题" :mask-closable="!saving" :closable="!saving" :close-on-esc="!saving" style="width:min(720px,94vw)"><n-form label-placement="top"><n-form-item label="问题"><n-input v-model:value="form.question" :maxlength="200"/></n-form-item><n-form-item label="解答"><n-input v-model:value="form.answer" type="textarea" :autosize="{minRows:6,maxRows:16}" :maxlength="20000"/></n-form-item><n-form-item label="排序（数字越小越靠前）"><n-input-number v-model:value="form.sort_order" :min="0" :max="100000"/></n-form-item><n-form-item label="状态"><n-select v-model:value="form.status" :options="Object.entries(states).map(([value,label])=>({value,label}))"/></n-form-item><n-button type="primary" :loading="saving" :disabled="!form.question?.trim() || !form.answer?.trim()" @click="save">保存</n-button></n-form></n-modal>
</div>
</template>
