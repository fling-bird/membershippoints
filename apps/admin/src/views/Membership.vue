<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { number, request } from '../api'

const message = useMessage()
const dialog = useDialog()
const loading = ref(true), saving = ref(false), saved = ref(null)
const form = reactive({ signin_enabled: false, signin_rate: 0.1, signin_min_points: 1, signin_max_points: 500, renewal_enabled: false, renewal_fee_points: 0, renewal_free_days: 30 })
const examples = [0, 10_000, 100_000, 1_000_000, 10_000_000]
const rateBps = computed(() => Math.round(Number(form.signin_rate || 0) * 100))
const preview = available => Math.min(form.signin_max_points, Math.max(form.signin_min_points, Math.floor(available * rateBps.value / 10000)))
const capFrom = computed(() => rateBps.value ? Math.ceil(form.signin_max_points * 10000 / rateBps.value) : null)
const valid = computed(() => rateBps.value >= 1 && rateBps.value <= 10000 && form.signin_min_points >= 0 && form.signin_max_points >= 1
  && form.signin_min_points <= form.signin_max_points && form.renewal_fee_points >= 0 && form.renewal_free_days >= 1 && form.renewal_free_days <= 366)

function fill(data) {
  saved.value = data
  Object.assign(form, { ...data, signin_rate: data.signin_rate_bps / 100 })
}
async function load() {
  loading.value = true
  try { fill(await request('/admin/membership-settings')) } catch (error) { message.error(error.message) } finally { loading.value = false }
}
async function submit() {
  const { signin_rate, max_prepaid_months, ...rest } = form
  const body = { ...rest, signin_rate_bps: rateBps.value }
  saving.value = true
  try {
    const data = await request('/admin/membership-settings', { method: 'PUT', body: JSON.stringify(body) })
    fill(data)
    message.success(data.accounts_started ? `已保存，${data.accounts_started} 个账号获得 ${data.renewal_free_days} 天首期` : '已保存，客户端下次同步生效')
  } catch (error) { message.error(error.message) } finally { saving.value = false }
}
async function setSigninEnabled(enabled) {
  if (saving.value || loading.value || !saved.value || !can('rule:write')) return
  const pendingValues = {
    signin_rate: form.signin_rate,
    signin_min_points: form.signin_min_points,
    signin_max_points: form.signin_max_points,
    renewal_enabled: form.renewal_enabled,
    renewal_fee_points: form.renewal_fee_points,
    renewal_free_days: form.renewal_free_days,
  }
  saving.value = true
  try {
    const data = await request('/admin/membership-settings', {
      method: 'PUT',
      body: JSON.stringify({
        signin_enabled: enabled,
        signin_rate_bps: saved.value.signin_rate_bps,
        signin_min_points: saved.value.signin_min_points,
        signin_max_points: saved.value.signin_max_points,
        renewal_enabled: saved.value.renewal_enabled,
        renewal_fee_points: saved.value.renewal_fee_points,
        renewal_free_days: saved.value.renewal_free_days,
      }),
    })
    fill(data)
    Object.assign(form, pendingValues)
    form.signin_enabled = data.signin_enabled
    message.success(data.signin_enabled ? '每日签到已开启' : '每日签到已关闭')
  } catch (error) {
    form.signin_enabled = saved.value.signin_enabled
    message.error(`签到开关保存失败：${error.message}`)
  } finally { saving.value = false }
}
function save() {
  if (!valid.value || saving.value) return
  if (form.renewal_enabled && !saved.value?.renewal_enabled) {
    dialog.warning({
      title: '确认开启账号续费',
      content: `开启后，所有还没有有效期的账号统一获得 ${form.renewal_free_days} 天首期，到期后需每月支付 ${number(form.renewal_fee_points)} 积分续费，否则不能接单和签到。`,
      positiveText: '确认开启', negativeText: '取消', onPositiveClick: submit,
    })
  } else submit()
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>签到与续费</h1><p>每日签到按可用积分比例送积分，设保底和封顶；账号按月续费，到期后不能接单和签到。</p></div></div>
    <n-spin :show="loading">
      <n-form label-placement="top" :disabled="!can('rule:write') || saving || !saved">
        <n-card title="每日签到">
          <template #header-extra><n-switch :value="form.signin_enabled" :disabled="!can('rule:write') || saving || !saved" @update:value="setSigninEnabled"><template #checked>已开启</template><template #unchecked>已关闭</template></n-switch></template>
          <div class="form-grid">
            <n-form-item label="签到比例（可用积分的百分比）" feedback="最小 0.01%，最大 100%">
              <n-input-number v-model:value="form.signin_rate" :min="0.01" :max="100" :step="0.01" :precision="2"><template #suffix>%</template></n-input-number>
            </n-form-item>
            <n-form-item label="保底积分" feedback="积分很少时至少送这么多">
              <n-input-number v-model:value="form.signin_min_points" :min="0" :precision="0" />
            </n-form-item>
            <n-form-item label="封顶积分" feedback="积分再多也最多送这么多">
              <n-input-number v-model:value="form.signin_max_points" :min="1" :precision="0" />
            </n-form-item>
          </div>
          <n-alert v-if="form.signin_min_points > form.signin_max_points" type="error" :show-icon="false">保底积分不能大于封顶积分。</n-alert>
          <div class="preview">
            <div class="preview-head"><span>可用积分</span><span>签到获得</span></div>
            <div v-for="x in examples" :key="x" class="preview-row"><span>{{ number(x) }}</span><b>{{ number(preview(x)) }}</b></div>
          </div>
          <p class="muted">每个账号每天（北京时间）签到一次。按签到时的可用积分计算，兑换中冻结的积分不计入<span v-if="capFrom">；可用积分达到 {{ number(capFrom) }} 起按封顶发放</span>。</p>
          <p class="muted">签到开关切换后立即保存；积分比例和额度修改后，请点击页面底部的“保存设置”。</p>
        </n-card>
        <n-card title="账号续费" style="margin-top:20px">
          <template #header-extra><n-switch v-model:value="form.renewal_enabled"><template #checked>已开启</template><template #unchecked>已关闭</template></n-switch></template>
          <div class="form-grid">
            <n-form-item label="每月续费积分" feedback="设为 0 表示免费续费，但会员仍需每月点一次续费">
              <n-input-number v-model:value="form.renewal_fee_points" :min="0" :precision="0" />
            </n-form-item>
            <n-form-item label="首期免费天数" feedback="新开户账号，以及开启续费时尚无有效期的存量账号">
              <n-input-number v-model:value="form.renewal_free_days" :min="1" :max="366" :precision="0"><template #suffix>天</template></n-input-number>
            </n-form-item>
          </div>
          <p class="muted">会员在客户端手动续费，每次延长 1 个月，从当前到期时间往后顺延，最多提前续到 {{ saved?.max_prepaid_months || 12 }} 个月后。到期后不能接新单和签到；计时中的任务照常入账，已有积分照常可以兑换。积分不足续费时，请在会员账号详情中手动延期。</p>
          <n-alert v-if="saved?.renewal_enabled && !form.renewal_enabled" type="warning" :show-icon="false">关闭后不再拦截到期账号；已有的到期时间会保留，重新开启时按原到期时间继续生效。</n-alert>
        </n-card>
        <n-button v-if="can('rule:write')" style="margin-top:20px" type="primary" :loading="saving" :disabled="!valid" @click="save">保存设置</n-button>
      </n-form>
    </n-spin>
  </div>
</template>

<style scoped>
.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0 20px; }
.preview { border: 1px solid #e7e3da; border-radius: 8px; overflow: hidden; margin: 4px 0 12px; max-width: 420px; }
.preview-head, .preview-row { display: grid; grid-template-columns: 1fr 1fr; padding: 8px 14px; font-variant-numeric: tabular-nums; }
.preview-head { background: #faf8f4; color: #6b7280; font-size: 12px; }
.preview-row + .preview-row { border-top: 1px solid #f0ede6; }
.preview-row b { color: #1d3f6e; }
</style>
