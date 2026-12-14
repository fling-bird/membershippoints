<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import ConfirmDialog from './components/ConfirmDialog.vue'
import Workspace from './components/Workspace.vue'
import AppIcon from './components/AppIcon.vue'

const sidebarCollapsed = ref(localStorage.getItem('client_sidebar_collapsed') === 'true')
function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  try { localStorage.setItem('client_sidebar_collapsed', String(sidebarCollapsed.value)) } catch {}
}
const API = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const redeemConfirm = ref(false), redeemError = ref(''), shopPicker = ref(false), shopChecking = ref(false)
const renewConfirm = ref(false), renewError = ref(''), renewing = ref(false), signingIn = ref(false)
const successMessage = ref('')
let successTimer
function clearSuccess() {
  clearTimeout(successTimer)
  successMessage.value = ''
}
function notifySuccess(text) {
  clearSuccess()
  successMessage.value = text
  successTimer = setTimeout(clearSuccess, 3000)
}
const token = ref(localStorage.getItem('client_token') || '')
const refreshToken = ref(localStorage.getItem('client_refresh_token') || '')
const deviceId = localStorage.getItem('device_id') || crypto.randomUUID()
localStorage.setItem('device_id', deviceId)
const login = reactive({ username: '', password: '', device_id: deviceId })
const overview = ref(null), tasks = ref([]), history = ref([]), redemptions = ref([]), ledger = ref([])
const tasksInfo = ref({}), message = ref(''), loading = ref(false), syncing = ref(false), redeeming = ref(false)
const now = ref(Date.now()), tab = ref('home'), serverOffset = ref(0), online = ref(navigator.onLine)
let ticker, poller, refreshPromise, syncPromise, epoch = 0
const points = value => `${Number(value || 0).toLocaleString('zh-CN')} 积分`
const statusText = value => ({AVAILABLE:'待领取',CLAIMED:'计时中',COMPLETED:'已完成',EXPIRED:'已过期',CANCELLED:'已取消',SUBMITTED:'待审核',APPROVED:'已批准',REJECTED:'已退回'}[value] || value)
const ledgerText = value => ({CHECKIN_ISSUE:'任务积分',REDEEM_FREEZE:'兑换冻结',REDEEM_RETURN:'兑换退回',REDEEM_COMPLETE:'兑换完成',ADJUSTMENT:'积分调整',DAILY_SIGNIN:'每日签到',RENEWAL_FEE:'账号续费'}[value] || value)
const hours = seconds => `${(seconds / 3600).toFixed(seconds % 3600 ? 1 : 0)} 小时`
const unreadAnnouncements=ref(0)
const unreadNotifications=ref(0), lastSynced=ref(null), auxiliaryError=ref(''), featured=ref([]), servicePolicy=ref(null), publicHelp=ref(''), showHelp=ref(false), reminder=ref('')
const remindersEnabled=ref(localStorage.getItem('member_reminders')!=='off')
let lastUnread=null,lastReminder=0,pendingReminder=false
async function loadPublicHelp(){showHelp.value=!showHelp.value;if(showHelp.value){try{publicHelp.value=(await api('/v1/services/public-help')).support_text}catch{publicHelp.value='暂时无法获取客服信息，请联系为您开户的运营人员。'}}}
function toggleReminders(){localStorage.setItem('member_reminders',remindersEnabled.value?'on':'off')}
const navigation = [
 {id:'home',label:'积分中心',description:'查看接单进度、结算和积分'},
 {id:'market',label:'订单市场',description:'按时长、线路和任务类型筛选平台订单'},
 {id:'tasks',label:'我的任务',description:'查看接单记录、计时状态和结算结果'},
 {id:'wallet',label:'积分兑换',description:'兑换商品，查看积分记录与处理进度'},
 {id:'notifications',label:'消息中心',description:'查看任务入账和兑换处理消息'},
 {id:'account',label:'账号管理',description:'管理账号与安全设置'},
 {id:'help',label:'平台帮助',description:'获取平台服务与使用帮助'},
]
const currentPage=computed(()=>navigation.find(item=>item.id===tab.value))
const selectedOrders = ref([]), batchBusy = ref(false), batchResults = ref([]), helpInfo = ref(null)
const claimFlow = ref(null)
const claimStages = ['订单信息确认中', '订单信息同步中', '正在提交接单', '接单成功']
const claimTheme = computed(() => {
 const type=String(claimFlow.value?.offer?.task_type || '').toLowerCase()
 if(/网络|线路|ip|network|route|cdn|节点|加速|探测/.test(type))return 'network'
 if(/游戏|测试|发布|灰度|拉新|game/.test(type))return 'game'
 if(/大模型|模型|ai|llm/.test(type))return 'ai'
 if(/数据|表格|统计|爬虫|算力|调度|data|sheet|compute/.test(type))return 'data'
 if(/图片|设计|视觉|素材|image|design/.test(type))return 'visual'
 if(!type)return 'general'
 let hash=0;for(const char of type)hash=(hash*31+char.charCodeAt(0))|0
 return ['general','network','game','ai','data','visual'][Math.abs(hash)%6]
})
const claimThemeLabel = computed(() => ({network:'NETWORK LINK',game:'GAME SESSION',ai:'AI COMPUTE',data:'DATA PROCESS',visual:'CREATIVE TASK',general:'ORDER CONNECT'}[claimTheme.value]))
const wait = ms => new Promise(resolve=>setTimeout(resolve,ms))
async function animateClaimSteps(){
 for(let step=1;step<claimStages.length-1;step++){
  await wait(500)
  if(claimFlow.value?.state==='processing')claimFlow.value.step=step
 }
 // Keep “正在提交接单” visible for at least half a second before showing the API result.
 await wait(500)
}
const filters = reactive({minHours:'',maxHours:'',minPoints:'',minUnit:'',sort:'default'})
const visibleOffers = computed(() => {
 const list=tasks.value.map(task => ({...task, claimable: !helpInfo.value?.claim_paused && !membership.value.expired && (overview.value?.available_slots || 0)>0})).filter(task =>
 (!filters.minHours||task.duration_seconds>=Number(filters.minHours)*3600) && (!filters.maxHours||task.duration_seconds<=Number(filters.maxHours)*3600) && (!filters.minPoints||task.points>=Number(filters.minPoints)) && (!filters.minUnit||(task.unit_points??0)>=Number(filters.minUnit)))
 if(filters.sort==='hours')list.sort((a,b)=>a.duration_seconds-b.duration_seconds)
 if(filters.sort==='points')list.sort((a,b)=>b.points-a.points)
 if(filters.sort==='unit')list.sort((a,b)=>(b.unit_points??0)-(a.unit_points??0))
 return list
})
const membership = computed(() => overview.value?.membership || {})
const expiresDate = computed(() => membership.value.expires_at ? new Date(membership.value.expires_at+'Z') : null)
const daysLeft = computed(() => expiresDate.value ? Math.ceil((expiresDate.value.getTime() - now.value) / 86400000) : null)
const renewShort = computed(() => (overview.value?.available_points || 0) < (membership.value.renewal_fee_points || 0))
const canRenew = computed(() => online.value && !renewing.value && !renewShort.value)
const hasOpenRedemption = computed(() => redemptions.value.some(item => ['SUBMITTED','APPROVED'].includes(item.status)))
const selectedProduct = ref(null)
const canRedeem = computed(() => !!servicePolicy.value?.redemption_enabled && !!selectedProduct.value && online.value && !redeeming.value && !hasOpenRedemption.value && overview.value?.available_points >= selectedProduct.value.points)
const progress = task => Math.min(100, Math.max(0, (now.value - new Date(task.claimed_at+'Z').getTime()) / (task.duration_seconds * 1000) * 100))
const secondsLeft = task => Math.max(0, Math.ceil((new Date(task.due_at+'Z').getTime() - now.value) / 1000))
const remaining = task => { const seconds = secondsLeft(task); return seconds ? `${Math.floor(seconds/3600)}时 ${Math.floor(seconds%3600/60)}分 ${seconds%60}秒` : '已到期，正在同步结算' }

function persistSession(session) {
  token.value = session.access_token; refreshToken.value = session.refresh_token
  localStorage.setItem('client_token', token.value); localStorage.setItem('client_refresh_token', refreshToken.value)
}
async function renewSession() {
  if (!refreshPromise) {
    const started = epoch, credential = refreshToken.value
    refreshPromise = (async () => {
      const response = await fetch(`${API}/v1/auth/refresh`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({refresh_token:credential})})
      if (started !== epoch) throw new Error('登录已切换')
      if (!response.ok) {
        if ([401,403].includes(response.status)) { message.value='登录已失效，请重新登录'; signOut() }
        throw new Error(response.status >= 500 ? '服务暂不可用，请稍后重试' : '登录已失效，请重新登录')
      }
      const session = await response.json()
      if (started === epoch) persistSession(session)
    })().finally(() => { refreshPromise = null })
  }
  return refreshPromise
}
async function api(path, options={}, retried=false) {
  const started = epoch
  const headers = {'Content-Type':'application/json', ...(options.headers||{})}
  if(token.value) headers.Authorization=`Bearer ${token.value}`
  const response = await fetch(`${API}${path}`, {...options, headers})
  if (started !== epoch) throw new Error('登录已切换')
  if (response.status === 401 && path !== '/v1/auth/login') {
    if (refreshToken.value && !retried) { await renewSession(); return api(path, options, true) }
    message.value='登录已失效，请重新登录'; signOut()
  }
  if (!response.ok) {
    const data=await response.json().catch(()=>({})), detail=data.detail
    const error=new Error(Array.isArray(detail) ? detail.map(item=>item.msg).join('；') : detail?.message || detail || '网络请求失败')
    error.status=response.status; error.code=detail?.code; throw error
  }
  return response.json()
}
async function signIn() {
  loading.value=true; message.value=''
  try { const session=await api('/v1/auth/login',{method:'POST',body:JSON.stringify(login)}); epoch++; persistSession(session); await sync() }
  catch(e){message.value=e.message} finally{loading.value=false}
}
function signOut() {
  redeemConfirm.value=false;renewConfirm.value=false
  epoch++; token.value=''; refreshToken.value=''; overview.value=null; tasks.value=[]; tasksInfo.value={}; history.value=[]; redemptions.value=[]; ledger.value=[]; selectedOrders.value=[]; batchResults.value=[]; helpInfo.value=null; servicePolicy.value=null;featured.value=[];auxiliaryError.value='';reminder.value='';lastUnread=null;pendingReminder=false;lastSynced.value=null;unreadNotifications.value=0;unreadAnnouncements.value=0;tab.value='home'
  localStorage.removeItem('client_token'); localStorage.removeItem('client_refresh_token')
}
async function sync(refreshMarket=true) {
  if (!token.value) return
  if (syncPromise) { await syncPromise; if (!refreshMarket || !token.value) return }
  const started=epoch, needMarket=refreshMarket || !tasks.value.length
  syncing.value=true
  syncPromise=(async()=>{
    try {
      // Core overview remains usable when an auxiliary panel is unavailable.
      const o=await api('/v1/account/overview')
      if(started !== epoch) return
      overview.value=o; serverOffset.value=new Date(o.server_time+'Z').getTime()-Date.now(); now.value=Date.now()+serverOffset.value
      online.value=true;lastSynced.value=new Date()
      const paths=['/v1/workspace/redemptions?size=1','/v1/workspace/help','/v1/workspace/notifications?size=1','/v1/services/announcements/featured','/v1/services/policy','/v1/services/announcements?page_no=1']
      if(needMarket)paths.push('/v1/task-market')
      const results=await Promise.allSettled(paths.map(path=>api(path)))
      if(started!==epoch)return
      auxiliaryError.value=results.some(x=>x.status==='rejected')?'部分信息暂未更新，可重试同步。已显示内容以最近一次同步为准。':''
      const get=i=>results[i]?.status==='fulfilled'?results[i].value:null
      const w=get(0),help=get(1),notices=get(2),pinned=get(3),policy=get(4),announcements=get(5),t=get(6)
      if(announcements)unreadAnnouncements.value=announcements.unread
      if(w)redemptions.value=w.items
      if(help)helpInfo.value=help
      if(pinned)featured.value=pinned
      if(policy)servicePolicy.value=policy
      if(notices){
        if(lastUnread!==null && notices.unread>lastUnread)pendingReminder=true
        if(!notices.unread)pendingReminder=false
        if(pendingReminder && remindersEnabled.value && servicePolicy.value?.reminders_enabled && Date.now()-lastReminder>=servicePolicy.value.reminder_interval_seconds*1000){reminder.value=`有 ${notices.unread} 条未读消息，可前往消息中心查看任务和兑换进展。`;lastReminder=Date.now();pendingReminder=false}
        lastUnread=notices.unread;unreadNotifications.value=notices.unread
      }
      for(const active of o.active_tasks) if(active.pool_order_id) localStorage.removeItem(`pending_market_${o.username}_${active.pool_order_id}`)
      if(t){tasksInfo.value=t;tasks.value=t.items||[];selectedOrders.value=[]}

    } catch(e) {if(started === epoch){message.value=navigator.onLine?`核心数据同步失败：${e.message}`:'网络已断开，恢复连接后将自动同步';online.value=false}}
  })()
  try {await syncPromise} finally {syncPromise=null;syncing.value=false}
}
function stableKey(name){let key=localStorage.getItem(name);if(!key){key=crypto.randomUUID();localStorage.setItem(name,key)}return key}
async function openShop(){
  if(shopChecking.value||!online.value)return
  shopChecking.value=true
  try{
    servicePolicy.value=await api('/v1/services/policy')
    if(!servicePolicy.value.redemption_enabled){shopPicker.value=false;message.value='积分兑换已关闭，暂不可兑换。';return}
    shopPicker.value=true
  }catch(e){message.value=`暂时无法确认兑换状态，请检查网络后重试：${e.message}`}
  finally{shopChecking.value=false}
}
async function chooseShopProduct(product){
  if(shopChecking.value||!online.value)return
  shopChecking.value=true
  try{
    servicePolicy.value=await api('/v1/services/policy')
    if(!servicePolicy.value.redemption_enabled){shopPicker.value=false;message.value='积分兑换已关闭，暂不可兑换。';return}
    const current=servicePolicy.value.products?.find(item=>item.id===product.id)
    if(!current){message.value='该商品已下架，请重新选择。';return}
    selectedProduct.value=current;shopPicker.value=false;redeemError.value='';redeemConfirm.value=true
  }catch(e){message.value=`暂时无法确认兑换状态，请检查网络后重试：${e.message}`}
  finally{shopChecking.value=false}
}
async function claim(offer){
  if(loading.value || !offer.claimable || !online.value)return
  loading.value=true
  claimFlow.value={offer,step:0,state:'processing',task:null,error:'',count:1,successCount:0}
  const keyName=`pending_market_${overview.value.username}_${offer.id}`
  try {
    let pending
    try { pending=JSON.parse(localStorage.getItem(keyName)||'null') } catch { localStorage.removeItem(keyName) }
    if(!pending){pending={key:crypto.randomUUID(),revision:offer.config_revision};localStorage.setItem(keyName,JSON.stringify(pending))}
    const request=api(`/v1/task-market/${offer.id}/claim`,{method:'POST',headers:{'Idempotency-Key':pending.key},body:JSON.stringify({config_revision:pending.revision})})
    const animation=animateClaimSteps()
    const [task]=await Promise.all([request,animation])
    localStorage.removeItem(keyName);claimFlow.value={...claimFlow.value,state:'success',step:claimStages.length-1,task,successCount:1};notifySuccess(`${offer.title} 接单成功`);await sync()
  } catch(e) {
    if(e.status>=400 && e.status<500 && e.code!=='REQUEST_IN_PROGRESS')localStorage.removeItem(keyName)
    claimFlow.value={...claimFlow.value,state:'error',error:e.message};message.value=e.message;await sync()
  } finally {loading.value=false}
}
async function redeem(){
  if(!canRedeem.value)return
  redeemError.value=''
  redeeming.value=true
  const keyName=`pending_redemption_${overview.value.username}_${selectedProduct.value.id}`
  try {
    servicePolicy.value=await api('/v1/services/policy')
    if(!servicePolicy.value.redemption_enabled){redeemConfirm.value=false;selectedProduct.value=null;message.value='积分兑换已关闭，暂不可兑换。';return}
    const current=servicePolicy.value.products?.find(item=>item.id===selectedProduct.value.id)
    if(!current){redeemConfirm.value=false;selectedProduct.value=null;message.value='该商品已下架，请重新选择。';return}
    selectedProduct.value=current
    await api('/v1/points/redemptions',{method:'POST',headers:{'Idempotency-Key':stableKey(keyName)},body:JSON.stringify({product_id:selectedProduct.value.id})})
    localStorage.removeItem(keyName);redeemConfirm.value=false;message.value='兑换申请已提交，积分已冻结，等待人工审核';selectedProduct.value=null;await sync(false)
  } catch(e) {
    if(e.status>=400 && e.status<500 && e.code!=='REQUEST_IN_PROGRESS')localStorage.removeItem(keyName)
    message.value=e.message;redeemError.value=e.message
  } finally {redeeming.value=false}
}
async function signinToday(){
  if(signingIn.value || !online.value)return
  signingIn.value=true
  try { const result=await api('/v1/account/signin',{method:'POST'}); notifySuccess(`签到成功，获得 ${points(result.points)}`); await sync(false) }
  catch(e){message.value=e.message;await sync(false)} finally{signingIn.value=false}
}
async function renew(){
  if(!canRenew.value)return
  renewError.value=''
  renewing.value=true
  const keyName=`pending_renewal_${overview.value.username}`
  try {
    const result=await api('/v1/account/renewals',{method:'POST',headers:{'Idempotency-Key':stableKey(keyName)}})
    localStorage.removeItem(keyName);renewConfirm.value=false;notifySuccess(`续费成功，有效期至 ${new Date(result.expires_at+'Z').toLocaleDateString('zh-CN')}`);await sync(false)
  } catch(e) {
    if(e.status>=400 && e.status<500 && e.code!=='REQUEST_IN_PROGRESS')localStorage.removeItem(keyName)
    renewError.value=e.message
  } finally {renewing.value=false}
}
async function claimSelected(){
 if(batchBusy.value || !selectedOrders.value.length)return
 batchBusy.value=true
 claimFlow.value={offer:null,step:0,state:'processing',task:null,error:'',count:selectedOrders.value.length,successCount:0}
 const storageKey=`pending_batch_${overview.value.username}`
 try{
  let pending
  try{pending=JSON.parse(localStorage.getItem(storageKey)||'null')}catch{localStorage.removeItem(storageKey)}
  if(!pending){pending={key:crypto.randomUUID(),items:tasks.value.filter(x=>selectedOrders.value.includes(x.id)).map(x=>({id:x.id,config_revision:x.config_revision}))};localStorage.setItem(storageKey,JSON.stringify(pending))}
  const request=api('/v1/workspace/claim-batch',{method:'POST',headers:{'Idempotency-Key':pending.key},body:JSON.stringify({items:pending.items})})
  const animation=animateClaimSteps()
  const [result]=await Promise.all([request,animation])
  batchResults.value=result.items;localStorage.removeItem(storageKey)
  const accepted=result.items.filter(item=>item.ok)
  claimFlow.value={...claimFlow.value,state:accepted.length?'success':'error',step:claimStages.length-1,task:accepted[0]?.task||null,successCount:accepted.length,error:accepted.length?'':result.items[0]?.message||'订单暂未接单成功'}
  await sync()
 }catch(e){if(e.status>=400&&e.status<500&&e.code!=='REQUEST_IN_PROGRESS')localStorage.removeItem(storageKey);claimFlow.value={...claimFlow.value,state:'error',error:e.message};message.value=e.message}finally{batchBusy.value=false}
}
function viewClaimedTasks(){claimFlow.value=null;tab.value='tasks'}
watch(tab,()=>{clearSuccess();window.scrollTo({top:0,behavior:'instant'})})
watch(token, clearSuccess)
const onOnline=()=>sync(), onOffline=()=>{online.value=false}
onMounted(()=>{ticker=setInterval(()=>now.value=Date.now()+serverOffset.value,1000);poller=setInterval(()=>sync(false),15000);window.addEventListener('online',onOnline);window.addEventListener('offline',onOffline);if(token.value)sync()})
onBeforeUnmount(()=>{clearSuccess();clearInterval(ticker);clearInterval(poller);window.removeEventListener('online',onOnline);window.removeEventListener('offline',onOffline)})
</script>

<template>
  <main v-if="!token" class="login-view"><section><img class="brand-logo" src="/logo.svg" alt="会员积分" width="48" height="48" /><h1>领取订单<br><em>积分持续积累</em></h1><p>管理订单，查看进度，记录每一笔积分。</p></section><form @submit.prevent="signIn"><h2>登录会员积分客户端</h2><p>首次登录将自动绑定当前设备</p><label>会员账号<input v-model="login.username" autocomplete="username" required></label><label>密码<input v-model="login.password" type="password" autocomplete="current-password" required></label><button :disabled="loading">{{loading?'登录中…':'安全登录'}}</button><div class="message">{{message}}</div><button type="button" class="text-button" @click="loadPublicHelp">忘记密码 / 换机帮助</button><p v-if="showHelp" class="multiline">{{publicHelp}}</p></form></main>
  <div v-else-if="overview" class="app-shell" :class="{'sidebar-collapsed': sidebarCollapsed}">
    <ConfirmDialog :show="redeemConfirm" title="确认申请兑换" :busy="redeeming" :disabled="!canRedeem" @cancel="redeemConfirm = false" @confirm="redeem">
      <p>本次兑换：<strong>{{ selectedProduct?.name }}</strong></p>
      <p>所需积分：<strong>{{ points(selectedProduct?.points) }}</strong>，当前可用 {{ points(overview.available_points) }}。</p>
      <p>提交后积分将冻结，等待人工审核；退回后恢复可用。</p>
      <p v-if="redeemError" role="alert">{{ redeemError }}</p>
    </ConfirmDialog>
    <ConfirmDialog :show="renewConfirm" title="确认续费" confirm-text="确认续费" :busy="renewing" :disabled="!canRenew" @cancel="renewConfirm = false" @confirm="renew">
      <p>本次续费 1 个月，扣除 <strong>{{ points(membership.renewal_fee_points) }}</strong>，当前可用 {{ points(overview.available_points) }}。</p>
      <p>有效期从{{ membership.expired ? '今天' : '当前到期日' }}起顺延 1 个月，最多可提前续到 12 个月后。</p>
      <p v-if="renewShort" role="alert">可用积分不足，请联系运营人员。</p>
      <p v-if="renewError" role="alert">{{ renewError }}</p>
    </ConfirmDialog>
    <aside id="client-sidebar" class="app-sidebar">
      <div class="brand"><img class="brand-logo" src="/logo.svg" alt="会员积分" width="40" height="40" /><div><b>会员积分</b></div></div>
      <div class="nav-caption">工作空间</div>
      <nav aria-label="主导航"><button v-for="item in navigation" :key="item.id" :title="item.label" :aria-label="item.label" :class="{active:tab===item.id}" :aria-current="tab===item.id?'page':undefined" @click="tab=item.id"><AppIcon :name="item.id"/><span>{{item.label}}</span><b v-if="item.id==='notifications' && (unreadNotifications+unreadAnnouncements)" class="nav-count">{{unreadNotifications+unreadAnnouncements}}</b><span v-if="tab===item.id" class="nav-indicator"></span></button></nav>

      <div class="profile"><div class="avatar">{{overview.username.slice(0,1).toUpperCase()}}</div><div><b>{{overview.username}}</b><small>会员账号</small></div><button class="icon-button" aria-label="退出登录" title="退出登录" @click="signOut"><AppIcon name="logout"/></button></div>
    </aside>
    <div class="workspace-shell">
    <header class="topbar"><div class="topbar-location"><button class="icon-button sidebar-toggle" type="button" :aria-label="sidebarCollapsed ? '展开菜单' : '折叠菜单'" :title="sidebarCollapsed ? '展开菜单' : '折叠菜单'" :aria-expanded="!sidebarCollapsed" aria-controls="client-sidebar" @click="toggleSidebar"><AppIcon :name="sidebarCollapsed ? 'expandMenu' : 'collapseMenu'" /></button><div class="header-heading"><h1 class="heading-6">{{currentPage.label}}</h1></div></div><div class="sync-status"><span :class="['connection',{offline:!online}]">{{!online?'连接中断':'已连接'}}</span><span class="last-sync" v-if="lastSynced">最近同步 {{lastSynced.toLocaleTimeString('zh-CN',{hour12:false})}}</span><button class="icon-button mobile-signout" aria-label="退出登录" @click="signOut"><AppIcon name="logout"/></button></div></header>
    <main>
      <div v-if="successMessage" class="notice" role="status">{{successMessage}}<button type="button" aria-label="关闭成功提示" @click="clearSuccess">×</button></div>
      <div v-if="message" class="notice">{{message}}<button @click="message=''">×</button></div>
      <p v-if="auxiliaryError" class="notice">{{auxiliaryError}}<button @click="sync()">重试</button></p><p v-if="reminder" class="notice" role="status">{{reminder}}<button @click="tab='notifications';reminder=''">查看</button></p><p v-for="item in featured" :key="item.id" class="notice">{{item.title}}<button @click="tab='notifications'">查看公告</button></p><p v-if="helpInfo?.claim_paused" class="notice">{{helpInfo.pause_message}}</p><p v-if="membership.expired" class="notice" role="alert">账号已于 {{expiresDate.toLocaleDateString('zh-CN')}} 到期，暂停接单和签到；进行中的任务照常入账，积分仍可兑换。<button @click="renewError='';renewConfirm=true">去续费</button></p>
      <template v-if="tab==='home'">
        <section class="cards summary-cards" :class="{ 'has-signin': membership.signin_enabled }">
          <article><span>进行中 / 同时接单上限</span><b>{{overview.active_count}} / {{overview.max_active_tasks}}</b><small>还可领取 {{overview.available_slots}} 个</small></article>
          <article><span>任务累计获得</span><b>{{points(overview.task_earned_points)}}</b><small>补发 {{points(overview.adjustment_added_points)}} · 扣减 {{points(overview.adjustment_deducted_points)}}<template v-if="overview.signin_earned_points"> · 签到 {{points(overview.signin_earned_points)}}</template><template v-if="overview.renewal_spent_points"> · 续费 {{points(overview.renewal_spent_points)}}</template></small></article>
          <article><span>可用积分</span><b>{{points(overview.available_points)}}</b></article>
          <article v-if="membership.signin_enabled"><span>每日签到</span><b>{{membership.signed_today ? '今日已签到' : `+${points(membership.signin_preview_points)}`}}</b><small>按可用积分的 {{membership.signin_rate_bps / 100}}% 发放，每次 {{membership.signin_min_points}}–{{membership.signin_max_points}} 积分</small><button :disabled="membership.signed_today || membership.expired || signingIn || !online" @click="signinToday">{{signingIn ? '签到中…' : membership.signed_today ? '明天再来' : '立即签到'}}</button></article>
        </section>
        <section v-if="membership.renewal_enabled" class="cards">
          <article v-if="membership.renewal_enabled && expiresDate"><span>账号有效期</span><b>{{membership.expired ? '已到期' : `剩余 ${daysLeft} 天`}}</b><small>{{membership.expired ? '到期于' : '有效至'}} {{expiresDate.toLocaleDateString('zh-CN')}} · 续费 {{points(membership.renewal_fee_points)}} / 月<template v-if="!membership.expired && daysLeft <= 3">，即将到期</template></small><button :disabled="renewing || !online" @click="renewError='';renewConfirm=true">续费 1 个月</button></article>
        </section>
        <section class="panel offers"><div class="panel-head"><div><h2>订单如何转为积分</h2><p>订单由平台按当前任务规则生成。接单后服务端开始计时，到期后按订单积分结算，并记录在积分流水中。</p></div><button @click="tab='market'">查看可接订单 <span aria-hidden="true">↗</span></button></div></section>
        <section class="panel">
          <div class="panel-head"><h2>进行中的任务 <span class="count-pill">{{overview.active_count}}</span></h2><button class="text-button" @click="tab='tasks'">查看全部任务 →</button></div>
          <p v-if="overview.pending_settlement_count">{{overview.pending_settlement_count}} 个任务已到期，等待积分入账，名额已释放。</p>
          <div v-if="!overview.active_tasks.length" class="empty-row"><AppIcon name="tasks"/><h3>暂无进行中的订单</h3><p>在订单市场查看平台生成的订单，接单后会显示在这里并开始计时。</p><button class="sync" @click="tab='market'">查看可接订单</button></div>
          <div v-for="task in overview.active_tasks.slice(0,5)" :key="task.id" class="offer">
            <div><b>{{task.pool_order_id ? `订单 #${task.pool_order_id}` : '历史任务'}} · #{{task.id}}</b><small>IP 线路：{{task.ip_line || "—"}} · 任务类型：{{task.task_type || "—"}} · {{points(task.points)}} · {{hours(task.duration_seconds)}}{{task.unit_points != null ? ` · 单价 ${task.unit_points} 积分/小时` : ''}} · {{new Date(task.due_at+'Z').toLocaleString('zh-CN')}} 到期</small>
            <div class="bar"><i :style="{width:progress(task)+'%'}"></i></div></div>
            <span>{{progress(task).toFixed(1)}}% · {{remaining(task)}}</span>
          </div>
        </section>
      </template>
      <section v-if="tab==='market'" class="panel market-panel">
        <div class="panel-head"><div><h2>可接订单 <span class="count-pill">{{visibleOffers.length}}</span></h2></div><div class="market-actions"><div class="capacity"><span class="status-dot"></span>还可接单 <strong>{{overview.available_slots || 0}}</strong> 个</div><button class="sync" :disabled="syncing" @click="sync()">刷新换一批</button></div></div>
        <p v-if="!tasksInfo.configured">订单市场尚未配置，请联系运营人员。</p>
        <p v-else-if="!overview.available_slots">已达到同时接单上限；已到期订单会释放接单名额，积分以服务端结算记录为准。</p><p v-else-if="!visibleOffers.length">当前没有符合条件的可接订单。可调整筛选条件，或稍后刷新查看。</p>
        <div class="market-filters filter-fields"><label>最短时长 / 小时<input type="number" min="1" v-model="filters.minHours"></label><label>最长时长 / 小时<input type="number" min="1" v-model="filters.maxHours"></label><label>最低积分<input type="number" min="1" v-model="filters.minPoints"></label><label>最低单价 / 积分<input type="number" min="1" v-model="filters.minUnit"></label><label>排序方式<select v-model="filters.sort"><option value="default">默认顺序</option><option value="hours">时长从短到长</option><option value="points">积分从高到低</option><option value="unit">单价从高到低</option></select></label></div>
        <div class="batch-toolbar"><div><b>已选 {{selectedOrders.length}} 条订单</b><small>筛选当前批次 · 最多选择 100 条 · 领取数量受剩余名额限制</small></div>
        <button :disabled="batchBusy || loading || !selectedOrders.length || !online || helpInfo?.claim_paused || membership.expired" @click="claimSelected">{{batchBusy?'正在接单…':`接单已选 ${selectedOrders.length} 条`}}</button></div>
        <details v-if="batchResults.length"><summary>批量结果：成功 {{batchResults.filter(x=>x.ok).length}} / {{batchResults.length}}</summary><p v-for="x in batchResults" :key="x.order_id">订单 #{{x.order_id}}：{{x.ok?'接单成功':x.message}}</p></details>
        <div class="market-table-wrap">
          <table class="market-table" aria-label="订单市场">
            <thead>
              <tr><th scope="col" class="selection-column">选择</th><th scope="col">订单号</th><th scope="col">状态</th><th scope="col" class="numeric">任务时长</th><th scope="col">IP 线路</th><th scope="col">任务类型</th><th scope="col" class="numeric">单价（积分 / 小时）</th><th scope="col" class="numeric">完成积分</th><th scope="col" class="action-column">操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="offer in visibleOffers" :key="offer.id" :class="{ 'is-selected': selectedOrders.includes(offer.id) }">
                <td class="selection-column"><input type="checkbox" :value="offer.id" v-model="selectedOrders" :disabled="!offer.claimable || loading || batchBusy || !online || (selectedOrders.length>=100 && !selectedOrders.includes(offer.id))" :aria-label="`选择订单 ${offer.id}`"></td>
                <td class="order-title">{{offer.title}}</td>
                <td><span class="badge">{{offer.active ? '计时中' : '待接单'}}</span></td>
                <td class="numeric">{{hours(offer.duration_seconds)}}</td>
                <td>{{offer.ip_line || "—"}}</td><td>{{offer.task_type || "—"}}</td>
                <td class="numeric">{{offer.unit_points != null ? Number(offer.unit_points).toLocaleString('zh-CN') : '—'}}</td>
                <td class="numeric reward-points">{{points(offer.points)}}</td>
                <td class="action-column"><button :disabled="!offer.claimable || loading || batchBusy || !online" @click="claim(offer)">{{loading&&claimFlow?.offer?.id===offer.id?'正在接单…':offer.active ? '计时中' : membership.expired ? '账号已到期' : helpInfo?.claim_paused ? '暂停领取' : !overview.available_slots ? '已达上限' : '选择接单'}}</button></td>
              </tr>
              <tr v-if="!visibleOffers.length"><td colspan="9" class="empty-row">{{tasks.length ? '没有符合筛选条件的订单，请调整筛选条件。' : '暂无可接订单，请稍后刷新。'}}</td></tr>
            </tbody>
          </table>
        </div>
        <p class="market-tip">每单仅限一人领取。如订单已被领取，刷新后可选择其他订单。</p>
      </section>
      <section v-if="tab==='wallet'" class="cards">
        <article><span>可用积分</span><b>{{points(overview.available_points)}}</b><small>可用于积分兑换</small></article>
        <article><span>冻结积分</span><b>{{points(overview.frozen_points)}}</b><small>兑换处理中，退回后恢复可用</small></article>
        <article><span>累计已兑换</span><b>{{points(overview.redeemed_points)}}</b><small>由后台确认完成的兑换</small></article>
      </section>
      <p v-if="tab==='wallet' && hasOpenRedemption" class="notice">已有兑换申请正在处理，完成或退回后可再次申请。</p>
      <section v-if="tab==='wallet'" class="panel shop-entry"><div><h2>积分兑换</h2><p v-if="servicePolicy?.redemption_enabled">可用积分：{{points(overview.available_points)}}。选择商品后提交兑换申请。</p><p v-if="servicePolicy?.redemption_delivery" class="shop-notice">{{servicePolicy.redemption_delivery}}</p></div><button :disabled="!online || shopChecking || !servicePolicy?.redemption_enabled" @click="openShop">{{shopChecking?'正在确认…':'选择兑换商品'}}</button></section>
      <div v-if="shopPicker" class="shop-picker-overlay" @click.self="shopPicker=false"><section class="shop-picker" role="dialog" aria-modal="true" aria-labelledby="shop-picker-title"><header><div><h2 id="shop-picker-title">选择兑换商品</h2><p>可用积分：{{points(overview.available_points)}}</p></div><button class="shop-picker-close" aria-label="关闭" @click="shopPicker=false">×</button></header><p v-if="hasOpenRedemption" class="notice">已有兑换申请正在处理，完成或退回后可再次兑换。</p><p v-else-if="!servicePolicy?.redemption_enabled" class="empty-row">积分兑换暂未开放。</p><p v-else-if="!servicePolicy?.products?.length" class="empty-row">暂无可兑换商品。</p><div v-else class="shop-list-wrap"><table class="shop-list"><thead><tr><th>商品名称</th><th>所需积分</th><th>操作</th></tr></thead><tbody><tr v-for="product in servicePolicy.products" :key="product.id"><td><strong>{{product.name}}</strong></td><td>{{points(product.points)}}</td><td><button :disabled="!online || redeeming || hasOpenRedemption || shopChecking || overview.available_points<product.points" @click="chooseShopProduct(product)">{{overview.available_points<product.points?'积分不足':shopChecking?'正在确认…':'立即兑换'}}</button></td></tr></tbody></table></div><p v-if="servicePolicy?.redemption_enabled" class="shop-picker-note">{{servicePolicy.redemption_delivery}} · 预计处理时限 {{servicePolicy.redemption_hours}} 小时</p></section></div>
      <Workspace v-if="['tasks','wallet','notifications','account','help'].includes(tab)" :api="api" :section="tab" :reminders-enabled="remindersEnabled" @update:reminders-enabled="value=>{remindersEnabled=value;toggleReminders()}" @session="persistSession" @changed="sync(false)" />
      <div v-if="claimFlow" class="claim-overlay" @click.self="claimFlow.state!=='processing' && (claimFlow=null)">
        <section class="claim-dialog" :class="`claim-${claimFlow.state}`" role="dialog" aria-modal="true" aria-labelledby="claim-title" aria-live="polite">
          <button v-if="claimFlow.state!=='processing'" class="claim-close" aria-label="关闭接单结果" @click="claimFlow=null">×</button>
          <div class="claim-visual" :class="[`theme-${claimTheme}`, {complete:claimFlow.state==='success',failed:claimFlow.state==='error'}]" aria-hidden="true">
            <div class="claim-grid"></div><div class="claim-sweep"></div>
            <span class="claim-orbit orbit-one"></span><span class="claim-orbit orbit-two"></span><span class="claim-orbit orbit-three"></span>
            <span v-for="particle in 12" :key="particle" class="claim-particle" :class="`particle-${particle}`"></span>
            <svg class="claim-glyph" viewBox="0 0 180 180" fill="none">
              <template v-if="claimTheme==='network'">
                <path class="glyph-line" d="M90 90 45 54 29 103 67 137 126 135 151 88 127 45 90 90Zm-45-36 82-9m-98 58 112 23M67 137l60-92m24 43L67 137M29 103l98-58"/>
                <circle class="glyph-node node-main" cx="90" cy="90" r="17"/><circle class="glyph-node" cx="45" cy="54" r="7"/><circle class="glyph-node" cx="29" cy="103" r="6"/><circle class="glyph-node" cx="67" cy="137" r="7"/><circle class="glyph-node" cx="126" cy="135" r="6"/><circle class="glyph-node" cx="151" cy="88" r="7"/><circle class="glyph-node" cx="127" cy="45" r="6"/>
              </template>
              <template v-else-if="claimTheme==='game'">
                <circle class="glyph-ring" cx="90" cy="90" r="56"/><circle class="glyph-ring ring-dash" cx="90" cy="90" r="39"/><path class="glyph-line" d="M90 12v35m0 86v35M12 90h35m86 0h35M53 53l15 15m44 44 15 15m0-74-15 15m-44 44-15 15"/><path class="glyph-game" d="M72 81h36v24H72zM66 91h10m-5-5v10m35-5h.1m8-5h.1"/><circle class="glyph-node node-main" cx="90" cy="90" r="6"/>
              </template>
              <template v-else-if="claimTheme==='ai'">
                <path class="glyph-line" d="m46 54 38 25 48-28M46 54l7 65 31-40m48-28-11 70-44-42m44 42-52 22m0-22-31 27m94-27 19 22M53 119l73 2"/>
                <circle class="glyph-node node-main" cx="90" cy="91" r="12"/><circle class="glyph-node" cx="46" cy="54" r="8"/><circle class="glyph-node" cx="132" cy="51" r="8"/><circle class="glyph-node" cx="53" cy="119" r="7"/><circle class="glyph-node" cx="126" cy="121" r="9"/><circle class="glyph-node" cx="55" cy="148" r="6"/><circle class="glyph-node" cx="145" cy="143" r="6"/>
              </template>
              <template v-else-if="claimTheme==='data'">
                <path class="glyph-line" d="M43 136h94M52 118V89m25 29V58m26 60V75m25 43V41"/><path class="glyph-ring" d="M52 89c0-9 25-9 25 0v29c0 9-25 9-25 0zm25-31c0-9 26-9 26 0v60c0 9-26 9-26 0zm26 17c0-9 25-9 25 0v43c0 9-25 9-25 0zm25-34c0-9 25-9 25 0v77c0 9-25 9-25 0z"/><circle class="glyph-node node-main" cx="90" cy="35" r="8"/>
              </template>
              <template v-else-if="claimTheme==='visual'">
                <path class="glyph-line" d="m90 22 15 48 50-16-34 39 33 39-50-15-14 49-15-49-50 15 33-39-34-39 50 16 16-48Z"/><circle class="glyph-node node-main" cx="90" cy="91" r="19"/><circle class="glyph-ring ring-dash" cx="90" cy="91" r="62"/>
              </template>
              <template v-else>
                <path class="glyph-line" d="M43 105a48 48 0 0 1 94 0M56 106v29m68-29v29M57 133h66m-57 13h48"/><circle class="glyph-ring" cx="90" cy="84" r="24"/><circle class="glyph-node node-main" cx="90" cy="84" r="9"/>
              </template>
            </svg>
            <div class="claim-visual-caption"><span>{{claimThemeLabel}}</span><b>{{claimFlow.offer?.task_type || 'ORDER CONNECT'}}</b></div>
          </div>
          <span class="claim-kicker">{{claimFlow.offer?.task_type || '订单接入'}}</span>
          <h2 id="claim-title">{{claimFlow.state==='success'?'订单已接单':claimFlow.state==='error'?'接单未完成':'正在接入订单'}}</h2>
          <p class="claim-order">{{claimFlow.offer?.title || `已选择 ${claimFlow.count} 笔订单`}}<template v-if="claimFlow.task"> · 任务 #{{claimFlow.task.id}}</template></p>
          <ol class="claim-steps">
            <li v-for="(stage,index) in claimStages" :key="stage" :class="{done:claimFlow.state==='success'||index<claimFlow.step,current:claimFlow.state==='processing'&&index===claimFlow.step,failed:claimFlow.state==='error'&&index===claimFlow.step}">
              <span class="claim-step-mark">{{claimFlow.state==='success'||index<claimFlow.step?'✓':claimFlow.state==='error'&&index===claimFlow.step?'!':String(index+1).padStart(2,'0')}}</span><span>{{stage}}</span><i v-if="claimFlow.state==='processing'&&index===claimFlow.step" class="claim-pulse"></i>
            </li>
          </ol>
          <p v-if="claimFlow.state==='processing'" class="claim-live">正在与服务端确认订单状态</p>
          <p v-if="claimFlow.state==='error'" class="claim-error">{{claimFlow.error}}</p>
          <div v-if="claimFlow.state==='success'&&claimFlow.task" class="claim-progress">
            <div class="claim-progress-head"><div><span>订单 #{{claimFlow.task.pool_order_id || claimFlow.offer?.id}}</span><b>任务进行进度</b></div><strong>{{progress(claimFlow.task).toFixed(1)}}%</strong></div>
            <div class="claim-progress-track"><i :style="{width:progress(claimFlow.task)+'%'}"></i></div>
            <div class="claim-progress-foot"><span>{{hours(claimFlow.task.duration_seconds)}} · {{points(claimFlow.task.points)}}</span><span>{{remaining(claimFlow.task)}}</span></div>
          </div>
          <footer v-if="claimFlow.state!=='processing'" class="claim-actions"><button v-if="claimFlow.state==='success'" class="claim-secondary" @click="claimFlow=null">留在订单市场</button><button @click="claimFlow.state==='success'?viewClaimedTasks():claimFlow=null">{{claimFlow.state==='success'?'查看我的任务':'关闭'}}</button></footer>
        </section>
      </div>
    </main>
    </div>
  </div>
  <div v-else class="loading-screen"><p>{{message || '正在同步服务端数据…'}}</p><button :disabled="syncing" @click="sync()">{{syncing ? '同步中…' : '重试同步'}}</button><button @click="signOut">返回登录</button></div>
</template>

<style scoped>
.market-filters { display:flex; gap:12px; margin:20px 0; }
.market-filters button { background:#eef1f5; color:#334155; }
.market-filters button.selected { background:#e5f2ed; color:#126957; }
.market-table-wrap { margin-top:16px; max-height:640px; overflow:auto; border:1px solid #e3e8ee; border-radius:12px; }
.market-table { min-width:760px; }
.market-table th { position:sticky; top:0; z-index:1; background:#f5f8f6; white-space:nowrap; }
.market-table th, .market-table td { padding:13px 12px; }
.market-table tbody tr:last-child td { border-bottom:0; }
.market-table tbody tr:hover { background:#f6faf8; }
.market-table tbody tr.is-selected { background:#eaf7ef; }
.market-table .selection-column { width:52px; text-align:center; }
.market-table input[type="checkbox"] { width:16px; height:16px; margin:0; padding:0; accent-color:#168f5d; cursor:pointer; }
.market-table .order-title { font-weight:700; white-space:nowrap; }
.market-table .numeric { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
.market-table .reward-points { font-weight:700; color:#13754c; }
.market-table .action-column { width:120px; text-align:right; white-space:nowrap; }
.market-table .action-column button { padding:8px 14px; }
.shop-entry { display:flex; align-items:center; justify-content:space-between; gap:20px; }
.shop-entry h2 { margin:0 0 6px; }
.shop-entry p { margin:0; color:#74847d; }
.shop-entry .shop-notice { margin-top:10px; color:#536b60; white-space:pre-wrap; }
.shop-picker-overlay { position:fixed; inset:0; z-index:60; display:grid; place-items:center; padding:20px; background:rgba(20,38,32,.42); }
.shop-picker { width:min(760px,100%); max-height:min(80vh,720px); overflow:auto; padding:24px; border:1px solid #e1e9e4; border-radius:16px; background:white; box-shadow:0 24px 80px rgba(20,38,32,.2); }
.shop-picker>header { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; margin-bottom:20px; }
.shop-picker>header h2 { margin:0 0 6px; }
.shop-picker>header p { margin:0; color:#74847d; }
.shop-picker-close { width:38px; height:38px; padding:0; border-radius:50%; background:#f2f6f3; color:#36584b; font-size:24px; }
.shop-list-wrap { overflow-x:auto; border:1px solid #e2eae5; border-radius:10px; }
.shop-list { width:100%; border-collapse:collapse; text-align:left; }
.shop-list th,.shop-list td { padding:14px 16px; border-bottom:1px solid #e8eeea; white-space:nowrap; }
.shop-list th { background:#f5f8f6; color:#71847b; font-size:13px; }
.shop-list tr:last-child td { border-bottom:0; }
.shop-list td:first-child { min-width:240px; white-space:normal; }
.shop-list td:nth-child(2) { color:#126957; font-weight:650; }
.shop-picker-note { margin:16px 0 0; color:#74847d; }
.claim-overlay{position:fixed;inset:0;z-index:80;display:grid;place-items:center;padding:24px;background:rgba(8,22,20,.62);backdrop-filter:blur(9px);animation:claim-fade-in .2s ease-out}
.claim-dialog{position:relative;width:min(780px,100%);max-height:calc(100vh - 48px);overflow:auto;padding:30px 34px 28px;border:1px solid rgba(255,255,255,.75);border-radius:26px;background:linear-gradient(150deg,#fff 0%,#f7faf8 100%);box-shadow:0 32px 110px rgba(5,24,20,.38);text-align:center;animation:claim-card-in .38s cubic-bezier(.2,.8,.2,1)}
.claim-close{position:absolute;top:17px;right:17px;z-index:2;width:40px;height:40px;padding:0;border:1px solid rgba(255,255,255,.18);border-radius:50%;background:rgba(255,255,255,.12);color:#fff;font-size:24px;font-weight:400;backdrop-filter:blur(8px)}
.claim-visual{--claim-color:#42e1a3;--claim-bright:#b3ffe0;--claim-halo:rgba(27,201,139,.22);position:relative;isolation:isolate;width:100%;height:270px;margin:0 auto 22px;overflow:hidden;border:1px solid rgba(108,220,177,.16);border-radius:20px;background:radial-gradient(ellipse at 50% 48%,rgba(24,117,92,.3),transparent 36%),linear-gradient(135deg,#071b1b,#0b2928 55%,#071817);color:var(--claim-color);box-shadow:inset 0 0 55px rgba(0,0,0,.2)}
.claim-visual.theme-network{--claim-color:#38d9ef;--claim-bright:#b6f8ff;--claim-halo:rgba(25,177,220,.24);background:radial-gradient(ellipse at 50% 48%,rgba(10,113,148,.36),transparent 40%),linear-gradient(135deg,#061a25,#082b39 55%,#061923)}
.claim-visual.theme-game{--claim-color:#ffbd58;--claim-bright:#ffedba;--claim-halo:rgba(248,157,37,.25);background:radial-gradient(ellipse at 50% 48%,rgba(143,77,13,.4),transparent 40%),linear-gradient(135deg,#211407,#34200d 55%,#1b1108)}
.claim-visual.theme-ai{--claim-color:#b799ff;--claim-bright:#e0d5ff;--claim-halo:rgba(133,91,239,.3);background:radial-gradient(ellipse at 50% 48%,rgba(92,57,173,.38),transparent 40%),linear-gradient(135deg,#130f28,#211844 55%,#100e20)}
.claim-visual.theme-data{--claim-color:#83ed8b;--claim-bright:#d1ffd1;--claim-halo:rgba(64,207,92,.23);background:radial-gradient(ellipse at 50% 48%,rgba(35,120,60,.36),transparent 40%),linear-gradient(135deg,#0b1d17,#102c20 55%,#091913)}
.claim-visual.theme-visual{--claim-color:#ff8b85;--claim-bright:#ffd0a1;--claim-halo:rgba(240,97,106,.26);background:radial-gradient(ellipse at 50% 48%,rgba(157,55,76,.38),transparent 40%),linear-gradient(135deg,#25101a,#3a1726 55%,#1e1019)}
.claim-visual.theme-general{--claim-color:#59e1aa;--claim-bright:#c5ffe6}
.claim-grid{position:absolute;inset:0;z-index:0;pointer-events:none;background-image:linear-gradient(rgba(163,231,208,.055) 1px,transparent 1px),linear-gradient(90deg,rgba(163,231,208,.055) 1px,transparent 1px);background-size:34px 34px;mask-image:radial-gradient(ellipse at center,#000 10%,transparent 78%);opacity:.7}
.claim-sweep{position:absolute;top:50%;left:50%;z-index:0;width:390px;height:390px;transform:translate(-50%,-50%);border-radius:50%;background:conic-gradient(from 0deg,transparent 0 79%,var(--claim-halo) 92%,transparent 100%);mask-image:radial-gradient(circle,transparent 0 22%,#000 23% 72%,transparent 73%);animation:claim-sweep 5s linear infinite}
.claim-orbit{position:absolute;top:50%;left:50%;z-index:1;width:174px;height:174px;border:1px solid color-mix(in srgb,var(--claim-color),transparent 46%);border-radius:50%;transform:translate(-50%,-50%);box-shadow:0 0 25px var(--claim-halo),inset 0 0 24px var(--claim-halo);animation:claim-orbit 12s linear infinite}
.orbit-two{width:228px;height:228px;border-style:dashed;border-color:color-mix(in srgb,var(--claim-bright),transparent 52%);animation-duration:18s;animation-direction:reverse}.orbit-three{width:278px;height:210px;border-color:color-mix(in srgb,var(--claim-color),transparent 76%);transform:translate(-50%,-50%) rotate(-32deg);animation:claim-orbit-tilt 16s linear infinite}
.theme-network .claim-orbit{border-radius:45%}.theme-network .orbit-three{width:300px;height:140px}.theme-game .claim-orbit{border-width:2px}.theme-ai .claim-orbit{border-radius:42% 58% 61% 39% / 55% 42% 58% 45%}.theme-data .claim-orbit{border-radius:24px;transform:translate(-50%,-50%) rotate(45deg)}.theme-data .orbit-two{transform:translate(-50%,-50%) rotate(0)}.theme-visual .claim-orbit{border-radius:67% 33% 62% 38% / 38% 62% 38% 62%}
.claim-glyph{position:absolute;top:50%;left:50%;z-index:2;width:166px;height:166px;overflow:visible;transform:translate(-50%,-50%);filter:drop-shadow(0 0 13px var(--claim-halo));animation:claim-float 3s ease-in-out infinite}
.glyph-line,.glyph-ring{stroke:var(--claim-color);stroke-width:2;stroke-linecap:round;stroke-linejoin:round}.glyph-line{opacity:.76}.glyph-ring{fill:none;opacity:.7}.ring-dash{stroke-dasharray:5 7;transform-origin:90px 90px;animation:claim-orbit 14s linear infinite}.glyph-node{fill:var(--claim-color);filter:drop-shadow(0 0 7px var(--claim-color))}.node-main{fill:var(--claim-bright);stroke:var(--claim-color);stroke-width:3}.glyph-game{fill:rgba(255,189,88,.18);stroke:var(--claim-bright);stroke-width:3;stroke-linecap:round;stroke-linejoin:round}
.claim-particle{position:absolute;z-index:3;width:5px;height:5px;border-radius:50%;background:var(--claim-bright);box-shadow:0 0 12px 3px var(--claim-halo);animation:claim-pulse 1.9s ease-in-out infinite}.particle-1{top:18%;left:24%}.particle-2{top:25%;right:20%;animation-delay:.3s}.particle-3{top:68%;left:17%;animation-delay:.6s}.particle-4{right:14%;bottom:22%;animation-delay:.9s}.particle-5{top:12%;left:51%;animation-delay:1.2s}.particle-6{bottom:12%;left:42%;animation-delay:.2s}.particle-7{top:48%;left:8%;animation-delay:.8s}.particle-8{top:54%;right:9%;animation-delay:1.1s}.particle-9{top:19%;right:39%;animation-delay:.4s}.particle-10{bottom:18%;right:37%;animation-delay:1.4s}.particle-11{top:39%;left:29%;animation-delay:.7s}.particle-12{right:28%;bottom:37%;animation-delay:1s}
.claim-visual-caption{position:absolute;right:18px;bottom:15px;left:18px;z-index:4;display:flex;align-items:center;justify-content:space-between;gap:12px;color:rgba(222,245,236,.66);font-size:10px;letter-spacing:.13em;text-transform:uppercase}.claim-visual-caption b{max-width:55%;overflow:hidden;color:var(--claim-bright);font-size:12px;font-weight:650;letter-spacing:.03em;text-overflow:ellipsis;white-space:nowrap}
.claim-visual.complete{animation:claim-success .65s ease-out}.claim-visual.complete .claim-orbit{animation-duration:3s}.claim-visual.failed{--claim-color:#ff8275;--claim-bright:#ffd0c8;--claim-halo:rgba(235,87,76,.25)}.claim-visual.failed .claim-sweep{animation-duration:1.5s}
.claim-kicker{display:inline-flex;padding:6px 12px;border-radius:20px;background:#e8f3ed;color:#3e7560;font-size:12px;font-weight:700;letter-spacing:.04em}
.claim-dialog h2{margin:12px 0 5px;font-size:28px;letter-spacing:-.02em}.claim-order{margin:0;color:#7c8d84;font-size:14px;font-variant-numeric:tabular-nums}
.claim-steps{position:relative;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:26px 0 12px;padding:0;list-style:none;text-align:center}
.claim-steps:before{position:absolute;top:20px;right:10%;left:10%;height:2px;background:#e4ece7;content:""}
.claim-steps li{position:relative;display:flex;flex-direction:column;align-items:center;gap:9px;min-width:0;color:#92a099;font-size:12px;transition:color .25s}
.claim-step-mark{z-index:1;display:grid;place-items:center;flex:none;width:40px;height:40px;border:1px solid #e4ebe7;border-radius:50%;background:#fff;color:#9aa8a1;font-size:11px;font-weight:700;font-variant-numeric:tabular-nums;box-shadow:0 3px 12px rgba(18,44,32,.06)}
.claim-steps li.done{color:#28745c}.claim-steps li.done .claim-step-mark{border-color:#cce7d8;background:#eaf6ef;color:#187253;font-size:16px}.claim-steps li.current{color:#264a3d;font-weight:700}.claim-steps li.current .claim-step-mark{border-color:#a8d8c1;background:#eff9f3;color:#157151;box-shadow:0 0 0 5px rgba(62,175,124,.1)}.claim-steps li.failed{color:#a84f43}.claim-steps li.failed .claim-step-mark{border-color:#e8c8c2;background:#fff4f1;color:#b95648}
.claim-pulse{width:7px;height:7px;margin-top:-3px;border-radius:50%;background:#2b9b74;box-shadow:0 0 0 0 rgba(43,155,116,.35);animation:claim-ripple 1.2s infinite}
.claim-live{margin:12px 0 0;color:#71867a;font-size:13px}.claim-error{margin:14px 0;padding:12px 14px;border-radius:10px;background:#fff3f0;color:#ad4c40;font-size:13px;text-align:left;line-height:1.6}
.claim-progress{margin-top:21px;padding:18px 20px;border:1px solid #dcebe1;border-radius:14px;background:linear-gradient(120deg,#f0f8f3,#fbfdfb);text-align:left;animation:claim-fade-in .35s ease-out}.claim-progress-head,.claim-progress-foot{display:flex;align-items:center;justify-content:space-between;gap:12px}.claim-progress-head{color:#526b5e;font-size:13px}.claim-progress-head div{display:flex;align-items:center;gap:12px}.claim-progress-head b{color:#254c3b;font-size:15px}.claim-progress-head strong{color:#167456;font-size:21px;font-variant-numeric:tabular-nums}.claim-progress-track{height:12px;margin:13px 0 10px;overflow:hidden;border-radius:99px;background:#dfece4;box-shadow:inset 0 1px 3px rgba(25,68,47,.08)}.claim-progress-track i{position:relative;display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,#56cf9b,#167456);box-shadow:0 0 13px rgba(30,153,103,.35);transition:width .5s ease}.claim-progress-foot{color:#829189;font-size:12px;font-variant-numeric:tabular-nums}.claim-actions{display:flex;justify-content:center;gap:10px;margin-top:22px}.claim-actions button{min-width:150px;padding:12px 18px;border-radius:10px}.claim-actions .claim-secondary{border-color:#dce8e0;background:#fff;color:#4e6c5e}.claim-actions .claim-secondary:hover{background:#f2f7f4}
@keyframes claim-fade-in{from{opacity:0}to{opacity:1}}@keyframes claim-card-in{from{opacity:0;transform:translateY(16px) scale(.98)}to{opacity:1;transform:translateY(0) scale(1)}}@keyframes claim-orbit{to{transform:translate(-50%,-50%) rotate(360deg)}}@keyframes claim-orbit-tilt{to{transform:translate(-50%,-50%) rotate(328deg)}}@keyframes claim-sweep{to{transform:translate(-50%,-50%) rotate(360deg)}}@keyframes claim-float{50%{translate:0 -6px}}@keyframes claim-pulse{50%{transform:scale(.55);opacity:.45}}@keyframes claim-ripple{70%{box-shadow:0 0 0 8px rgba(43,155,116,0)}100%{box-shadow:0 0 0 0 rgba(43,155,116,0)}}@keyframes claim-success{50%{filter:brightness(1.25)}100%{filter:brightness(1)}}
@media(max-width:560px){.claim-overlay{padding:12px}.claim-dialog{padding:20px 16px 18px;border-radius:18px}.claim-visual{height:205px;margin-bottom:17px}.claim-orbit{width:130px;height:130px}.orbit-two{width:174px;height:174px}.orbit-three{width:216px;height:160px}.claim-glyph{width:132px;height:132px}.claim-dialog h2{font-size:23px}.claim-steps{gap:2px;margin-top:20px}.claim-steps li{font-size:10px}.claim-step-mark{width:34px;height:34px}.claim-steps:before{top:17px}.claim-actions button{min-width:0;flex:1}.claim-progress{padding:14px}.claim-progress-foot{font-size:10px}}
@media(prefers-reduced-motion:reduce){.claim-overlay,.claim-dialog,.claim-visual *,.claim-progress{animation:none!important;transition:none!important}}
@media(max-width:640px){.shop-entry{align-items:flex-start;flex-direction:column}.shop-picker{padding:18px}.shop-list th,.shop-list td{padding:12px}}
</style>
