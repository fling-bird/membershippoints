<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { me } from '../auth'
import { number, qs, request } from '../api'

const props = defineProps({
  show: Boolean,
  initialCount: { type: Number, default: 1 },
  customer: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'created'])
const message = useMessage()
const saving = ref(false)
const config = ref(null)
const options = ref([])
const searching = ref(false)
const picked = ref(null)
const form = reactive({ count: 1, max_active_tasks: 70, start_at: null })

const visible = computed({
  get: () => props.show,
  set: value => emit('update:show', value),
})
const target = computed(() => props.customer || picked.value)
const pad = n => String(n).padStart(2, '0')
const preview = computed(() => {
  const c = target.value
  if (!c?.account_prefix || !form.count) return null
  const start = (c.account_seq || 0) + 1
  const end = start + Number(form.count) - 1
  const first = `${c.account_prefix}_${pad(start)}`
  const last = `${c.account_prefix}_${pad(end)}`
  return { first, last, range: start === end ? first : `${first} ~ ${last}` }
})
const canSubmit = computed(() => target.value?.account_prefix && config.value?.configured && Number.isInteger(form.count) && form.count > 0 && form.count <= 1000 && form.max_active_tasks > 0)

async function init() {
  config.value = null
  picked.value = null
  Object.assign(form, { count: props.initialCount, max_active_tasks: 70, start_at: null })
  try {
    config.value = await request('/admin/task-config')
  } catch (error) {
    message.error(error.message)
  }
  if (!props.customer) search('')
  else restorePending(props.customer)
}

function restorePending(value) {
  if (!value || !me.value) return
  try {
    const pending = JSON.parse(localStorage.getItem(`pending_open_accounts_${me.value.id}_${value.id}`) || 'null')
    if (pending) Object.assign(form, { ...pending.body, start_at: pending.body.start_at ? new Date(pending.body.start_at).getTime() : null })
  } catch { message.error('未确认开户记录无法读取，请先核对该会员账号，避免重复开户') }
}
watch(target, restorePending)
watch(() => props.show, value => { if (value) init() })

async function search(q) {
  searching.value = true
  try {
    const data = await request(`/admin/customers${qs({ q, page_size: 20 })}`)
    options.value = data.items
  } finally {
    searching.value = false
  }
}

async function submit() {
  if (saving.value || !canSubmit.value) return
  const customer = target.value
  const storageKey = `pending_open_accounts_${me.value.id}_${customer.id}`
  const body = { count: Number(form.count), max_active_tasks: Number(form.max_active_tasks), start_at: form.start_at ? new Date(form.start_at).toISOString() : null }
  saving.value = true
  try {
    let pending = JSON.parse(localStorage.getItem(storageKey) || 'null')
    if (pending && JSON.stringify(pending.body) !== JSON.stringify(body)) throw new Error('上次开户结果尚未确认，请先按上次参数重试，再创建新一批账号')
    if (!pending) { pending = { key: crypto.randomUUID(), body }; localStorage.setItem(storageKey, JSON.stringify(pending)) }
    const result = await request(`/admin/customers/${customer.id}/accounts/batch`, {
      method: 'POST',
      headers: { 'Idempotency-Key': pending.key },
      body: JSON.stringify(pending.body),
    })
    localStorage.removeItem(storageKey)
    visible.value = false
    message.success(`已生成 ${result.items.length} 个账号`)
    emit('created', { customer, items: result.items })
  } catch (error) {
    if (error.status >= 400 && error.status < 500 && !['REQUEST_IN_PROGRESS', 'IDEMPOTENCY_CONFLICT'].includes(error.code)) localStorage.removeItem(storageKey)
    message.error(error.message)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-modal v-model:show="visible" preset="card" title="批量开户" :closable="!saving" :mask-closable="!saving" :close-on-esc="!saving" style="width:560px">
    <n-alert v-if="config && !config.configured" type="warning" style="margin-bottom:16px">请先由管理员保存订单配置，再开户。</n-alert>
    <p v-if="config?.configured"><template v-if="config.min_task_hours">任务时长 {{config.min_task_hours}}–{{config.max_task_hours}} 小时，单价 {{config.min_unit_points}}–{{config.max_unit_points}} 积分/小时。</template><template v-else>每单 {{ config.task_hours }} 小时，完成发放 {{ config.task_points }} 积分。</template></p>
    <n-alert v-if="initialCount>1000" type="warning">申请数量为 {{initialCount}}，单次最多开户 1000 个，请分批办理并核对已有账号数。</n-alert>
    <n-form label-placement="top" :disabled="saving">
      <n-form-item label="会员" required>
        <div v-if="customer" class="picked">
          <b>{{ customer.name }}</b>
          <span class="prefix-chip">{{ customer.account_prefix }}_</span>
          <span class="muted">已有 {{ customer.account_seq || 0 }} 个编号</span>
        </div>
        <n-select
          v-else
          :value="picked?.id"
          filterable
          remote
          clearable
          :loading="searching"
          placeholder="搜索姓名、前缀或手机号"
          :options="options.map(item => ({ label: `${item.name} · ${item.account_prefix || '未设前缀'}`, value: item.id, disabled: !item.account_prefix }))"
          @search="search"
          @update:value="id => picked = options.find(item => item.id === id) || null"
        />
      </n-form-item>
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="开户数量" required>
          <n-input-number v-model:value="form.count" :min="1" :max="1000" style="width:100%" />
        </n-form-item-gi>
        <n-form-item-gi label="每个账号同时接单上限" required>
          <n-input-number v-model:value="form.max_active_tasks" :min="1" :max="1000" :precision="0" placeholder="例如 70" style="width:100%">
            <template #suffix>个</template>
          </n-input-number>
        </n-form-item-gi>
        <n-form-item-gi :span="2" label="账号起始时间" :feedback="'默认为当前时间'">
          <n-date-picker v-model:value="form.start_at" type="datetime" clearable format="yyyy-MM-dd HH:mm" placeholder="默认为当前时间" style="width:100%" />
        </n-form-item-gi>
      </n-grid>
      <div class="preview-box" v-if="preview">
        将生成 <b>{{ form.count }}</b> 个账号：<b>{{ preview.range }}</b><br />
        每个账号最多同时进行 <b>{{ form.max_active_tasks }}</b> 个任务，使用订单配置
      </div>
      <div class="preview-box" v-else-if="target && !target.account_prefix">该会员还没有设置账号前缀，请先编辑会员档案。</div>
    </n-form>
    <template #footer>
      <n-space justify="end">
        <n-button :disabled="saving" @click="visible = false">取消</n-button>
        <n-button type="primary" :disabled="!canSubmit" :loading="saving" @click="submit">确认开户</n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<style scoped>
.picked { display: flex; align-items: center; gap: 10px; }
</style>
