<script setup>
import { computed, h, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can, me, signOut } from '../auth'
import { qs, request } from '../api'
import Icon from '../components/Icon.vue'

const route = useRoute()
const router = useRouter()
const pending = ref({ redemptions: 0, alerts: 0 })
let timer

const groups = computed(() => [
  {
    label: '概览',
    items: [{ key: 'dashboard', label: '数据看板', path: '/', icon: 'dashboard', permission: 'dashboard:read' }],
  },
  {
    label: '会员运营',
    items: [
      { key: 'service-overview', label: '运营待办', path: '/service-overview', icon: 'dashboard', permission: 'dashboard:read' },
      { key: 'customers', label: '会员档案', path: '/customers', icon: 'users', permission: 'customer:read' },
      { key: 'accounts', label: '会员账号', path: '/accounts', icon: 'account', permission: 'account:read' },
      { key: 'machine-applications', label: '开通申请', path: '/machine-applications', icon: 'calendar', permission: 'machine:write' },
      { key: 'faqs', label: '常见问题', path: '/faqs', icon: 'calendar', permission: 'announcement:write' },
      { key: 'announcements', label: '公告管理', path: '/announcements', icon: 'calendar', permission: 'announcement:write' },
      { key: 'feedback', label: '问题处理', path: '/feedback', icon: 'users', permission: 'feedback:write' },
    ],
  },
  {
    label: '任务管理',
    items: [
      { key: 'operations', label:'保障中心', path:'/operations', icon:'shield', permission:'dashboard:read', badge:'alerts' },
      { key: 'pool', label: '任务看板', path: '/pool', icon: 'layers', permission: 'task:read' },
      { key: 'task-config', label: '任务配置', path: '/task-config', icon: 'layers', permission: 'task:read' },
      { key: 'tasks', label: '任务管理', path: '/tasks', icon: 'calendar', permission: 'task:read' },
    ],
  },
  {
    label: '积分管理',
    items: [
      { key: 'service-policy', label: '积分商城', path: '/service-policy', icon: 'gift', permission: 'service:write' },
      { key: 'redemptions', label: '兑换审核', path: '/redemptions', icon: 'gift', permission: 'redemption:read', badge: 'redemptions' },
      { key: 'adjustments', label: '积分调整', path: '/adjustments', icon: 'sliders', permission: 'adjustment:read' },
      { key: 'ledger', label: '积分流水', path: '/ledger', icon: 'receipt', permission: 'ledger:read' },
      { key: 'membership', label: '签到与续费', path: '/membership', icon: 'calendar', permission: 'rule:read' },
    ],
  },
  {
    label: '业务管理',
    items: [{ key: 'business-lines', label: '业务线管理', path: '/business-lines', icon: 'users', permission: 'admin:write' }],
  },
  {
    label: '系统',
    items: [
      {key:'releases',label:'客户端发布',path:'/releases',icon:'layers',permission:'release:write'},
      { key: 'admins', label: '用户管理', path: '/admins', icon: 'shield', permission: 'admin:write' },
      { key: 'audit', label: '审计日志', path: '/audit', icon: 'history', permission: 'audit:read' },
    ],
  },
].map(group => ({ ...group, items: group.items.filter(item => can(item.permission)) })).filter(group => group.items.length))

const flatItems = computed(() => groups.value.flatMap(group => group.items))

const menuOptions = computed(() => groups.value.map(group => ({
  type: 'group',
  label: group.label,
  key: group.label,
  children: group.items.map(item => ({
    key: item.key,
    icon: () => h(Icon, { name: item.icon, size: 17 }),
    label: () => h('span', { class: 'menu-label' }, [
      item.label,
      item.badge && pending.value[item.badge] ? h('i', { class: 'menu-badge' }, pending.value[item.badge]) : null,
    ]),
  })),
})))

const activeKey = computed(() => route.meta.menu || route.name || 'dashboard')
const currentGroup = computed(() => groups.value.find(group => group.items.some(item => item.key === activeKey.value))?.label || '运营台')

function onSelect(key) {
  const item = flatItems.value.find(entry => entry.key === key)
  if (item) router.push(item.path)
}

function logout() {
  signOut()
  router.push('/login')
}

async function loadPending() {
  const next = { redemptions: 0, alerts: 0 }
  try {
    if(can('task:read'))next.alerts=(await request('/admin/operations/alerts?state=OPEN')).total || 0
    if (can('redemption:read')) {
      next.redemptions = (await request(`/admin/points/redemptions${qs({ status: 'SUBMITTED', page_size: 1 })}`)).total || 0
    }
  } catch {
    return
  }
  pending.value = next
}

watch(() => route.fullPath, loadPending)
onMounted(() => {
  loadPending()
  timer = setInterval(loadPending, 60_000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <n-layout has-sider class="shell">
    <n-layout-sider inverted :width="232" :native-scrollbar="false" content-style="padding: 22px 12px 18px; display:flex; flex-direction:column; min-height:100vh;">
      <div class="brand">
        <div class="brand-mark">积</div>
        <div>
          <strong>会员积分</strong>
          <small>OPERATIONS CONSOLE</small>
        </div>
      </div>
      <n-menu
        inverted
        :value="activeKey"
        :options="menuOptions"
        :root-indent="14"
        :indent="14"
        @update:value="onSelect"
      />
      <div class="sider-foot">
        <div class="me">
          <span class="avatar">{{ (me?.username || '?').slice(0, 1).toUpperCase() }}</span>
          <div>
            <strong>{{ me?.username }}</strong>
            <small>{{ me?.role_name || me?.role }}</small>
          </div>
        </div>
        <n-button quaternary circle size="small" class="logout" title="退出登录" @click="logout">
          <template #icon><Icon name="logout" :size="16" /></template>
        </n-button>
      </div>
    </n-layout-sider>
    <n-layout :native-scrollbar="false">
      <n-layout-header class="topbar">
        <n-breadcrumb>
          <n-breadcrumb-item>{{ currentGroup }}</n-breadcrumb-item>
          <n-breadcrumb-item>{{ route.meta.title || '数据看板' }}</n-breadcrumb-item>
        </n-breadcrumb>
        <div class="alerts">
          <button v-if="pending.redemptions" class="alert-pill" @click="router.push('/redemptions')">
            <Icon name="gift" :size="14" /> 待审核兑换 <b>{{ pending.redemptions }}</b>
          </button>
        </div>
      </n-layout-header>
      <n-layout-content content-style="padding: 30px 36px 56px;">
        <router-view v-slot="{ Component }">
          <component :is="Component" :key="route.fullPath" />
        </router-view>
      </n-layout-content>
    </n-layout>
  </n-layout>
</template>

<style scoped>
.shell { height: 100vh; }
.brand {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 2px 10px 26px;
}
.brand strong {
  display: block;
  color: #f8fafc;
  font-family: var(--serif);
  font-size: 17px;
  letter-spacing: 0.04em;
}
.brand small {
  color: #6f7b94;
  font-size: 10px;
  letter-spacing: 0.16em;
}
.sider-foot {
  margin-top: auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 10px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
}
.me { display: flex; gap: 10px; align-items: center; }
.me strong { display: block; color: #e8ecf4; font-size: 13px; }
.me small { color: #7f8aa3; font-size: 12px; }
.avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: rgba(183, 134, 47, 0.2);
  color: #f3d9a4;
  font-weight: 600;
}
.logout { color: #9aa5bb; }
.topbar {
  position: sticky;
  top: 0;
  z-index: 10;
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 36px;
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(8px);
}
.alerts { display: flex; gap: 8px; }
.alert-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid #ead9b5;
  background: var(--gold-soft);
  color: #6b4e17;
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 12px;
  cursor: pointer;
  font-family: inherit;
}
.alert-pill b { font-family: var(--mono); }
:deep(.menu-label) { display: inline-flex; align-items: center; gap: 8px; }
:deep(.menu-badge) {
  font-style: normal;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--gold);
  color: #fff;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
  font-family: var(--mono);
}
</style>
