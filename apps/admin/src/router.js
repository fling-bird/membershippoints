import { createRouter, createWebHistory } from 'vue-router'
import { can, ensureMe, isAuthed, signOut, navigationError } from './auth'

const routes = [
  { path: '/login', name: 'login', component: () => import('./views/Login.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('./layouts/AdminLayout.vue'),
    children: [
      { path: '', name: 'dashboard', component: () => import('./views/Dashboard.vue'), meta: { title: '数据看板', permission: 'dashboard:read' } },
      { path: 'machine-applications', name:'machine-applications', component:()=>import('./views/MachineApplications.vue'), meta:{title:'开通申请',permission:'machine:write'} },
      { path: 'faqs', name:'faqs', component:()=>import('./views/FAQs.vue'), meta:{title:'常见问题',permission:'announcement:write'} },
      { path: 'announcements', name:'announcements', component:()=>import('./views/MemberServices.vue'), meta:{title:'公告管理',serviceKind:'announcements',permission:'announcement:write'} },
      { path: 'feedback', name:'feedback', component:()=>import('./views/MemberServices.vue'), meta:{title:'问题处理',serviceKind:'feedback',permission:'feedback:write'} },
      { path: 'service-policy', name:'service-policy', component:()=>import('./views/MemberServices.vue'), meta:{title:'积分商城',serviceKind:'policy',permission:'service:write'} },
      { path: 'releases', name:'releases', component:()=>import('./views/MemberServices.vue'), meta:{title:'客户端发布',serviceKind:'releases',permission:'release:write'} },
      { path: 'service-overview', name:'service-overview', component:()=>import('./views/MemberServices.vue'), meta:{title:'运营待办',serviceKind:'overview',permission:'dashboard:read'} },
      { path: 'customers', name: 'customers', component: () => import('./views/Customers.vue'), meta: { title: '会员档案', permission: 'customer:read' } },
      { path: 'customers/:id', name: 'customer-detail', component: () => import('./views/CustomerDetail.vue'), meta: { title: '会员详情', menu: 'customers', permission: 'customer:read' } },
      { path: 'accounts', name: 'accounts', component: () => import('./views/Accounts.vue'), meta: { title: '会员账号', permission: 'account:read' } },
      { path: 'tasks', name: 'tasks', component: () => import('./views/Tasks.vue'), meta: { title: '任务管理', permission: 'task:read' } },
      { path: 'operations', name:'operations', component:()=>import('./views/Operations.vue'), meta:{title:'保障中心',permission:'dashboard:read'} },
      { path: 'pool', name: 'pool', component: () => import('./views/TaskPool.vue'), meta: { title: '任务看板', permission: 'task:read' } },
      { path: 'task-config', name: 'task-config', component: () => import('./views/TaskConfig.vue'), meta: { title: '任务配置', permission: 'task:read' } },
      { path: 'plans', redirect: '/task-config' },
      { path: 'redemptions', name: 'redemptions', component: () => import('./views/Redemptions.vue'), meta: { title: '兑换审核', permission: 'redemption:read' } },
      { path: 'membership', name: 'membership', component: () => import('./views/Membership.vue'), meta: { title: '签到与续费', permission: 'rule:read' } },
      { path: 'adjustments', name: 'adjustments', component: () => import('./views/Adjustments.vue'), meta: { title: '积分调整', permission: 'adjustment:read' } },
      { path: 'ledger', name: 'ledger', component: () => import('./views/Ledger.vue'), meta: { title: '积分流水', permission: 'ledger:read' } },
      { path: 'business-lines', name: 'business-lines', component: () => import('./views/BusinessLines.vue'), meta: { title: '业务线管理', permission: 'admin:write' } },
      { path: 'admins', name: 'admins', component: () => import('./views/Admins.vue'), meta: { title: '用户管理', permission: 'admin:write' } },
      { path: 'audit', name: 'audit', component: () => import('./views/AuditLogs.vue'), meta: { title: '审计日志', permission: 'audit:read' } },
    ],
  },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (to.meta.public) {
    if (isAuthed.value && to.name === 'login') return { name: 'dashboard' }
    return true
  }
  if (!isAuthed.value) return { name: 'login', query: { redirect: to.fullPath } }
  try {
    await ensureMe()
  } catch (error) {
    if ([401, 403].includes(error.status) || !isAuthed.value) {
      signOut()
      return { name: 'login' }
    }
    navigationError.value = { message: '暂时无法验证登录权限，请检查网络后重试。', path: to.fullPath }
    return false
  }
  navigationError.value = null
  if (to.meta.permission && !can(to.meta.permission)) {
    return { name: 'dashboard' }
  }
  return true
})

export default router
