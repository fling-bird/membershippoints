<script setup>
import {onMounted,ref,watch} from 'vue'
import {invoke,isTauri} from '@tauri-apps/api/core'
import pkg from '../../package.json'
import AppSelect from './AppSelect.vue'
const categories=[{value:'TASK',label:'任务 / 积分'},{value:'REDEMPTION',label:'兑换'},{value:'PASSWORD',label:'密码与账号'},{value:'DEVICE',label:'设备与换机'},{value:'OTHER',label:'其他'}]
const props=defineProps({api:Function,mode:{type:String,default:'account'},taskId:Number,redemptionId:Number})
const emit=defineEmits(['changed'])
const announcements=ref([]),notice=ref(null),feedback=ref([]),total=ref(0),page=ref(1),policy=ref(null),release=ref(null),error=ref(''),busy=ref(false),saving=ref(false),detail=ref(null),reply=ref(''),showForm=ref(!!props.taskId||!!props.redemptionId)
const draft=ref({category:props.taskId?'TASK':props.redemptionId?'REDEMPTION':'OTHER',subject:'',content:'',task_id:props.taskId||null,redemption_id:props.redemptionId||null})
const submitted=ref('')
const labels={OPEN:'待处理',PROCESSING:'处理中',CLOSED:'已关闭'}
let serial=0
async function load(){if(props.mode==='feedback-form')return;const id=++serial;busy.value=true;error.value='';try{
 if(props.mode==='announcements'){const data=await props.api(`/v1/services/announcements?page_no=${page.value}`);if(id!==serial)return;announcements.value=data.items;total.value=data.total}
 else{const data=await props.api(`/v1/services/feedback?page_no=${page.value}`);if(id!==serial)return;feedback.value=data.items;total.value=data.total
 if(props.mode==='account'){policy.value=await props.api('/v1/services/policy');release.value=await props.api('/v1/services/release')}}
 }catch(e){if(id===serial)error.value=e.message}finally{if(id===serial)busy.value=false}}
async function mutate(path,body){const payload=JSON.stringify(body);const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(path+payload));const storage='member_operation:'+Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('');const key=sessionStorage.getItem(storage)||crypto.randomUUID();sessionStorage.setItem(storage,key);const data=await props.api(path,{method:'POST',headers:{'Idempotency-Key':key},body:payload});sessionStorage.removeItem(storage);return data}
async function read(item){notice.value=item;try{await props.api(`/v1/services/announcements/${item.id}/read`,{method:'POST'});item.read=true;emit('changed')}catch(e){error.value=e.message}}
async function submit(){if(saving.value)return;saving.value=true;error.value='';submitted.value='';try{await mutate('/v1/services/feedback',{...draft.value,task_id:draft.value.task_id||null,redemption_id:draft.value.redemption_id||null});showForm.value=false;draft.value.subject='';draft.value.content='';draft.value.task_id=props.taskId||null;draft.value.redemption_id=props.redemptionId||null;submitted.value='反馈已提交，平台工作人员会在后台查看并处理。';page.value=1;await load()}catch(e){error.value=e.message}finally{saving.value=false}}
async function inspect(id){try{detail.value=await props.api(`/v1/services/feedback/${id}`);reply.value=''}catch(e){error.value=e.message}}
async function sendReply(){if(saving.value)return;saving.value=true;try{await mutate(`/v1/services/feedback/${detail.value.id}/reply`,{content:reply.value});await inspect(detail.value.id);await load()}catch(e){error.value=e.message}finally{saving.value=false}}
const fmt=x=>x?new Date(x+'Z').toLocaleString('zh-CN'):'长期有效'
const newer=v=>v.split('.').reduce((r,n,i)=>r||Math.sign(Number(n)-Number(pkg.version.split('.')[i]||0)),0)>0
async function download(){try{const result=await props.api(release.value.download_endpoint || `/v1/services/releases/${release.value.id}/download`);if(isTauri())await invoke('open_download',{url:result.url});else window.location.assign(result.url)}catch(e){error.value=String(e)}}
watch(()=>props.mode,()=>{page.value=1;load()});onMounted(load)
</script>
<template>
<section class="service-center" :class="{'announcement-center': mode==='announcements'}">
 <div class="panel-head"><h2>{{mode==='announcements'?'平台公告':mode==='feedback-form'?'问题反馈':'问题反馈与服务'}}</h2><button v-if="mode!=='feedback-form'" class="sync" :disabled="busy" @click="load">刷新</button></div>
 <p v-if="submitted" role="status" class="notice">{{submitted}}</p>
 <p v-if="error" role="alert" class="notice">{{error}}</p>
 <template v-if="mode==='announcements'">
  <article v-for="x in announcements" :key="x.id" class="row"><div><button class="text-button" @click="read(x)">{{x.title}}</button><span class="badge" v-if="!x.read">未读</span><span class="badge" v-if="x.pinned">重要</span><small>{{fmt(x.updated_at)}}</small></div></article><p v-if="!announcements.length&&!busy">暂无有效公告</p>
 </template>
 <template v-else>
  <template v-if="mode==='account' && policy"><p class="multiline">{{policy.support_text}}</p>
  <details><summary>客户端版本 {{pkg.version}}</summary><template v-if="release"><p>正式版 {{release.version}} · {{newer(release.version)?'有更新可下载':'当前无需更新'}}</p><p v-if="newer(release.min_supported_version)" class="notice">当前版本低于推荐兼容版本，请尽快更新。更新前仍可查看已有记录。</p><p class="multiline">{{release.notes}}</p><p class="checksum">安装包校验值：{{release.sha256}}</p><button v-if="newer(release.version)" @click="download">下载安装包</button><p>下载失败可稍后重试，当前版本仍可使用。安装前请与发布的校验值核对。</p></template><p v-else>暂无新版本发布</p></details></template>
  <button v-if="mode!=='feedback-form'" class="sync" @click="showForm=!showForm">{{showForm?'收起反馈表单':'提交问题反馈'}}</button>
  <form v-if="mode==='feedback-form' || showForm" class="feedback-form" @submit.prevent="submit"><div class="feedback-category"><span>问题类型</span><AppSelect v-model="draft.category" :options="categories" label="问题类型" /></div><label>问题标题<input v-model="draft.subject" required minlength="2" maxlength="200"></label><div class="feedback-links"><label>关联任务编号（选填）<input v-model.number="draft.task_id" type="number" min="1"></label><label>关联兑换编号（选填）<input v-model.number="draft.redemption_id" type="number" min="1"></label></div><label>问题描述<textarea v-model="draft.content" required minlength="5" maxlength="5000" rows="4" placeholder="请描述遇到的问题，不要填写登录密码。"></textarea></label><button :disabled="saving">{{saving?'提交中…':'提交反馈'}}</button></form>
  <template v-if="mode!=='feedback-form'"><article v-for="x in feedback" :key="x.id" class="row"><div><button class="text-button" @click="inspect(x.id)">#{{x.id}} {{x.subject}}</button><span class="badge">{{labels[x.status]}}</span><small>{{fmt(x.updated_at)}}</small></div></article><p v-if="!feedback.length&&!busy">暂无问题反馈记录</p></template>
 </template>
 <div v-if="mode!=='feedback-form' && total>20" class="service-pagination"><button class="sync" :disabled="page<=1||busy" @click="page--;load()">上一页</button><span>第 {{page}} 页 · 共 {{total}} 条</span><button class="sync" :disabled="page*20>=total||busy" @click="page++;load()">下一页</button></div>
 <div v-if="notice||detail" class="service-overlay" @click.self="notice=null;detail=null"><section role="dialog" aria-modal="true" :aria-label="notice?'公告详情':'问题详情'" class="service-dialog"><button class="sync" @click="notice=null;detail=null">关闭</button><template v-if="notice"><h2>{{notice.title}}</h2><p class="multiline">{{notice.content}}</p><p>有效至：{{fmt(notice.ends_at)}}</p></template><template v-if="detail"><h2>{{detail.subject}}</h2><p class="multiline">{{detail.content}}</p><p>状态：{{labels[detail.status]}} · 负责人：{{detail.assigned_to?'已分配':'等待分配'}}</p><article v-for="x in detail.replies" :key="x.id" class="row"><div><b>{{x.actor_type==='ADMIN'?'客服回复':'我的补充'}} · {{fmt(x.created_at)}}</b><p class="multiline">{{x.content}}</p></div></article><form class="feedback-form" @submit.prevent="sendReply"><label>补充说明<textarea v-model="reply" required minlength="2" maxlength="5000" rows="3"></textarea></label><button :disabled="saving">发送补充{{detail.status==='CLOSED'?'并重新打开问题':''}}</button></form></template></section></div>
</section>
</template>
<style scoped>.service-center.announcement-center{margin-top:0;padding-top:0;border-top:0;margin-bottom:24px}.feedback-category{display:grid;gap:8px;font-size:12px}.service-center{margin-top:22px;padding-top:20px;border-top:1px solid #e5ebe8}.service-center .panel-head{margin-bottom:14px}.multiline{white-space:pre-wrap;overflow-wrap:anywhere}.feedback-form{display:grid;gap:14px;margin:18px 0}.feedback-form label{display:grid;gap:7px;font-size:12px}.feedback-form textarea{font:inherit;resize:vertical;border:1px solid #dce4e0;border-radius:7px;padding:10px;width:100%}.feedback-form button{justify-self:start}.feedback-links{display:grid;grid-template-columns:1fr 1fr;gap:12px}.row small{display:block;margin-top:8px;color:#7b8987}.badge{margin-left:10px}.service-pagination{display:flex;gap:12px;align-items:center;font-size:12px;margin-top:20px}.service-overlay{position:fixed;inset:0;background:#172e2855;display:grid;place-items:center;z-index:50;padding:20px}.service-dialog{background:white;border-radius:12px;padding:25px;width:min(680px,100%);max-height:85vh;overflow:auto}.service-dialog h2{margin-top:20px}.checksum{overflow-wrap:anywhere;font-size:11px}details{margin:15px 0;padding:12px 0;border-bottom:1px solid #e5ebe8}summary{cursor:pointer}</style>
