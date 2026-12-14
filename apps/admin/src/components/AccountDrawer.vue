<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { can } from '../auth'
import { expiry, fmt, fmtDate, ledgerText, mutate, number, percent, qs, request, signed, statusText } from '../api'

const props = defineProps({
  account: Object,
})
const emit = defineEmits(['close', 'changed'])
const message = useMessage()
const dialog = useDialog()
const loading = ref(false)
const explain = ref(null)
const tasks = ref([])
const ledger = ref([])
const adjust = reactive({ direction: 'add', points: null, reason: '', loading: false })
const extend = reactive({ days: 30, reason: '', loading: false })

const show = computed({
  get: () => Boolean(props.account),
  set: value => { if (!value) emit('close') },
})
const summary = computed(() => explain.value?.points || {})
const tab = ref('cycles')

async function load() {
  if (!props.account) return
  loading.value = true
  tab.value = 'cycles'
  try {
    const [detail, taskData, ledgerData] = await Promise.all([
      request(`/admin/accounts/${props.account.id}/explain`),
      can('task:read') ? request(`/admin/tasks${qs({ account_id: props.account.id, page_size: 20 })}`) : { items: [] },
      can('ledger:read') ? request(`/admin/ledger${qs({ account_id: props.account.id, page_size: 20 })}`) : { items: [] },
    ])
    explain.value = detail
    tasks.value = taskData.items || []
    ledger.value = ledgerData.items || []
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}

function submitAdjustment() {
  const delta = Math.round(Number(adjust.points)) * (adjust.direction === 'add' ? 1 : -1)
  dialog.warning({
    title: delta > 0 ? '确认补发积分' : '确认扣减积分',
    content: `${props.account.username} ${signed(delta)} 积分，立即生效并记录到流水和审计日志。`,
    positiveText: '确认调整',
    negativeText: '取消',
    async onPositiveClick() {
      adjust.loading = true
      try {
        await mutate('/admin/adjustments', { account_id: props.account.id, delta_points: delta, reason: adjust.reason.trim() })
        message.success('积分已调整')
        Object.assign(adjust, { points: null, reason: '' })
        emit('changed')
        await load()
      } catch (error) {
        message.error(error.message)
      } finally {
        adjust.loading = false
      }
    },
  })
}

function submitExtend() {
  dialog.warning({
    title: '确认手动延期',
    content: `${props.account.username} 有效期延长 ${extend.days} 天（已到期则从现在起算），不扣积分。`,
    positiveText: '确认延期',
    negativeText: '取消',
    async onPositiveClick() {
      if (extend.loading) return
      extend.loading = true
      try {
        await request(`/admin/accounts/${props.account.id}/extend`, { method: 'POST', body: JSON.stringify({ days: extend.days, reason: extend.reason.trim() }) })
        message.success('有效期已延长')
        extend.reason = ''
        emit('changed')
        await load()
      } catch (error) {
        message.error(error.message)
      } finally {
        extend.loading = false
      }
    },
  })
}

watch(() => props.account?.id, load, { immediate: true })
</script>

<template>
  <n-drawer v-model:show="show" :width="620">
    <n-drawer-content closable :native-scrollbar="false" body-content-style="padding: 0;">
      <template #header>
        <div v-if="account" class="drawer-head">
          <span class="username" style="font-size:18px">{{ account.username }}</span>
          <span class="muted">{{ account.customer_name }} · 统一任务配置</span>
        </div>
      </template>
      <n-spin :show="loading">
        <div v-if="account && explain" class="drawer-body"><router-link :to="`/operations?account_id=${account.id}`" @click="emit('close')">打开账号全景</router-link>
          <section class="wallet">
            <div class="wallet-main">
              <small>累计净发放</small>
              <b>{{ number(summary.issued_points) }}</b>
              <span>同时接单上限 {{account.max_active_tasks}} 个 · 积分发放无累计上限</span>
            </div>
            <div class="wallet-grid">
              <div><small>可用</small><b>{{ number(summary.available_points) }}</b></div>
              <div><small>冻结</small><b>{{ number(summary.frozen_points) }}</b></div>
              <div><small>已兑换</small><b>{{ number(summary.redeemed_points) }}</b></div>
              <div><small>起始</small><b class="date">{{ fmtDate(explain.account.start_at) }}</b></div>
            </div>
          </section>

          <section class="block">
            <h4>账号有效期 <n-tag size="small" :bordered="false" :type="expiry(explain.account.expires_at).type">{{ expiry(explain.account.expires_at).text }}</n-tag></h4>
            <n-space v-if="can('account:write')" vertical>
              <n-input-group>
                <n-input-number v-model:value="extend.days" :min="1" :max="366" :precision="0" style="flex:1"><template #suffix>天</template></n-input-number>
                <n-button type="primary" ghost :disabled="!extend.days || extend.reason.trim().length < 2" :loading="extend.loading" @click="submitExtend">手动延期</n-button>
              </n-input-group>
              <n-input v-model:value="extend.reason" placeholder="延期原因（必填，会写入审计）" />
            </n-space>
          </section>

          <section v-if="can('adjustment:write')" class="block">
            <h4>积分调整 <span class="muted">立即生效，操作人和原因会记入流水与审计</span></h4>
            <n-space vertical>
              <n-input-group>
                <n-select v-model:value="adjust.direction" style="width:110px" :options="[{ label: '补发 +', value: 'add' }, { label: '扣减 −', value: 'sub' }]" />
                <n-input-number v-model:value="adjust.points" :min="1" placeholder="积分数" style="flex:1" />
              </n-input-group>
              <n-input v-model:value="adjust.reason" placeholder="调整原因（必填，会写入流水和审计）" />
              <n-button type="primary" ghost block :disabled="!adjust.points || adjust.reason.trim().length < 2" :loading="adjust.loading" @click="submitAdjustment">确认调整</n-button>
            </n-space>
          </section>

          <section class="block">
            <n-tabs v-model:value="tab" type="line" size="small">
              <n-tab-pane name="cycles" :tab="`按月归档 ${explain.cycles.length}`">
                <n-table size="small" :bordered="false" :single-line="false">
                  <thead><tr><th>期数</th><th>时间</th><th style="text-align:right">已领</th></tr></thead>
                  <tbody>
                    <tr v-for="cycle in explain.cycles" :key="cycle.index">
                      <td>第 {{ cycle.index }} 期</td>
                      <td class="muted">{{ fmtDate(cycle.starts_at) }}</td>
                      <td class="num" style="text-align:right">{{ number(cycle.issued_points) }}</td>
                    </tr>
                  </tbody>
                </n-table>
              </n-tab-pane>
              <n-tab-pane name="tasks" :tab="`任务 ${tasks.length}`">
                <n-empty v-if="!tasks.length" description="还没有任务" style="padding:24px 0" />
                <n-table v-else size="small" :bordered="false">
                  <thead><tr><th>任务</th><th>状态</th><th>领取时间</th><th style="text-align:right">积分</th></tr></thead>
                  <tbody>
                    <tr v-for="task in tasks" :key="task.id">
                      <td class="mono">#{{ task.id }}</td>
                      <td>{{ statusText[task.status] || task.status }}</td>
                      <td class="muted">{{ fmt(task.claimed_at) }}</td>
                      <td class="num" style="text-align:right">{{ number(task.issued_points || task.points) }}</td>
                    </tr>
                  </tbody>
                </n-table>
              </n-tab-pane>
              <n-tab-pane name="ledger" :tab="`流水 ${ledger.length}`">
                <n-empty v-if="!ledger.length" description="还没有积分流水" style="padding:24px 0" />
                <n-table v-else size="small" :bordered="false">
                  <thead><tr><th>时间</th><th>类型</th><th>备注</th><th style="text-align:right">可用变动</th><th style="text-align:right">冻结变动</th></tr></thead>
                  <tbody>
                    <tr v-for="item in ledger" :key="item.id">
                      <td class="muted">{{ fmt(item.created_at) }}</td>
                      <td>{{ ledgerText[item.type] || item.type }}</td>
                      <td class="muted">{{ item.note || '-' }}</td>
                      <td class="num" :class="item.available_delta < 0 ? 'neg' : item.available_delta > 0 ? 'pos' : 'muted'" style="text-align:right">{{ signed(item.available_delta) }}</td>
                      <td class="num muted" style="text-align:right">{{ signed(item.frozen_delta) }}</td>
                    </tr>
                  </tbody>
                </n-table>
              </n-tab-pane>
            </n-tabs>
          </section>
        </div>
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.drawer-head { display: flex; flex-direction: column; gap: 2px; }
.drawer-head .muted { font-size: 13px; font-weight: 400; }
.drawer-body { padding: 20px 24px 32px; display: grid; gap: 18px; }
.wallet {
  border-radius: 14px;
  overflow: hidden;
  background: linear-gradient(150deg, #16294a, #0f1b2f);
  color: #e8ecf4;
}
.wallet-main { padding: 20px 22px 16px; display: grid; gap: 8px; }
.wallet-main small, .wallet-grid small { color: #8f9bb3; font-size: 12px; }
.wallet-main b { font-family: var(--mono); font-size: 30px; font-weight: 500; color: #f3d9a4; }
.wallet-main span { font-size: 12px; color: #aeb8cc; }
.wallet-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}
.wallet-grid > div { padding: 12px 16px; border-right: 1px solid rgba(255, 255, 255, 0.08); display: grid; gap: 4px; }
.wallet-grid > div:last-child { border-right: 0; }
.wallet-grid b { font-family: var(--mono); font-weight: 500; font-size: 15px; }
.wallet-grid b.date { font-size: 13px; }
.block h4 { margin: 0 0 10px; font-size: 14px; }
.block h4 .muted { font-weight: 400; font-size: 12px; margin-left: 6px; }
</style>
