<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { can } from '../auth'
import { request } from '../api'

const message = useMessage()
const loading = ref(false), saving = ref(false), ready = ref(false), error = ref('')
const form = reactive({ pool_target: null, pool_low: null, pool_batch: null, pool_auto: false })
const valid = computed(() => ready.value && [form.pool_target, form.pool_low, form.pool_batch].every(Number.isInteger)
  && form.pool_target > 0 && form.pool_target <= 100000
  && form.pool_low >= 0 && form.pool_low < form.pool_target
  && form.pool_batch > 0 && form.pool_batch <= 5000)
async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await request('/admin/pool')
    for (const key of Object.keys(form)) form[key] = result[key]
    ready.value = true
  } catch (e) { error.value = e.message }
  finally { loading.value = false }
}
async function save() {
  if (!valid.value || saving.value || !can('rule:write')) return
  saving.value = true
  error.value = ''
  try {
    await request('/admin/pool/config', { method: 'PUT', body: JSON.stringify(form) })
    message.success('补货策略已保存')
  } catch (e) { error.value = e.message }
  finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <n-card title="补货策略">
    <n-alert v-if="error" type="error" style="margin-bottom:16px">{{ error }}</n-alert>
    <n-skeleton v-if="loading" text :repeat="4" />
    <template v-else-if="ready">
      <n-form label-placement="top" :disabled="!can('rule:write') || saving">
        <div class="replenishment-fields">
          <n-form-item label="目标库存" required><n-input-number v-model:value="form.pool_target" :min="1" :max="100000" :precision="0" /></n-form-item>
          <n-form-item label="补货阈值" required :validation-status="form.pool_low != null && form.pool_low >= form.pool_target ? 'error' : undefined" feedback="须小于目标库存"><n-input-number v-model:value="form.pool_low" :min="0" :max="99999" :precision="0" /></n-form-item>
          <n-form-item label="每批生成数量" required><n-input-number v-model:value="form.pool_batch" :min="1" :max="5000" :precision="0" /></n-form-item>
          <n-form-item label="自动补货"><n-switch v-model:value="form.pool_auto" /></n-form-item>
        </div>
      </n-form>
      <p class="muted">库存不高于阈值时开始分批补货，补至目标后停止。关闭自动补货不影响已有订单接单；调低目标不会删除存量订单。</p>
      <n-space align="center">
        <n-button v-if="can('rule:write')" type="primary" :disabled="!valid || saving" :loading="saving" @click="save">保存补货策略</n-button>
        <router-link to="/pool">查看库存与手动补货</router-link>
      </n-space>
    </template>
    <n-button v-else @click="load">重新加载补货策略</n-button>
  </n-card>
</template>

<style scoped>
.replenishment-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 24px; }
.replenishment-fields :deep(.n-input-number) { width: 100%; }
@media (max-width: 600px) { .replenishment-fields { grid-template-columns: minmax(0, 1fr); } }
</style>
