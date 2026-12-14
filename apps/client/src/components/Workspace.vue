<script setup>
import { ref, reactive, watch, onMounted, onBeforeUnmount } from 'vue'
import ServiceCenter from './ServiceCenter.vue'
import MachineApplications from './MachineApplications.vue'
const props=defineProps({api:Function,section:String,remindersEnabled:Boolean})
const emit=defineEmits(['session','changed','update:remindersEnabled'])
const items=ref([]), total=ref(0), page=ref(1), busy=ref(false), error=ref(''), detail=ref(null), info=ref(null)
const state=ref('RUNNING'), sort=ref('due'), direction=ref('ALL'), ledgerType=ref('ALL'), start=ref(''), end=ref(''), walletTab=ref('ledger')
const report=ref(null),timeline=ref(null),helpTab=ref('faq'),messageTab=ref('messages')
async function showTimeline(id){try{timeline.value=await props.api(`/v1/services/redemptions/${id}/timeline`)}catch(e){error.value=e.message}}
const password=reactive({current_password:'',new_password:'',confirm:''}), changing=ref(false), unread=ref(0), through=ref(null)
let serial=0,timer,refreshing=false
const statuses={RUNNING:'计时中',PENDING:'待入账',COMPLETED:'已完成',CANCELLED:'已取消',ALL:'全部',CLAIMED:'计时中',SUBMITTED:'待审核',APPROVED:'已批准',REJECTED:'已退回'}
const labels={CHECKIN_ISSUE:'任务积分',REDEEM_FREEZE:'兑换冻结',REDEEM_RETURN:'兑换退回',REDEEM_COMPLETE:'兑换完成',ADJUSTMENT:'人工调整',DAILY_SIGNIN:'每日签到',RENEWAL_FEE:'账号续费'}
const fmt=x=>x?new Date(x+'Z').toLocaleString('zh-CN'):'—'
const signed=x=>`${x>0?'+':''}${x}`

async function load(silent=false){
 const quiet=silent===true
 if(quiet && refreshing)return
 const id=++serial;refreshing=true;if(!quiet){busy.value=true;error.value=''}
 try{
  if(['account','help'].includes(props.section)) {const data=await props.api('/v1/workspace/help');if(id===serial)info.value=data;return}
  const query=new URLSearchParams({page_no:page.value,size:20})
  if(start.value)query.set('start',start.value);if(end.value)query.set('end',end.value)
  let route=props.section==='tasks'?'tasks':props.section==='notifications'?'notifications':walletTab.value
  if(route==='tasks'){query.set('state',state.value);query.set('sort',sort.value)}
  if(route==='ledger'){query.set('direction',direction.value);query.set('category',ledgerType.value)}
  const result=await props.api(`/v1/workspace/${route}?${query}`)
  if(id!==serial)return
  items.value=result.items;total.value=result.total;unread.value=result.unread||0;through.value=result.server_time
 }catch(e){if(id===serial && !quiet)error.value=e.message}finally{if(id===serial){busy.value=false;refreshing=false}}
}
async function showTask(id){try{detail.value=await props.api(`/v1/workspace/tasks/${id}`)}catch(e){error.value=e.message}}
async function markRead(){try{await props.api('/v1/workspace/notifications/read',{method:'POST',body:JSON.stringify({through:through.value})});await load();emit('changed')}catch(e){error.value=e.message}}

async function changePassword(){
 if(password.new_password!==password.confirm){error.value='两次输入的新密码不一致';return}
 changing.value=true
 try{const session=await props.api('/v1/workspace/password',{method:'POST',body:JSON.stringify(password)});emit('session',session);Object.assign(password,{current_password:'',new_password:'',confirm:''});error.value='密码已修改，其他会话已失效'}catch(e){error.value=e.message}finally{changing.value=false}
}
function search(){page.value=1;load()}
watch(()=>props.section,()=>{page.value=1;detail.value=null;helpTab.value='faq';messageTab.value='messages';items.value=[];total.value=0;load()})
watch([state,sort,direction,ledgerType,walletTab],search)
watch(messageTab,value=>{if(value==='messages')load()})
onMounted(()=>{load();timer=setInterval(()=>{if(document.hidden || page.value!==1)return;if(props.section==='tasks'||(props.section==='notifications' && messageTab.value==='messages'))load(true)},15000)})
onBeforeUnmount(()=>{serial++;clearInterval(timer)})
</script>
<template>
<section class="workspace" :class="section==='account'?'account-sections':'panel'">
 <div v-if="section==='notifications'" class="help-tabs" role="tablist" aria-label="消息中心"><button id="message-tab" role="tab" :aria-selected="messageTab==='messages'" aria-controls="message-panel" :class="{active:messageTab==='messages'}" @click="messageTab='messages'">我的消息<span v-if="unread">（{{unread}}）</span></button><button id="announcement-tab" role="tab" :aria-selected="messageTab==='announcements'" aria-controls="announcement-panel" :class="{active:messageTab==='announcements'}" @click="messageTab='announcements'">平台公告</button></div>
 <section v-if="section==='notifications'" v-show="messageTab==='announcements'" id="announcement-panel" role="tabpanel" aria-labelledby="announcement-tab"><ServiceCenter :api="api" mode="announcements" @changed="emit('changed')"/></section>
 <div v-if="!['tasks','help','notifications','account'].includes(section)" class="panel-head"><h2>{{section==='wallet'?'积分流水':section==='notifications'?'我的消息':section==='account'?'账号信息':'帮助与支持'}}</h2><button :disabled="busy" @click="load">{{busy?'同步中…':'刷新'}}</button></div>
 <p v-if="error && section!=='account' && (section!=='notifications' || messageTab==='messages')" role="alert" class="notice">{{error}}</p>
 <template v-if="section==='account'">
  <section class="panel current-account" aria-labelledby="current-account-title">
   <div class="panel-head"><h2 id="current-account-title">当前账号</h2><button class="sync" :disabled="busy" @click="load">{{busy?'刷新中…':'刷新'}}</button></div>
   <p v-if="error" role="alert" class="notice">{{error}}</p>
   <template v-if="info"><p>账号：{{info.username}} · 同时接单上限：{{info.max_active_tasks}}</p><p class="device-id">当前绑定设备：{{info.device_id}}</p>
  <h3>修改密码</h3><form @submit.prevent="changePassword" class="filters"><input v-model="password.current_password" type="password" autocomplete="current-password" required placeholder="当前密码"><input v-model="password.new_password" type="password" autocomplete="new-password" minlength="10" maxlength="128" required placeholder="新密码（至少10位）"><input v-model="password.confirm" type="password" autocomplete="new-password" required placeholder="确认新密码"><button :disabled="changing">保存密码</button></form>
   </template>
  </section>
  <MachineApplications class="panel" :api="api"/>
 </template>
 <template v-else-if="section==='help'">
  <div class="help-tabs" role="tablist" aria-label="平台帮助"><button id="faq-tab" role="tab" :aria-selected="helpTab==='faq'" aria-controls="faq-panel" :class="{active:helpTab==='faq'}" @click="helpTab='faq'">常见问题</button><button id="feedback-tab" role="tab" :aria-selected="helpTab==='feedback'" aria-controls="feedback-panel" :class="{active:helpTab==='feedback'}" @click="helpTab='feedback'">问题反馈</button></div>
  <section v-show="helpTab==='faq'" id="faq-panel" role="tabpanel" aria-labelledby="faq-tab"><h2 id="faq-title">常见问题</h2><details v-for="faq in (info?.faq || [])" :key="faq.question"><summary>{{faq.question}}</summary><p>{{faq.answer}}</p></details><p v-if="!busy && !error && !info?.faq?.length">暂无常见问题，可切换到问题反馈提交。</p><button v-if="error" class="sync" :disabled="busy" @click="load">重新加载常见问题</button></section>
  <section v-show="helpTab==='feedback'" id="feedback-panel" role="tabpanel" aria-labelledby="feedback-tab"><ServiceCenter :api="api" mode="feedback-form"/></section>
 </template>
 <template v-else-if="!['account','help'].includes(section)">
 <section v-show="section!=='notifications' || messageTab==='messages'" :id="section==='notifications'?'message-panel':undefined" :role="section==='notifications'?'tabpanel':undefined" :aria-labelledby="section==='notifications'?'message-tab':undefined">
  <div class="filters" :class="{'task-filters': section==='tasks','message-toolbar':section==='notifications'}">
   <template v-if="section==='tasks'"><select v-model="state"><option v-for="s in ['RUNNING','PENDING','COMPLETED','CANCELLED','ALL']" :value="s">{{statuses[s]}}</option></select><select v-model="sort"><option value="due">按到期时间</option><option value="newest">最近领取</option></select></template>
   <template v-if="section==='wallet'"><div class="wallet-tabs" role="tablist" aria-label="积分记录类型"><button role="tab" :aria-selected="walletTab==='ledger'" :class="{active:walletTab==='ledger'}" @click="walletTab='ledger'">积分记录</button><button role="tab" :aria-selected="walletTab==='redemptions'" :class="{active:walletTab==='redemptions'}" @click="walletTab='redemptions'">兑现记录</button></div><select v-if="walletTab==='ledger'" v-model="ledgerType" aria-label="积分记录筛选"><option value="ALL">全部积分</option><option value="TASK">任务积分</option><option value="SIGNIN">签到积分</option></select></template>
   <template v-if="section!=='notifications'"><label>开始日期<input type="date" v-model="start"></label><label>结束日期<input type="date" v-model="end"></label><button @click="search">查询</button></template>
   <template v-else><span class="message-count">{{unread ? `未读 ${unread} 条` : '全部已读'}}</span><button class="sync" :disabled="!through || !unread" @click="markRead">全部标为已读</button><button class="sync" :disabled="busy" @click="load">{{busy?'刷新中…':'刷新'}}</button><label class="message-reminder" title="关闭后仍可在消息中心查看消息"><input type="checkbox" :checked="remindersEnabled" @change="emit('update:remindersEnabled',$event.target.checked)">新消息提醒</label></template>
   <button v-if="section==='tasks'" class="task-refresh" :disabled="busy" @click="load">{{busy?'同步中…':'刷新'}}</button>
  </div>
  <p v-if="section==='tasks' && state==='PENDING'">以下任务已释放接单名额，积分等待服务端结算。长时间未入账请携带任务编号联系客服。</p>
  <div :class="section==='notifications'?'message-list-wrap':'table-wrap'"><table v-if="section==='tasks'"><thead><tr><th>订单</th><th>IP 线路</th><th>任务类型</th><th>状态</th><th>进度</th><th>预计积分</th><th>领取时间</th><th>到期时间</th><th>操作</th></tr></thead><tbody><tr v-for="x in items" :key="x.id"><td>#{{x.pool_order_id || '历史订单'}}</td><td>{{x.ip_line || '—'}}</td><td>{{x.task_type || '—'}}</td><td>{{x.settlement_pending?'待入账':statuses[x.status] || x.status}}</td><td>{{x.progress_percent}}%</td><td>{{x.points}}</td><td>{{fmt(x.claimed_at)}}</td><td>{{fmt(x.due_at)}}</td><td><button @click="showTask(x.id)">详情</button></td></tr></tbody></table>
  <table v-else-if="section==='wallet' && walletTab==='ledger'"><thead><tr><th>流水</th><th>类型</th><th>时间</th><th>可用变动</th><th>冻结变动</th><th>变动后可用 / 冻结</th><th>关联与备注</th></tr></thead><tbody><tr v-for="x in items" :key="x.id"><td>#{{x.id}}</td><td>{{labels[x.type] || x.type}}</td><td>{{fmt(x.created_at)}}</td><td>{{signed(x.available_delta)}}</td><td>{{signed(x.frozen_delta)}}</td><td>{{x.available_after}} / {{x.frozen_after}}</td><td><button v-if="x.task_id" @click="showTask(x.task_id)">任务 #{{x.task_id}}</button><span v-if="x.redemption_id">兑换 #{{x.redemption_id}}</span><p>{{x.note}}</p></td></tr></tbody></table>
  <table v-else-if="section==='wallet'"><thead><tr><th>兑换</th><th>商品</th><th>积分 / 状态</th><th>申请 / 审核 / 完成</th><th>处理说明 / 流水号</th></tr></thead><tbody><tr v-for="x in items" :key="x.id"><td>#{{x.id}}</td><td>{{x.product_name || '历史兑换'}}</td><td>{{x.points}} / {{statuses[x.status]}}</td><td>{{fmt(x.created_at)}}<br>{{fmt(x.reviewed_at)}}<br>{{fmt(x.completed_at)}}</td><td>{{x.review_note || '暂无处理说明'}}<br>{{x.reference_no || '—'}}<div><button @click="showTimeline(x.id)">处理进度</button> <button @click="report={redemptionId:x.id}">反馈问题</button></div></td></tr></tbody></table>
  <div v-else class="message-list"><article v-for="x in items" :key="x.id" class="message-item" :class="{'is-unread':!x.read}"><div class="message-heading"><h3>{{x.title}}</h3><span class="message-state" :class="{unread:!x.read}">{{x.read?'已读':'未读'}}</span><time>{{fmt(x.created_at)}}</time></div><p class="message-body">{{x.content}}</p><div v-if="x.points || x.task_id || x.redemption_id" class="message-links"><span v-if="x.points" class="message-points">{{x.points}} 积分</span><button v-if="x.task_id" class="text-button" @click="showTask(x.task_id)">查看任务 →</button><button v-if="x.redemption_id" class="text-button" @click="showTimeline(x.redemption_id)">查看兑换进度 →</button></div></article></div></div>
  <p v-if="!items.length && !busy" :class="{'message-empty':section==='notifications'}">{{section==='notifications'?'暂无个人消息，任务结算、兑换处理和反馈回复会在这里通知你。':'没有符合条件的记录'}}</p>
  <div v-if="total>20" class="filters"><button :disabled="page<=1 || busy" @click="page--;load()">上一页</button><span>第 {{page}} 页 · 共 {{total}} 条</span><button :disabled="page*20>=total || busy" @click="page++;load()">下一页</button></div>
 </section>
 </template>
 <div v-if="detail" class="task-detail-overlay" role="presentation" @click.self="detail=null">
  <section class="task-detail-card" role="dialog" aria-modal="true" aria-labelledby="task-detail-title">
   <header class="task-detail-head"><div><span class="task-detail-eyebrow">订单详情</span><h2 id="task-detail-title">订单 #{{detail.pool_order_id || '历史订单'}}</h2></div><button class="task-detail-close" aria-label="关闭订单详情" @click="detail=null">×</button></header>
   <div class="task-detail-summary"><span class="task-state" :class="'state-'+detail.status">{{statuses[detail.status] || detail.status}}</span><strong>{{Number(detail.points || 0).toLocaleString('zh-CN')}} <small>预计积分</small></strong></div>
   <section class="task-detail-section"><h3>任务属性</h3><div class="task-attribute-grid"><div><span>IP 线路</span><strong>{{detail.ip_line || '—'}}</strong></div><div><span>任务类型</span><strong>{{detail.task_type || '—'}}</strong></div><div><span>任务时长</span><strong>{{(detail.duration_seconds / 3600).toLocaleString('zh-CN')}} 小时</strong></div><div><span>单价</span><strong>{{detail.unit_points != null ? Number(detail.unit_points).toLocaleString('zh-CN')+' 积分 / 小时' : '历史固定积分'}}</strong></div></div></section>
   <section class="task-detail-section"><h3>任务时间</h3><div class="task-time-grid"><div><span>接单时间</span><strong>{{fmt(detail.claimed_at)}}</strong></div><div><span>到期时间</span><strong>{{fmt(detail.due_at)}}</strong></div><div><span>完成时间</span><strong>{{fmt(detail.completed_at)}}</strong></div></div></section>
   <div class="task-detail-ledger"><span>已发放积分</span><strong>{{Number(detail.issued_points || 0).toLocaleString('zh-CN')}}</strong><span>关联流水</span><strong>{{detail.ledger_id ? '#'+detail.ledger_id : '尚未入账'}}</strong></div>
   <p v-if="detail.cancel_reason" class="task-detail-note">取消原因：{{detail.cancel_reason}}</p><p v-if="detail.settlement_message" class="task-detail-note">{{detail.settlement_message}}</p>
   <footer class="task-detail-actions"><button class="task-detail-secondary" @click="detail=null">关闭</button><button @click="report={taskId:detail.id}">反馈此任务的问题</button></footer>
  </section>
 </div>
<div v-if="report" class="detail" role="dialog" aria-label="提交问题反馈" style="z-index:40"><button @click="report=null">关闭</button><ServiceCenter :key="JSON.stringify(report)" :api="api" mode="feedback" :task-id="report.taskId" :redemption-id="report.redemptionId"/></div>
 <div v-if="timeline" class="detail" role="dialog" aria-label="兑换进度"><button @click="timeline=null">关闭</button><h3>兑换处理时间线</h3><article v-for="(x,i) in timeline" :key="i" class="row"><div><b>{{({SUBMITTED:'已提交',POINTS_REDEMPTION_APPROVED:'审核通过',POINTS_REDEMPTION_REJECTED:'已退回',POINTS_REDEMPTION_COMPLETED:'已完成',REDEMPTION_APPROVED:'审核通过',REDEMPTION_REJECTED:'已退回',REDEMPTION_COMPLETED:'已完成'})[x.action]||x.action}}</b><p>{{fmt(x.created_at)}}</p><p>{{x.note}}</p><p v-if="x.reference_no">交付单号：{{x.reference_no}}</p></div></article></div>
</section>
</template>
<style scoped>
.workspace .filters.message-toolbar{align-items:center;margin:0 0 16px;gap:12px;padding:12px 16px;background:#f5f8f6;border-radius:8px}
.message-count{font-size:14px;line-height:20px;color:#537369;margin-right:4px}
.message-toolbar button{font-size:14px;line-height:20px;padding:8px 12px}
.workspace .filters.message-toolbar .message-reminder{margin-left:12px;font-size:12px;line-height:16px}
.message-list{display:grid;gap:12px}
.message-item{padding:16px;border:1px solid var(--border);border-radius:8px;background:white}
.message-item.is-unread{background:#f7fbf9;border-color:#dcece2}
.message-heading{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.message-heading h3{font-size:14px;line-height:20px;font-weight:600;margin:0;overflow-wrap:anywhere}
.message-heading time{margin-left:auto;font-size:12px;line-height:16px;color:var(--muted);white-space:nowrap}
.message-state{font-size:12px;line-height:16px;color:var(--muted);white-space:nowrap}
.message-state.unread{color:var(--green);background:#eaf4ef;padding:2px 8px;border-radius:4px}
.message-body{font-size:14px;line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere;color:#617567;margin:8px 0 0}
.message-links{display:flex;align-items:center;gap:16px;margin-top:8px;flex-wrap:wrap}
.message-links .text-button{font-size:12px;line-height:16px;padding:4px 0}
.message-points{font-size:12px;color:var(--green)}
.message-empty{text-align:center;padding:32px 16px;margin:0;color:var(--muted)}
@media(max-width:700px){.message-heading{gap:8px}.message-heading time{width:100%;margin-left:0}.workspace .filters.message-toolbar .message-reminder{margin-left:0}}

.account-sections{display:grid;gap:24px}.account-sections>.panel{margin:0}.current-account .notice{margin-top:16px}.device-id{overflow-wrap:anywhere}

.workspace .filters .message-reminder{display:flex;align-items:center;gap:8px;margin-left:auto;white-space:nowrap}

.help-tabs{display:flex;gap:8px;margin-bottom:24px}
.help-tabs button{padding:8px 12px;background:transparent;color:var(--green);border:1px solid var(--border);border-radius:8px}
.help-tabs button.active{background:var(--green);color:white}
.help-tabs button:hover{background:#eaf4ef;color:var(--green)}
#feedback-panel :deep(.service-center){margin-top:0;padding-top:0;border:0}

.filters.task-filters{margin-top:0;align-items:center}.filters.task-filters label{display:flex;align-items:center;gap:8px;white-space:nowrap}.task-refresh{margin-left:auto;align-self:center}

.filters{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:18px 0}.filters label{display:grid;gap:4px}.filters select{padding:10px;border:1px solid #d9e2dd;border-radius:8px;background:white}.table-wrap{overflow-x:auto}table{min-width:700px;width:100%}.detail{position:fixed;inset:15% 15% auto;background:white;padding:28px;box-shadow:0 0 0 100vmax #0007;z-index:30;max-height:70vh;overflow:auto;border-radius:16px}.task-detail-overlay{position:fixed;inset:0;z-index:35;display:grid;place-items:center;padding:24px;background:rgb(20 34 29 / 52%);backdrop-filter:blur(3px)}.task-detail-card{width:min(640px,100%);max-height:min(780px,calc(100vh - 48px));overflow:auto;padding:28px;background:#fff;border:1px solid #e2ebe6;border-radius:18px;box-shadow:0 24px 70px rgb(20 34 29 / 22%);color:#263c35}.task-detail-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding-bottom:20px;border-bottom:1px solid #e8eeea}.task-detail-eyebrow{font-size:12px;color:#71857c;letter-spacing:.04em}.task-detail-head h2{font-size:25px;margin:5px 0}.task-detail-head p{margin:0;color:#71857c;font-size:14px}.task-detail-close{width:38px;height:38px;border:1px solid #e2ebe6;border-radius:50%;background:#fff;color:#62786e;font-size:25px;line-height:1}.task-detail-close:hover{background:#f2f7f4}.task-detail-summary{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:20px 0;padding:17px 18px;background:#f2f7f4;border-radius:12px}.task-detail-summary>strong{font-size:23px;color:#126c58}.task-detail-summary small{font-size:12px;font-weight:500;color:#71857c}.task-state{padding:6px 10px;border-radius:20px;background:#e4f2eb;color:#26734d;font-size:13px;font-weight:600}.task-state.state-CLAIMED{background:#eaf2f8;color:#3e6885}.task-state.state-CANCELLED{background:#f5ecea;color:#a45143}.task-detail-section{margin-top:22px}.task-detail-section h3{margin:0 0 12px;font-size:15px}.task-attribute-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.task-attribute-grid>div,.task-time-grid>div{display:grid;gap:7px;padding:13px 14px;background:#fafbf9;border:1px solid #edf1ed;border-radius:10px}.task-attribute-grid span,.task-time-grid span,.task-detail-ledger span{font-size:12px;color:#7b8c84}.task-attribute-grid strong,.task-time-grid strong{font-size:14px;font-weight:600;overflow-wrap:anywhere}.task-time-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.task-time-grid>div:last-child{grid-column:1 / -1}.task-detail-ledger{display:grid;grid-template-columns:1fr auto;gap:8px 16px;margin-top:20px;padding-top:16px;border-top:1px solid #e8eeea}.task-detail-ledger strong{font-size:14px;text-align:right}.task-detail-note{margin:14px 0 0;padding:12px 14px;border-radius:9px;background:#fafbf9;color:#61756c;font-size:13px;white-space:pre-wrap}.task-detail-actions{display:flex;justify-content:flex-end;gap:10px;margin-top:22px}.task-detail-actions button{padding:10px 15px;border:1px solid #126c58;border-radius:9px;background:#126c58;color:white;font-weight:600}.task-detail-actions .task-detail-secondary{border-color:#dce6e0;background:white;color:#526a5f}.multiline{white-space:pre-wrap}details{padding:12px 0}@media(max-width:560px){.task-detail-overlay{padding:12px}.task-detail-card{padding:20px;border-radius:14px;max-height:calc(100vh - 24px)}.task-detail-head h2{font-size:21px}.task-detail-summary{padding:14px}.task-attribute-grid{gap:8px}.task-attribute-grid>div,.task-time-grid>div{padding:11px}.task-attribute-grid strong,.task-time-grid strong{font-size:13px}.task-detail-actions button{flex:1}}
</style>
