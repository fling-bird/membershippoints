<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { NButton, NTag, useDialog, useMessage } from 'naive-ui'
import { useRouter } from 'vue-router'
import ActionModal from '../components/ActionModal.vue'
import { me, signOut } from '../auth'
import { fmt, request } from '../api'
import Icon from '../components/Icon.vue'

const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const loading = ref(false)
const admins = ref([])
const roles = ref([])
const businessLines = ref([])
const leaderOptions = computed(() => {
  const leaders = businessLines.value.find(x => x.id === form.business_line_id)?.leaders || []
  const path = node => {
    const parent = leaders.find(x => x.id === node.parent_id)
    return parent ? path(parent) + ' / ' + node.name : node.name
  }
  return leaders.map(x => ({ value: x.id, label: path(x) }))
})
const form = reactive({ show: false, id: null, error: '', username: '', password: '', role_code: 'OPERATOR', business_line_id: null, business_leader_id: null, loading: false })

const valid = computed(() => /^\S{3,64}$/.test(form.username.trim()) && !!form.role_code && (form.id && !form.password || form.password.length >= 10 && form.password.length <= 128))
function openForm(row = null) {
  Object.assign(form, { show: true, id: row?.id ?? null, username: row?.username ?? '', password: '', role_code: row?.role ?? 'OPERATOR', business_line_id: row?.business_line_id ?? null, business_leader_id: row?.business_leader_id ?? null, error: '' })
}
const roleHint = {
  SUPER_ADMIN: '全部权限',
  OPERATOR: '会员、账号、任务、公告与反馈；不能调整积分或查看密码'
  ,RULE_ADMIN: '订单规则、会员服务设置、客户端发布',
  FINANCE: '兑换审核、流水，可调整积分',
  AUDITOR: '只读查看与审计',
  REDEMPTION_REVIEWER: '批准或退回申请，不能登记交付完成',
  REDEMPTION_DELIVERY: '登记已批准申请的交付完成，不能审核或调整积分',
}

const columns = [
  {
    title: '登录名',
    key: 'username',
    render: row => h('div', { style: 'display:flex; align-items:center; gap:10px' }, [
      h('span', { class: 'avatar' }, row.username.slice(0, 1).toUpperCase()),
      h('div', [h('span', { class: 'cell-main' }, row.username), row.id === me.value?.id ? h('span', { class: 'cell-sub' }, '当前登录') : null]),
    ]),
  },
  { title: '角色', key: 'role_name', render: row => h('div', [h('span', row.role_name), h('span', { class: 'cell-sub' }, roleHint[row.role] || '')]) },
  { title: '业务线 / 负责人', key: 'business', render: row => [row.business_line_name, row.business_leader_name].filter(Boolean).join(' / ') || '—' },
  { title: '状态', key: 'is_active', width: 100, render: row => h(NTag, { size: 'small', bordered: false, type: row.is_active ? 'success' : 'default' }, { default: () => row.is_active ? '启用' : '停用' }) },
  { title: '创建时间', key: 'created_at', width: 180, render: row => h('span', { class: 'muted' }, fmt(row.created_at)) },
  {
    title: '',
    key: 'actions',
    width: 160,
    align: 'right',
    render: row => h('div', { style: 'display:flex;justify-content:flex-end;gap:8px' }, [
      h(NButton, { size: 'small', quaternary: true, type: 'primary', onClick: () => openForm(row) }, { default: () => '编辑' }),
      row.id !== me.value?.id ? h(NButton, { size: 'small', quaternary: true, type: row.is_active ? 'error' : 'primary', onClick: () => toggle(row) }, { default: () => row.is_active ? '停用' : '启用' }) : null,
    ]),
  },
]

async function load() {
  loading.value = true
  try {
    const [a, r, b] = await Promise.all([request('/admin/admins'), request('/admin/roles'), request('/admin/business-lines')])
    businessLines.value = b.items
    admins.value = a.items
    roles.value = r.items
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}

async function saveUser() {
  if (!valid.value || form.loading) return
  form.loading = true
  form.error = ''
  try {
    const body = { username: form.username.trim(), role_code: form.role_code, business_line_id: form.business_line_id, business_leader_id: form.business_leader_id }
    if (form.password) body.password = form.password
    await request(form.id ? `/admin/admins/${form.id}` : '/admin/admins', { method: form.id ? 'PATCH' : 'POST', body: JSON.stringify(body) })
    message.success(form.id ? '用户已更新，请使用新信息重新登录' : '用户已创建')
    form.show = false
    if (form.id === me.value?.id) { signOut(); await router.push('/login'); return }
    await load()
  } catch (error) { form.error = error.message }
  finally { form.loading = false }
}

function toggle(row) {
  dialog.warning({
    title: row.is_active ? '停用用户' : '启用用户',
    content: row.is_active ? `停用后 ${row.username} 的现有登录会话将失效。` : `确认启用 ${row.username}？`,
    positiveText: '确认',
    negativeText: '取消',
    async onPositiveClick() {
      try {
        await request(`/admin/admins/${row.id}/status`, { method: 'PATCH', body: JSON.stringify({ is_active: !row.is_active }) })
        message.success(row.is_active ? '用户已停用' : '用户已启用')
        await load()
      } catch (error) {
        message.error(error.message)
        return false
      }
    },
  })
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <div class="eyebrow">系统</div>
        <h1>用户管理</h1>
        <p>管理后台登录用户、角色与启停状态，变更会记录审计日志。</p>
      </div>
      <n-button type="primary" @click="openForm()">
        <template #icon><Icon name="plus" :size="16" /></template>
        新增用户
      </n-button>
    </div>
    <div class="table-card solo">
      <n-data-table :columns="columns" :data="admins" :loading="loading" :row-key="row => row.id" :bordered="false" />
    </div>

    <ActionModal :show="form.show" :title="form.id ? '编辑用户' : '新增用户'" :confirm-text="form.id ? '保存修改' : '创建用户'" :busy="form.loading" :disabled="!valid" :error="form.error" @cancel="form.show = false" @confirm="saveUser">
      <n-form label-placement="top" :disabled="form.loading">
        <n-form-item label="登录名" required feedback="3 至 64 个字符，不含空格"><n-input v-model:value="form.username" :maxlength="64" placeholder="例如 finance01" /></n-form-item>
        <n-form-item :label="form.id ? '新密码（留空不修改）' : '初始密码'" :required="!form.id"><n-input v-model:value="form.password" type="password" show-password-on="click" autocomplete="new-password" :maxlength="128" placeholder="10 至 128 位" /></n-form-item>
        <n-form-item label="角色" required>
          <n-select v-model:value="form.role_code" :disabled="form.id === me?.id" :options="roles.map(item => ({ label: item.name, value: item.code }))" />
        </n-form-item>
        <n-form-item label="业务线（选填）"><n-select v-model:value="form.business_line_id" clearable filterable :options="businessLines.map(x => ({ value: x.id, label: x.name }))" placeholder="请选择业务线" @update:value="form.business_leader_id = null" /></n-form-item>
        <n-form-item label="负责人（选填）"><n-select v-model:value="form.business_leader_id" clearable filterable :disabled="!form.business_line_id" :options="leaderOptions" placeholder="请选择负责人" /></n-form-item>
        <p class="field-hint">{{ roleHint[form.role_code] }}</p>
        <n-alert v-if="form.id" type="info" :show-icon="false">保存后该用户需重新登录。当前登录用户不能修改自己的角色或停用自己。</n-alert>
      </n-form>
    </ActionModal>
  </div>
</template>

<style scoped>
:deep(.avatar) {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--gold-soft);
  color: #6b4e17;
  font-weight: 600;
  font-size: 13px;
}
</style>
