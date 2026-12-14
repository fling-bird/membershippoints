<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { qs, request } from '../api'
import Icon from './Icon.vue'

const props = defineProps({
  show: Boolean,
  customer: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'saved'])
const message = useMessage()
const saving = ref(false)
const form = reactive({ name: '', phone: '', id_number: '', account_prefix: '', tags: [], notes: '', province: '', city: '' })
const prefixState = reactive({ status: 'idle', message: '' })
let timer
let seq = 0

const isEdit = computed(() => Boolean(props.customer))
const prefixLocked = computed(() => Boolean(props.customer?.account_prefix))
const needsPrefixCheck = computed(() => !prefixLocked.value && (!props.customer || Boolean(form.account_prefix)))
const visible = computed({
  get: () => props.show,
  set: value => emit('update:show', value),
})

const prefixFeedback = computed(() => {
  if (prefixLocked.value) return '前缀已锁定，不能修改'
  if (prefixState.status === 'checking') return '正在检查…'
  if (prefixState.message) return prefixState.message
  return '2-12 位，小写字母开头，只含小写字母和数字'
})
const prefixStatus = computed(() => {
  if (prefixState.status === 'ok') return 'success'
  if (prefixState.status === 'error') return 'error'
  return undefined
})
const canSave = computed(() => {
  if (!form.name.trim()) return false
  if (!isEdit.value && (!form.phone.trim() || !form.id_number.trim())) return false
  if (needsPrefixCheck.value && prefixState.status !== 'ok') return false
  return true
})

function reset() {
  const c = props.customer
  Object.assign(form, {
    name: c?.name || '',
    phone: '',
    id_number: '',
    account_prefix: c?.account_prefix || '',
    tags: [...(c?.tags || [])],
    notes: c?.notes || '', province: c?.province || '', city: c?.city || '',
  })
  Object.assign(prefixState, { status: 'idle', message: '' })
}

watch(() => props.show, value => { if (value) reset() })

function onPrefixInput(value) {
  form.account_prefix = value.toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 12)
  clearTimeout(timer)
  if (!form.account_prefix) {
    Object.assign(prefixState, { status: 'idle', message: '' })
    return
  }
  prefixState.status = 'checking'
  timer = setTimeout(checkPrefix, 350)
}

async function checkPrefix() {
  clearTimeout(timer)
  if (!form.account_prefix) {
    Object.assign(prefixState, { status: 'error', message: '请先输入前缀' })
    return
  }
  const current = ++seq
  prefixState.status = 'checking'
  try {
    const result = await request(`/admin/customers/prefix-check${qs({ prefix: form.account_prefix, exclude_id: props.customer?.id })}`)
    if (current !== seq) return
    Object.assign(prefixState, result.available
      ? { status: 'ok', message: `可用，账号为 ${form.account_prefix}_01、_02…` }
      : { status: 'error', message: result.reason })
  } catch (error) {
    if (current === seq) Object.assign(prefixState, { status: 'error', message: error.message })
  }
}

async function save() {
  saving.value = true
  try {
    let result
    if (isEdit.value) {
      const body = { name: form.name.trim(), notes: form.notes, tags: form.tags, province: form.province.trim(), city: form.city.trim() }
      if (form.phone.trim()) body.phone = form.phone.trim()
      if (form.id_number.trim()) body.id_number = form.id_number.trim()
      if (!prefixLocked.value && form.account_prefix) body.account_prefix = form.account_prefix
      result = await request(`/admin/customers/${props.customer.id}`, { method: 'PUT', body: JSON.stringify(body) })
      message.success('会员档案已更新')
    } else {
      result = await request('/admin/customers', {
        method: 'POST',
        body: JSON.stringify({ ...form, name: form.name.trim(), phone: form.phone.trim(), id_number: form.id_number.trim() }),
      })
      message.success('会员档案已创建')
    }
    visible.value = false
    emit('saved', result)
  } catch (error) {
    message.error(error.message)
    if (/前缀/.test(error.message)) Object.assign(prefixState, { status: 'error', message: error.message })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-modal v-model:show="visible" preset="card" :title="isEdit ? '编辑会员档案' : '新增会员'" style="width:560px">
    <n-form label-placement="top">
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="姓名" required>
          <n-input v-model:value="form.name" placeholder="会员真实姓名" />
        </n-form-item-gi>
        <n-form-item-gi label="账号前缀" :required="!prefixLocked" :validation-status="prefixStatus" :feedback="prefixFeedback">
          <n-input-group>
            <n-input
              :value="form.account_prefix"
              :disabled="prefixLocked"
              placeholder="例如 zs"
              class="mono"
              @update:value="onPrefixInput"
              @blur="needsPrefixCheck && form.account_prefix && checkPrefix()"
            >
              <template #suffix>
                <n-spin v-if="prefixState.status === 'checking'" :size="14" />
                <Icon v-else-if="prefixState.status === 'ok'" name="check" :size="16" style="color:#2f7d5b" />
                <Icon v-else-if="prefixState.status === 'error'" name="x" :size="16" style="color:#b4443a" />
              </template>
            </n-input>
            <n-button v-if="needsPrefixCheck" :loading="prefixState.status === 'checking'" @click="checkPrefix">检查</n-button>
          </n-input-group>
        </n-form-item-gi>
        <n-form-item-gi :label="isEdit ? '手机号（留空不修改）' : '手机号'" :required="!isEdit">
          <n-input v-model:value="form.phone" :placeholder="isEdit ? customer?.phone : '11 位手机号'" />
        </n-form-item-gi>
        <n-form-item-gi :label="isEdit ? '身份证号（留空不修改）' : '身份证号'" :required="!isEdit">
          <n-input v-model:value="form.id_number" :placeholder="isEdit ? customer?.id_number : '18 位身份证号'" />
        </n-form-item-gi>
        <n-form-item-gi label="省份"><n-input v-model:value="form.province" :maxlength="100" placeholder="如：浙江省" /></n-form-item-gi>
        <n-form-item-gi label="市区"><n-input v-model:value="form.city" :maxlength="100" placeholder="如：杭州市西湖区" /></n-form-item-gi>
        <n-form-item-gi :span="2" label="标签">
          <n-dynamic-tags v-model:value="form.tags" :max="10" />
        </n-form-item-gi>
        <n-form-item-gi :span="2" label="备注">
          <n-input v-model:value="form.notes" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" placeholder="来源渠道、特殊约定等" />
        </n-form-item-gi>
      </n-grid>
    </n-form>
    <template #footer>
      <n-space justify="end">
        <n-button @click="visible = false">取消</n-button>
        <n-button type="primary" :disabled="!canSave" :loading="saving" @click="save">{{ isEdit ? '保存修改' : '创建会员' }}</n-button>
      </n-space>
    </template>
  </n-modal>
</template>
