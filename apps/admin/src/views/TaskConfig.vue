<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import ReplenishmentConfig from '../components/ReplenishmentConfig.vue'
import ActionModal from '../components/ActionModal.vue'
import { can } from '../auth'
import { request } from '../api'

const message = useMessage()
const pending = ref(null)
const saveError = ref('')
const formatNumber = value => value == null ? '未设置' : Number(value).toLocaleString('zh-CN')
function range(min, max) {
  if (min == null && max == null) return '未设置'
  return min === max ? formatNumber(min) : `${formatNumber(min)} 至 ${formatNumber(max)}`
}
const changes = computed(() => pending.value ? [
  { label: '任务时长（小时）', before: range(saved.value?.min_task_hours ?? saved.value?.task_hours, saved.value?.max_task_hours ?? saved.value?.task_hours), after: range(pending.value.min_task_hours, pending.value.max_task_hours) },
  { label: '单价（积分 / 小时）', before: range(saved.value?.min_unit_points, saved.value?.max_unit_points), after: range(pending.value.min_unit_points, pending.value.max_unit_points) },
  { label: '市场展示数量', before: formatNumber(saved.value?.market_size), after: formatNumber(pending.value.market_size) },
] : [])
function review() {
  if (!valid.value || saving.value || attributesSaving.value || !can('rule:write')) return
  saveError.value = ''
  const { ip_lines, task_types, ...rules } = form
  pending.value = rules
}
const attributesSaving = ref(false), attributesStatus = ref('添加或删除后自动保存'), attributesError = ref('')
async function saveAttribute(key, values) {
  if (attributesSaving.value || saving.value || !ready.value || !can('rule:write')) return
  const cleaned = [...new Set(values.map(value => value.trim()))]
  if (cleaned.some(value => !value || value.length > 100)) {
    attributesError.value = '每个选项应为 1–100 个字符，未保存本次修改。'
    return
  }
  attributesSaving.value = true
  attributesError.value = ''
  attributesStatus.value = '正在保存…'
  try {
    const data = await request('/admin/task-config/attributes', { method: 'PATCH', body: JSON.stringify({ [key]: cleaned }) })
    form[key] = [...data[key]]
    saved.value[key] = [...data[key]]
    saved.value.revision = data.revision
    attributesStatus.value = '已自动保存'
  } catch (error) {
    attributesError.value = error.message + '；本次修改未保存，请重新添加或删除。'
    attributesStatus.value = '保存失败'
  } finally { attributesSaving.value = false }
}
const loading = ref(true), saving = ref(false), ready = ref(false), saved = ref(null)
const form = reactive({ min_task_hours: null, max_task_hours: null, min_unit_points: null, max_unit_points: null, market_size: 100, ip_lines: [], task_types: [] })
const valid = computed(() => ready.value && form.min_task_hours > 0 && form.max_task_hours >= form.min_task_hours && form.min_unit_points > 0 && form.max_unit_points >= form.min_unit_points && form.market_size >= 1 && form.market_size <= 1000)
async function load() {
  loading.value = true
  try {
    const data = await request('/admin/task-config')
    saved.value = data
    Object.assign(form, { min_task_hours: data.min_task_hours ?? data.task_hours, max_task_hours: data.max_task_hours ?? data.task_hours,
      min_unit_points: data.min_unit_points, max_unit_points: data.max_unit_points, market_size: data.market_size, ip_lines: data.ip_lines || [], task_types: data.task_types || [] })
    ready.value = true
  } catch (error) { message.error(error.message) }
  finally { loading.value = false }
}
async function save() {
  if (!pending.value || saving.value || attributesSaving.value || !can('rule:write')) return
  saveError.value = ''
  saving.value = true
  try {
    saved.value = await request('/admin/task-config', { method: 'PUT', body: JSON.stringify(pending.value) })
    pending.value = null
    message.success('任务配置已保存，将用于之后生成的订单，存量订单保持不变')
  } catch (error) { saveError.value = error.message }
  finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>任务配置</h1><p>在配置范围内生成任务，完成积分 = 任务时长 × 每小时单价。已入池和已领取订单保持原时长、单价和积分。</p></div></div>
    <n-spin :show="loading">
      <n-alert v-if="ready && !saved?.configured" type="warning" style="margin-bottom:20px">请填写并保存任务配置后，再开户或领取任务。</n-alert>
      <n-alert v-else-if="ready && !saved?.min_task_hours" type="info" style="margin-bottom:20px">当前保留历史固定配置：每单 {{saved.task_hours}} 小时、{{saved.task_points}} 积分。填写单价范围并保存后切换为范围生成。</n-alert>
      <n-form label-placement="top" :disabled="!can('rule:write') || saving || attributesSaving || !ready">
        <n-card title="任务生成规则">
          <n-form-item label="任务时长范围（小时）" required feedback="使用整数小时，包含上下限；上下限相同则使用固定时长。">
            <n-input-group><n-input-number v-model:value="form.min_task_hours" :min="1" :max="8760" :precision="0" placeholder="最短时长" /><n-input-group-label>至</n-input-group-label><n-input-number v-model:value="form.max_task_hours" :min="1" :max="8760" :precision="0" placeholder="最长时长" /></n-input-group>
          </n-form-item>
          <n-form-item label="任务单价范围（积分 / 小时）" required feedback="使用整数积分单价，包含上下限；上下限相同则使用固定单价。">
            <n-input-group><n-input-number v-model:value="form.min_unit_points" :min="1" :max="1000000000" :precision="0" placeholder="最低单价" /><n-input-group-label>至</n-input-group-label><n-input-number v-model:value="form.max_unit_points" :min="1" :max="1000000000" :precision="0" placeholder="最高单价" /></n-input-group>
          </n-form-item>
          <p v-if="valid">每单完成积分范围：{{(form.min_task_hours * form.min_unit_points).toLocaleString()}} — {{(form.max_task_hours * form.max_unit_points).toLocaleString()}} 积分。</p>
          <p class="muted">例如：时长 3 小时，单价 20 积分 / 小时，完成后获得 60 积分。市场中展示的时长和单价在领取时锁定。</p>
        </n-card>
        <n-card title="任务属性" style="margin-top:20px">
          <template #header-extra><span role="status" class="muted">{{ attributesStatus }}</span></template>
          <n-alert v-if="attributesError" type="error" style="margin-bottom:16px">{{ attributesError }}</n-alert>
          <n-form-item label="IP 线路" feedback="添加线路名称，每个新订单随机选择一条。"><n-dynamic-tags  :value="form.ip_lines" :disabled="!can('rule:write') || !ready || saving || attributesSaving" @update:value="values => saveAttribute('ip_lines', values)" :max="500" /></n-form-item>
          <n-form-item label="任务类型" feedback="添加任务类型，每个新订单随机选择一种。"><n-dynamic-tags  :value="form.task_types" :disabled="!can('rule:write') || !ready || saving || attributesSaving" @update:value="values => saveAttribute('task_types', values)" :max="500" /></n-form-item>
          <p class="muted">每项最多 100 个字符。未配置时显示为 —；修改配置不影响已有订单。</p>
        </n-card>
        <n-card title="客户端任务市场" style="margin-top:20px">
          <n-form-item label="市场展示任务数量" required feedback="默认 100 条，可设置 1–1000 条；减少数量不会取消已领取任务。"><n-input-number v-model:value="form.market_size" :min="1" :max="1000" :precision="0" /></n-form-item>
          <p class="muted">账号同时接单上限仍独立生效。无月度次数、月度额度和累计积分上限。</p>
        </n-card>
        <n-button v-if="can('rule:write')" style="margin-top:20px" type="primary" :loading="saving" :disabled="!valid || attributesSaving" @click="review">保存任务配置</n-button>
      </n-form>
      <n-button v-if="!ready && !loading" @click="load">重新加载</n-button>
    </n-spin>
    <ReplenishmentConfig id="replenishment" style="margin-top:24px" />
    <ActionModal :show="!!pending" title="确认保存任务规则" confirm-text="确认保存" :busy="saving" :error="saveError" @cancel="pending = null" @confirm="save">
      <p class="review-intro">请核对本次配置，保存后用于生成新订单。</p>
      <div class="rule-comparison">
        <div class="comparison-row comparison-heading"><span>配置项</span><span>当前</span><span>保存后</span></div>
        <div v-for="item in changes" :key="item.label" class="comparison-row"><span>{{ item.label }}</span><span class="muted">{{ item.before }}</span><strong>{{ item.after }}</strong></div>
      </div>
      <div v-if="pending" class="points-preview"><span>新任务积分范围</span><strong>{{ range(pending.min_task_hours * pending.min_unit_points, pending.max_task_hours * pending.max_unit_points) }} 积分</strong></div>
      <n-alert type="info" :show-icon="false">仅影响之后生成的订单，已有库存和已领取任务的时长、单价及积分保持不变。</n-alert>
    </ActionModal>
  </div>
</template>

<style scoped>
.review-intro { margin: 0 0 16px; color: #6b7280; }
.rule-comparison { border: 1px solid #e7e3da; border-radius: 8px; overflow: hidden; margin-bottom: 16px; }
.comparison-row { display: grid; grid-template-columns: 1.2fr 1fr 1fr; gap: 12px; padding: 12px 16px; overflow-wrap: anywhere; }
.comparison-heading { background: #faf8f4; color: #6b7280; }
.comparison-row strong { color: #1d3f6e; font-weight: 600; }
.points-preview { display: flex; flex-wrap: wrap; gap: 8px 16px; justify-content: space-between; padding: 16px; background: #f4f2ed; border-radius: 8px; margin-bottom: 16px; }
@media (max-width: 480px) { .comparison-row { padding: 12px 8px; gap: 8px; } }
</style>
