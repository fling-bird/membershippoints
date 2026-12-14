<script setup>
import {computed, onMounted, ref, watch, toRaw} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {useMessage} from 'naive-ui'
import {request,mutate,fmt} from '../api'
import ReleaseUpload from '../components/ReleaseUpload.vue'
const uploading=ref(false),announcementPreview=ref(null)
const route=useRoute(),router=useRouter(),message=useMessage()
const kind=computed(()=>route.meta.serviceKind)
const titles={announcements:'公告管理',feedback:'问题处理',policy:'积分商城',releases:'客户端发布',overview:'运营待办与会员分析'}
const rows=ref([]),total=ref(0),page=ref(1),busy=ref(false),saving=ref(false),error=ref(''),form=ref(null),open=ref(false),detail=ref(null),reply=ref(''),status=ref('PROCESSING'),owner=ref(null),state=ref('ALL'),overview=ref(null)
let serial=0
const history=ref(null),historyPage=ref(1),historyTotal=ref(0),historyId=ref(null)
const products=ref([]),productOpen=ref(false),productSaving=ref(false),productForm=ref({})
const toggleSaving=ref(false)
async function loadProducts(){const data=await request('/admin/services/redemption-products');products.value=data.items}
function editProduct(row){productForm.value=row?structuredClone(toRaw(row)):{name:'',points:1,is_enabled:true,sort_order:products.value.length*10};productOpen.value=true}
async function saveProduct(){if(productSaving.value)return;productSaving.value=true;try{const data={name:productForm.value.name.trim(),points:productForm.value.points,is_enabled:productForm.value.is_enabled,sort_order:productForm.value.sort_order||0};await mutate(`/admin/services/redemption-products${productForm.value.id?'/'+productForm.value.id:''}`,data,productForm.value.id?'PUT':'POST');productOpen.value=false;await loadProducts();message.success('商品已保存')}catch(e){message.error(e.message)}finally{productSaving.value=false}}
async function downloadRelease(row){try{const result=await request(`/admin/services/releases/${row.id}/download`);window.location.assign(result.url)}catch(e){message.error(e.message)}}
watch(()=>form.value?.version,(value,previous)=>{if(kind.value==='releases' && open.value && value!==previous && form.value?.upload_token){form.value.download_url='';form.value.sha256='';form.value.upload_token=null}})
async function showHistory(id,p=1){try{const data=await request(`/admin/services/${kind.value}/${id}/history?page_no=${p}`);history.value=data.items;historyTotal.value=data.total;historyPage.value=p;historyId.value=id}catch(e){message.error(e.message)}}
const states={DRAFT:'草稿',PUBLISHED:'已发布',OFFLINE:'已下架',OPEN:'待处理',PROCESSING:'处理中',CLOSED:'已关闭',TEST:'测试版',STABLE:'正式版'}
async function load(){
 const id=++serial;busy.value=true;error.value=''
 try{const data=await request(`/admin/services/${kind.value}?page_no=${page.value}&state=${state.value}`);if(id!==serial)return
 if(kind.value==='policy'){form.value=data;await loadProducts()}
 else if(kind.value==='overview')overview.value=data
 else{rows.value=data.items;total.value=data.total}
 }catch(e){if(id===serial)error.value=e.message}finally{if(id===serial)busy.value=false}
}
function edit(row){
 announcementPreview.value=null
 uploading.value=false
 form.value=row?structuredClone(toRaw(row)):kind.value==='announcements'?{title:'',content:'',status:'DRAFT',pinned:false,starts_at:null,ends_at:null,revision:0}:{version:'',channel:'TEST',status:'DRAFT',download_url:'',sha256:'',notes:'',min_supported_version:'1.0.0',revision:0}
 if(kind.value==='announcements')for(const key of ['starts_at','ends_at'])form.value[key]=form.value[key]?new Date(form.value[key]+'Z').getTime():null
 open.value=true
}
async function save(){
 if(saving.value || uploading.value)return;saving.value=true
 try{const data={...form.value};if(kind.value==='announcements')for(const key of ['starts_at','ends_at'])data[key]=data[key]?new Date(data[key]).toISOString():null
 await mutate(`/admin/services/${kind.value}${kind.value==='policy'?'':data.id?'/'+data.id:''}`,data,kind.value==='policy'||data.id?'PUT':'POST');message.success('已保存');open.value=false;await load()
 }catch(e){message.error(e.message)}finally{saving.value=false}
}
async function toggleRedemptionEnabled(enabled){if(toggleSaving.value||!form.value)return;toggleSaving.value=true;try{const result=await mutate('/admin/services/policy/redemption-toggle',{enabled,revision:form.value.revision},'PUT');form.value.redemption_enabled=result.redemption_enabled;form.value.revision=result.revision;message.success(enabled?'积分兑换已开放':'积分兑换已关闭')}catch(e){message.error(e.message);await load()}finally{toggleSaving.value=false}}
async function inspect(row){try{detail.value=await request(`/admin/services/feedback/${row.id}`);reply.value='';status.value=detail.value.status==='CLOSED'?'CLOSED':'PROCESSING';owner.value=detail.value.assigned_to}catch(e){message.error(e.message)}}
async function handle(){if(saving.value)return;saving.value=true;try{await mutate(`/admin/services/feedback/${detail.value.id}/handle`,{content:reply.value,status:status.value,assigned_to:owner.value,revision:detail.value.revision});detail.value=null;await load();message.success('处理结果已通知会员')}catch(e){message.error(e.message)}finally{saving.value=false}}
const todos=computed(()=>[
 ['待审核兑换',overview.value?.pending_redemptions,'/redemptions'],['超时兑换',overview.value?.overdue_redemptions,'/redemptions'],['待入账任务',overview.value?.pending_tasks,'/operations?tab=exceptions'],['待处理反馈',overview.value?.open_feedback,'/feedback'],['未恢复告警',overview.value?.alerts,'/operations?tab=alerts']
].filter(x=>x[1]!=null))
watch(kind,()=>{announcementPreview.value=null;page.value=1;form.value=null;detail.value=null;open.value=false;load()});onMounted(load)
</script>
<template>
<div class="page">
 <div class="page-head"><div><div class="eyebrow">会员服务</div><h1>{{titles[kind]}}</h1><p>统一管理会员通知、服务处理和客户端交付。</p></div><n-space><n-button :loading="busy" @click="load">刷新</n-button><n-button v-if="['announcements','releases'].includes(kind)" type="primary" @click="edit()">{{kind==='announcements'?'新建公告':'新建版本'}}</n-button></n-space></div>
 <n-alert v-if="error" type="error">{{error}}</n-alert>
 <template v-if="kind==='overview' && overview">
  <div class="service-metrics"><n-card v-for="x in todos" :key="x[0]" :title="x[0]"><b>{{x[1]}}</b><n-button text type="primary" @click="router.push(x[2])">前往处理 →</n-button></n-card></div>
  <n-card v-if="overview.scheduler" title="任务服务运行状态"><n-table><thead><tr><th>服务</th><th>状态</th><th>最近成功扫描</th></tr></thead><tbody><tr v-for="(x,key) in overview.scheduler" :key="key"><td>{{key==='settlement'?'到期结算':'订单生成'}}</td><td><n-tag :type="x.healthy?'success':'error'">{{x.healthy?'正常':'尚未运行或已超时'}}</n-tag></td><td>{{fmt(x.last_success)}}</td></tr></tbody></n-table><p>状态根据数据库心跳判断。需要外部监控定期检查 /health/ready，即使调度全部停止也能发现问题。</p></n-card>
  <n-card v-if="overview.accounts!=null" title="会员使用分析（最近 7 天）" style="margin-top:20px"><div class="service-metrics"><div v-for="x in [['账号总数',overview.accounts],['发生登录的账号',overview.logged_in_7d],['有接单的账号',overview.claiming_7d],['从未接单',overview.never_claimed],['启用但无计时任务',overview.no_running_tasks],['再次接单平均间隔 / 小时',overview.return_interval_hours??'暂无样本']]" :key="x[0]"><p>{{x[0]}}</p><b>{{x[1]}}</b></div></div><p>再次接单间隔仅统计上一个领取任务到期后才领取下一单的样本，共 {{overview.return_samples}} 条；不把并行接单视为回访。</p></n-card>
  <n-card v-if="overview.supply" title="供单状态" style="margin-top:20px"><p>库存 {{overview.supply.available}} · 每小时领取 {{overview.supply.claimed_per_hour}} · 每小时生成 {{overview.supply.generated_per_hour}}</p><p>按最近一小时领取速度估算，库存可支持 {{overview.supply.coverage_hours??'暂无估算'}} 小时。建议补货阈值覆盖补货扫描间隔与高峰突发量，并保留至少一批补货余量。</p><n-button @click="router.push('/task-config')">调整补货配置</n-button></n-card>
 </template>
 <template v-else-if="kind==='policy' && form">
  <n-card title="商城设置"><n-form label-placement="top" style="max-width:780px"><n-form-item label="开放积分兑换"><n-switch :value="form.redemption_enabled" :loading="toggleSaving" :disabled="toggleSaving || saving" @update:value="toggleRedemptionEnabled"/><template #feedback>开关变更后立即生效，无需点击保存。关闭后客户端不能提交商城兑换申请。</template></n-form-item><n-form-item label="预计处理时限 / 小时"><n-input-number v-model:value="form.redemption_hours" :min="1" :max="720"/></n-form-item><n-form-item label="兑换须知"><n-input v-model:value="form.redemption_delivery" type="textarea" placeholder="填写会员兑换前需要了解的内容"/></n-form-item><n-button type="primary" :loading="saving" :disabled="toggleSaving" @click="save">保存商城设置</n-button></n-form></n-card>
  <n-card title="商城商品" style="margin-top:20px"><template #header-extra><n-button type="primary" @click="editProduct()">添加商品</n-button></template>
   <n-table><thead><tr><th>商品名称</th><th>所需积分</th><th>排序</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="item in products" :key="item.id"><td><b>{{item.name}}</b></td><td>{{item.points.toLocaleString()}}</td><td>{{item.sort_order}}</td><td>{{item.is_enabled?'上架':'下架'}}</td><td><n-button @click="editProduct(item)">编辑</n-button></td></tr></tbody></n-table><n-empty v-if="!products.length" description="还没有商品，请添加后再开放兑换。" style="padding:24px"/>
  </n-card>
 </template>
 <template v-else-if="['announcements','feedback','releases'].includes(kind)">
 <n-select v-if="kind==='feedback'" v-model:value="state" :options="['ALL','OPEN','PROCESSING','CLOSED'].map(value=>({value,label:states[value]||'全部'}))" style="width:180px;margin-bottom:16px" @update:value="page=1;load()"/>
 <n-table><thead><tr><th>编号</th><th>{{kind==='announcements'?'标题':kind==='feedback'?'会员 / 问题':'版本 / 渠道'}}</th><th>状态</th><th>{{kind==='announcements'?'有效时间':'时间'}}</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id" :class="{'announcement-row':kind==='announcements'}" @click="kind==='announcements' && (announcementPreview=row)"><td>#{{row.id}}</td><td><n-button v-if="kind==='announcements'" text @click.stop="announcementPreview=row">{{row.title}}</n-button><template v-else>{{kind==='feedback'?`${row.username} · ${row.subject}`:`${row.version} · ${states[row.channel]}`}}</template><n-tag v-if="row.pinned" size="small">置顶</n-tag></td><td>{{states[row.status]}}<span v-if="kind==='announcements' && row.status==='PUBLISHED'"> · {{row.ends_at && new Date(row.ends_at+'Z')<=new Date()?'已到期':row.starts_at && new Date(row.starts_at+'Z')>new Date()?'待生效':'生效中'}}</span></td><td>{{kind==='announcements'?`${fmt(row.starts_at)} ～ ${fmt(row.ends_at)}`:fmt(row.updated_at||row.created_at)}}</td><td><n-button @click.stop="kind==='feedback'?inspect(row):edit(row)">{{kind==='feedback'?'查看处理':'编辑 / 发布'}}</n-button> <n-button v-if="kind!=='feedback'" @click.stop="showHistory(row.id)">变更记录</n-button><n-button v-if="kind==='releases'" @click.stop="downloadRelease(row)">下载安装包</n-button></td></tr></tbody></n-table>
 <n-empty v-if="!rows.length&&!busy" description="暂无记录" style="padding:30px"/><n-pagination v-model:page="page" :item-count="total" :page-size="20" @update:page="load" style="margin-top:20px"/>
 </template>
 <n-modal v-model:show="productOpen" preset="card" :title="productForm.id?'编辑商品':'添加商品'" style="width:min(600px,94vw)"><n-form label-placement="top"><n-form-item label="商品名称"><n-input v-model:value="productForm.name" :maxlength="150" placeholder="例如：积分兑换礼品"/></n-form-item><n-form-item label="所需积分"><n-input-number v-model:value="productForm.points" :min="1" :max="2000000000"/></n-form-item><n-form-item label="上架状态"><n-switch v-model:value="productForm.is_enabled"/></n-form-item><n-form-item label="排序（数字越小越靠前）"><n-input-number v-model:value="productForm.sort_order" :min="0" :max="100000"/></n-form-item><n-button type="primary" :loading="productSaving" :disabled="!productForm.name?.trim() || !productForm.points" @click="saveProduct">保存商品</n-button></n-form></n-modal>
 <n-modal :show="!!history" @update:show="history=null" preset="card" title="变更记录" style="width:min(760px,94vw)"><article v-for="x in history||[]" :key="x.id" class="reply"><b>{{fmt(x.created_at)}} · 操作人 #{{x.actor_id}}</b><p>{{(x.details.after||x.details).title||(x.details.after||x.details).version}} · {{states[(x.details.after||x.details).status]}}</p><p class="multiline">{{(x.details.after||x.details).content||(x.details.after||x.details).notes}}</p></article><n-pagination :page="historyPage" :item-count="historyTotal" :page-size="20" @update:page="p=>showHistory(historyId,p)"/></n-modal>
 <n-modal :show="!!announcementPreview" @update:show="value=>{if(!value)announcementPreview=null}" preset="card" title="公告详情" style="width:min(760px,94vw)"><template v-if="announcementPreview"><h2>{{announcementPreview.title}}</h2><p>{{states[announcementPreview.status]}}{{announcementPreview.pinned?' · 置顶':''}}</p><p>生效时间：{{announcementPreview.starts_at?fmt(announcementPreview.starts_at):'发布后立即生效'}} · 结束时间：{{announcementPreview.ends_at?fmt(announcementPreview.ends_at):'长期有效'}}</p><div class="announcement-content">{{announcementPreview.content}}</div><n-button type="primary" @click="edit(announcementPreview)">编辑公告</n-button></template></n-modal>
 <n-modal v-model:show="open" :closable="!uploading && !saving" :mask-closable="!uploading && !saving" :close-on-esc="!uploading && !saving" preset="card" :title="kind==='announcements'?'编辑公告':'客户端版本'" style="width:min(760px,94vw)">
 <n-form v-if="form" label-placement="top">
 <template v-if="kind==='announcements'"><n-form-item label="标题"><n-input v-model:value="form.title" :maxlength="200"/></n-form-item><n-form-item label="正文"><n-input v-model:value="form.content" type="textarea" :autosize="{minRows:6,maxRows:14}" :maxlength="20000"/></n-form-item><n-form-item label="首页置顶"><n-switch v-model:value="form.pinned"/></n-form-item><n-form-item label="开始时间（不填即发布后生效，按当前设备时区输入）"><n-date-picker v-model:value="form.starts_at" type="datetime" clearable/></n-form-item><n-form-item label="结束时间（不填长期有效）"><n-date-picker v-model:value="form.ends_at" type="datetime" clearable/></n-form-item></template>
 <template v-else><n-form-item label="版本号"><n-input v-model:value="form.version" :disabled="!!form.id || uploading" placeholder="1.1.0"/></n-form-item><n-form-item label="发布渠道"><n-select v-model:value="form.channel" :options="[{value:'TEST',label:'测试版（不推送会员）'},{value:'STABLE',label:'正式版'}]"/></n-form-item><n-form-item label="安装包"><ReleaseUpload :version="form.version" :locked="form.artifact_locked" :disabled="saving" @busy="value=>uploading=value" @uploaded="value=>{form.download_url=value.download_url;form.sha256=value.sha256;form.upload_token=value.upload_token}" /></n-form-item><n-form-item label="安装包地址（上传后自动填写）"><n-input :value="form.download_url" readonly placeholder="请选择安装包上传"/></n-form-item><n-form-item label="SHA-256（自动计算）"><n-input :value="form.sha256" readonly placeholder="上传后自动填写"/></n-form-item><n-form-item label="最低兼容客户端版本"><n-input v-model:value="form.min_supported_version"/></n-form-item><n-form-item label="更新说明"><n-input v-model:value="form.notes" :disabled="form.artifact_locked" type="textarea"/></n-form-item><n-alert>先完成安装、登录、升级与设备绑定验证，再发布正式版。已发布的安装包内容不可覆盖；发现问题可下架，客户端会继续使用现有版本。</n-alert></template>
 <n-form-item label="状态"><n-select v-model:value="form.status" :options="['DRAFT','PUBLISHED','OFFLINE'].map(value=>({value,label:states[value]}))"/></n-form-item><n-button type="primary" :loading="saving" :disabled="uploading || (kind==='releases' && (!form.download_url || !form.sha256))" @click="save">保存</n-button>
 </n-form></n-modal>
 <n-modal :show="!!detail" @update:show="detail=null" preset="card" title="问题处理" style="width:min(760px,94vw)"><template v-if="detail"><h3>{{detail.subject}}</h3><p class="multiline">{{detail.content}}</p><p>关联任务 {{detail.task_id||'无'}} · 关联兑换 {{detail.redemption_id||'无'}} · 当前负责人 {{detail.assigned_to||'未分配'}}</p><article v-for="x in detail.replies" :key="x.id" class="reply"><b>{{x.actor_type==='ADMIN'?'客服':'会员'}} · {{fmt(x.created_at)}}</b><p class="multiline">{{x.content}}</p></article><n-form label-placement="top"><n-form-item label="回复与处理说明（会员可见）"><n-input v-model:value="reply" type="textarea"/></n-form-item><n-form-item label="负责人管理员编号（留空由我处理）"><n-input-number v-model:value="owner" :min="1"/></n-form-item><n-form-item label="处理状态"><n-select v-model:value="status" :options="['OPEN','PROCESSING','CLOSED'].map(value=>({value,label:states[value]}))"/></n-form-item><n-button :disabled="reply.trim().length<2" :loading="saving" type="primary" @click="handle">提交处理结果</n-button></n-form></template></n-modal>
</div>
</template>
<style scoped>.announcement-row{cursor:pointer}.announcement-row:hover{background:#faf8f4}.announcement-content{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;margin:24px 0;max-height:55vh;overflow:auto}.service-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:18px;margin-bottom:20px}.service-metrics b{font-size:28px;display:block;margin-bottom:12px}.multiline{white-space:pre-wrap;overflow-wrap:anywhere}.reply{padding:12px;border-bottom:1px solid #eee}.n-table{font-size:13px}.n-table td{overflow-wrap:anywhere}</style>
