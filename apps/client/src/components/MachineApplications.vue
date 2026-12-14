<script setup>
import {onMounted,onBeforeUnmount,ref,reactive,useId} from 'vue'
const props=defineProps({api:Function})
const draft=reactive({phone:'',address:'',quantity:1}),rows=ref([]),page=ref(1),total=ref(0),busy=ref(false),saving=ref(false),error=ref(''),success=ref('')
const dialog=ref(null),formError=ref(''),dialogTitle=useId()
let previousFocus
function openApplication(){formError.value='';previousFocus=document.activeElement;dialog.value.showModal()}
function closeApplication(){if(saving.value)return;dialog.value.close();previousFocus?.focus?.()}
onBeforeUnmount(()=>{serial++;dialog.value?.close();previousFocus?.focus?.()})
const states={SUBMITTED:'待处理',PROCESSING:'处理中',COMPLETED:'已完成',REJECTED:'未通过'}
const fmt=x=>x?new Date(x+'Z').toLocaleString('zh-CN'):'—'
let serial=0
async function load(){const id=++serial;busy.value=true;try{const data=await props.api(`/v1/services/machine-applications?page_no=${page.value}`);if(id===serial){rows.value=data.items;total.value=data.total}}catch(e){if(id===serial)error.value=e.message}finally{if(id===serial)busy.value=false}}
async function submit(){
 if(saving.value)return
 formError.value='';success.value=''
 const body={phone:draft.phone.trim(),address:draft.address.trim(),quantity:Number(draft.quantity)}
 if(!/^1[3-9][0-9]{9}$/.test(body.phone)){formError.value='请填写有效的 11 位手机号码';return}
 if(body.address.length<5||!Number.isInteger(body.quantity)||body.quantity<1||body.quantity>10000){formError.value='请填写完整收货地址和有效机器数量（1–10000 台）';return}
 saving.value=true
 try{
  const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(body)))
  const name='machine-application:'+Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('')
  const key=sessionStorage.getItem(name)||crypto.randomUUID();sessionStorage.setItem(name,key)
  const result=await props.api('/v1/services/machine-applications',{method:'POST',headers:{'Idempotency-Key':key},body:JSON.stringify(body)})
  sessionStorage.removeItem(name);success.value=`申请 #${result.id} 已提交，等待平台处理。`;Object.assign(draft,{phone:'',address:'',quantity:1});page.value=1;dialog.value.close();previousFocus?.focus?.();await load()
 }catch(e){formError.value=e.message}finally{saving.value=false}
}
onMounted(load)
</script>
<template>
<section class="machine-applications">
 <div class="panel-head"><h2>开通记录</h2><div class="record-actions"><button class="sync" :disabled="busy" @click="error='';load()">刷新</button><button @click="openApplication">提交开通申请</button></div></div>
 <p v-if="error" class="notice" role="alert">{{error}}</p><p v-if="success" class="notice" role="status">{{success}}</p>
 <dialog ref="dialog" class="application-dialog" :aria-labelledby="dialogTitle" @cancel.prevent="closeApplication">
 <h2 :id="dialogTitle">提交开通申请</h2><p>填写联系方式、收货地址和所需机器数量，提交后由平台工作人员处理。</p>
 <p v-if="formError" class="notice" role="alert">{{formError}}</p>
 <form class="machine-form" @submit.prevent="submit"><label>手机号码<input v-model="draft.phone" type="tel" inputmode="tel" autocomplete="tel" required maxlength="11" pattern="1[3-9][0-9]{9}" placeholder="请输入手机号码" autofocus :disabled="saving"></label><label>机器数量<input v-model.number="draft.quantity" type="number" min="1" max="10000" step="1" required :disabled="saving"></label><label class="address">收货地址<textarea v-model="draft.address" autocomplete="street-address" required minlength="5" maxlength="500" rows="3" placeholder="请填写省、市、区及详细地址" :disabled="saving"></textarea></label><div class="dialog-actions"><button type="button" class="sync" :disabled="saving" @click="closeApplication">取消</button><button :disabled="saving">{{saving?'提交中…':'提交开通申请'}}</button></div></form>
 </dialog>
 <div class="table-wrap"><table><thead><tr><th>申请编号</th><th>机器数量</th><th>手机号 / 收货地址</th><th>提交时间</th><th>状态</th><th>完成时间</th><th>处理说明</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>#{{row.id}}</td><td>{{row.quantity}} 台</td><td class="contact">{{row.phone}}<br>{{row.address}}</td><td>{{fmt(row.created_at)}}</td><td>{{states[row.status]}}</td><td>{{fmt(row.completed_at)}}</td><td class="contact">{{row.note||'—'}}</td></tr></tbody></table></div>
 <p v-if="!rows.length&&!busy">暂无开通申请，提交后可在这里查看处理进度。</p>
 <div v-if="total>20" class="pagination"><button :disabled="busy||page<=1" @click="page--;load()">上一页</button><span>第 {{page}} 页 · 共 {{total}} 条</span><button :disabled="busy||page*20>=total" @click="page++;load()">下一页</button></div>
</section>
</template>
<style scoped>
.record-actions{display:flex;gap:12px;flex-wrap:wrap}.application-dialog{width:640px;max-width:calc(100vw - 32px);max-height:calc(100vh - 48px);overflow:auto;padding:24px;border:1px solid var(--border);border-radius:16px;background:white;color:#263735}.application-dialog::backdrop{background:#173e3366}.application-dialog h2{margin:0 0 16px}.machine-form .dialog-actions{grid-column:1/-1;display:flex;justify-content:flex-end;gap:12px}.application-dialog .machine-form{margin-bottom:0}.panel-head{margin-bottom:16px}

.machine-applications{margin-top:0}.machine-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;max-width:800px;margin:16px 0 24px}.machine-form label{display:grid;gap:8px;font-size:14px}.machine-form .address{grid-column:1/-1}.machine-form textarea{width:100%;font:inherit;padding:12px;border:1px solid var(--border);border-radius:8px;resize:vertical}.machine-form button{justify-self:start}.contact{max-width:280px;overflow-wrap:anywhere;white-space:pre-wrap}.table-wrap{overflow-x:auto}table{min-width:850px}.pagination{display:flex;align-items:center;gap:12px;margin-top:16px}@media(max-width:700px){.machine-form{grid-template-columns:1fr}}
</style>
