<script setup>
import { computed, h, onMounted, reactive, ref } from 'vue'
import { NButton, useDialog, useMessage } from 'naive-ui'
import ActionModal from '../components/ActionModal.vue'
import { request } from '../api'

const message = useMessage(), dialog = useDialog()
const items = ref([]), loading = ref(false), error = ref(''), selectedId = ref(null)
const selected = computed(() => items.value.find(x => x.id === selectedId.value))
const form = reactive({ show: false, kind: '', name: '', leader_name: '', lineId: null, node: null, busy: false, error: '' })
const titles = { create: '新增业务线', rename: '编辑业务线', add: '添加下级负责人', edit: '编辑负责人' }
const valid = computed(() => !!form.name.trim() && (form.kind !== 'create' || !!form.leader_name.trim()))
const tree = computed(() => {
  const build = parent => (selected.value?.leaders || []).filter(x => x.parent_id === parent).map(x => {
    const children = build(x.id)
    return children.length ? { ...x, children } : x
  })
  return build(null)
})
function open(kind, line = null, node = null) {
  Object.assign(form, { show: true, kind, lineId: line?.id, node, name: kind === 'rename' ? line.name : kind === 'edit' ? node.name : '', leader_name: '', error: '' })
}
function button(label, action, type = 'primary') {
  return h(NButton, { size: 'small', quaternary: true, type, onClick: action }, { default: () => label })
}
const columns = [
  { title: '业务线名称', key: 'name' },
  { title: '负责人', key: 'leader', render: x => x.leaders.find(n => n.level === 1)?.name || '—' },
  { title: '二级负责人', key: 'second', render: x => x.leaders.filter(n => n.level === 2).length },
  { title: '三级负责人', key: 'third', render: x => x.leaders.filter(n => n.level === 3).length },
  { title: '关联用户', key: 'user_count' },
  { title: '操作', key: 'actions', render: x => h('div', { class: 'business-actions' }, [
    button('管理负责人', () => selectedId.value = x.id), button('编辑', () => open('rename', x)),
    button('删除', () => remove(x), 'error'),
  ]) },
]
const leaderColumns = [
  { title: '负责人', key: 'name' },
  { title: '层级', key: 'level', width: 110, render: x => ['一级负责人', '二级负责人', '三级负责人'][x.level - 1] },
  { title: '操作', key: 'actions', render: x => h('div', { class: 'business-actions' }, [
    x.level < 3 ? button(x.level === 1 ? '添加二级' : '添加三级', () => open('add', selected.value, x)) : null,
    button('编辑', () => open('edit', selected.value, x)),
    x.level > 1 ? button('删除', () => remove(selected.value, x), 'error') : null,
  ]) },
]
async function load() {
  loading.value = true
  error.value = ''
  try { items.value = (await request('/admin/business-lines')).items }
  catch (e) { error.value = e.message }
  finally { loading.value = false }
}
async function save() {
  if (!valid.value || form.busy) return
  form.busy = true
  form.error = ''
  try {
    let path = '/admin/business-lines', method = 'POST', body = { name: form.name.trim() }
    if (form.kind === 'create') body.leader_name = form.leader_name.trim()
    else {
      path += '/' + form.lineId
      if (form.kind === 'rename') method = 'PATCH'
      else {
        path += '/leaders'
        if (form.kind === 'add') body.parent_id = form.node.id
        else { path += '/' + form.node.id; method = 'PATCH' }
      }
    }
    await request(path, { method, body: JSON.stringify(body) })
    form.show = false
    message.success('已保存')
    await load()
  } catch (e) { form.error = e.message }
  finally { form.busy = false }
}
function remove(line, node = null) {
  dialog.warning({
    title: node ? '删除负责人' : '删除业务线',
    content: node ? '确认删除负责人“' + node.name + '”？' : '确认删除业务线“' + line.name + '”及其负责人？',
    positiveText: '确认删除', negativeText: '取消',
    async onPositiveClick() {
      try {
        await request('/admin/business-lines/' + line.id + (node ? '/leaders/' + node.id : ''), { method: 'DELETE' })
        if (!node && selectedId.value === line.id) selectedId.value = null
        message.success('已删除')
        await load()
      } catch (e) { message.error(e.message); return false }
    },
  })
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head"><div><div class="eyebrow">业务管理</div><h1>业务线管理</h1><p>每条业务线设一名负责人，按二级、三级维护下级负责人。</p></div><n-button type="primary" @click="open('create')">新增业务线</n-button></div>
    <n-alert v-if="error" type="error" style="margin-bottom:16px">{{ error }} <n-button text @click="load">重试</n-button></n-alert>
    <div class="table-card solo"><n-data-table :columns="columns" :data="items" :loading="loading" :row-key="x => x.id" :bordered="false" :scroll-x="900"><template #empty>暂无业务线，点击“新增业务线”开始配置。</template></n-data-table></div>
    <n-modal :show="!!selected" preset="card" :title="selected?.name + ' · 负责人管理'" style="width:min(900px,94vw)" @update:show="value => { if (!value) selectedId = null }">
      <n-data-table :columns="leaderColumns" :data="tree" :row-key="x => x.id" default-expand-all :scroll-x="600" :max-height="520" />
    </n-modal>
    <ActionModal :show="form.show" :title="titles[form.kind]" confirm-text="保存" :busy="form.busy" :disabled="!valid" :error="form.error" @cancel="form.show = false" @confirm="save">
      <n-form label-placement="top" :disabled="form.busy">
        <p v-if="form.kind === 'add'" class="muted">上级负责人：{{ form.node?.name }}</p>
        <n-form-item :label="['create', 'rename'].includes(form.kind) ? '业务线名称' : '负责人姓名'" required><n-input v-model:value="form.name" :maxlength="100" placeholder="请输入名称" /></n-form-item>
        <n-form-item v-if="form.kind === 'create'" label="一级负责人姓名" required><n-input v-model:value="form.leader_name" :maxlength="100" placeholder="请输入负责人姓名" /></n-form-item>
      </n-form>
    </ActionModal>
  </div>
</template>

<style scoped>
:deep(.business-actions) { display: flex; flex-wrap: wrap; gap: 8px; }
</style>
