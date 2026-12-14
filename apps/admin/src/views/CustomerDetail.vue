<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import { can } from '../auth'
import { auditText, fmt, number, percent, request } from '../api'
import AccountTable from '../components/AccountTable.vue'
import CredentialsModal from '../components/CredentialsModal.vue'
import CustomerFormModal from '../components/CustomerFormModal.vue'
import Icon from '../components/Icon.vue'
import OpenAccountsModal from '../components/OpenAccountsModal.vue'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const id = Number(route.params.id)
const customer = ref(null)
const loading = ref(false)
const tableRef = ref(null)
const editing = ref(false)
const opening = ref(false)
const creds = reactive({ show: false, items: [] })
const pii = reactive({ show: false, data: null })

const nextUsername = computed(() => {
  const c = customer.value
  if (!c?.account_prefix) return '-'
  return `${c.account_prefix}_${String((c.account_seq || 0) + 1).padStart(2, '0')}`
})

async function load() {
  loading.value = true
  try {
    customer.value = await request(`/admin/customers/${id}`)
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}

async function reveal() {
  try {
    pii.data = await request(`/admin/customers/${id}/sensitive`)
    pii.show = true
  } catch (error) {
    message.error(error.message)
  }
}

function onOpened({ items }) {
  creds.items = items
  creds.show = true
  load()
  tableRef.value?.reload()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <n-spin :show="loading && !customer">
      <template v-if="customer">
        <div class="page-head">
          <div>
            <a class="back" @click="router.push('/customers')"><Icon name="back" :size="14" /> 会员档案</a>
            <h1>
              {{ customer.name }}
              <span v-if="customer.account_prefix" class="prefix-chip" style="font-size:15px; vertical-align:middle; margin-left:8px">{{ customer.account_prefix }}_</span>
            </h1>
            <div class="tags">
              <n-tag v-for="tag in customer.tags" :key="tag" size="small" :bordered="false" type="warning">{{ tag }}</n-tag>
              <span class="muted">建档于 {{ fmt(customer.created_at) }}</span>
            </div>
          </div>
          <n-space>
            <n-button v-if="can('pii:read')" @click="reveal">
              <template #icon><Icon name="eye" :size="15" /></template>
              查看完整信息
            </n-button>
            <n-button v-if="can('customer:write')" @click="editing = true">
              <template #icon><Icon name="edit" :size="15" /></template>
              编辑档案
            </n-button>
            <n-button v-if="can('account:write')" type="primary" :disabled="!customer.account_prefix" @click="opening = true">
              <template #icon><Icon name="plus" :size="15" /></template>
              开户
            </n-button>
          </n-space>
        </div>

        <div class="stat-strip">
          <div><small>账号</small><b>{{ customer.account_count }}</b><em>启用 {{ customer.active_account_count }}</em></div>
          <div><small>累计净发放</small><b class="gold">{{ number(customer.issued_points) }}</b><em>积分</em></div>
          <div><small>可用积分</small><b>{{ number(customer.available_points) }}</b><em>积分</em></div>
          <div><small>可用</small><b>{{ number(customer.available_points) }}</b></div>
          <div><small>已兑换</small><b>{{ number(customer.redeemed_points) }}</b></div>
        </div>

        <div class="panel-grid">
          <div style="display:grid; gap:16px">
            <n-card title="档案">
              <dl class="kv">
                <dt>手机号</dt><dd class="mono">{{ customer.phone }}</dd>
                <dt>身份证</dt><dd class="mono">{{ customer.id_number }}</dd>
                <dt>账号前缀</dt><dd><span class="prefix-chip">{{ customer.account_prefix || '未设置' }}</span></dd>
                <dt>下一个账号</dt><dd class="username">{{ nextUsername }}</dd>
                <dt>最近更新</dt><dd>{{ fmt(customer.updated_at) }}</dd>
                <dt>省份</dt><dd>{{ customer.province || "—" }}</dd>
                <dt>市区</dt><dd>{{ customer.city || "—" }}</dd>
                <dt>备注</dt><dd>{{ customer.notes || '—' }}</dd>
              </dl>
            </n-card>
            <n-card title="操作记录">
              <n-empty v-if="!customer.audit_logs.length" description="暂无记录" />
              <n-timeline v-else>
                <n-timeline-item
                  v-for="log in customer.audit_logs.slice(0, 12)"
                  :key="log.id"
                  :title="auditText[log.action] || log.action"
                  :time="fmt(log.created_at)"
                  :type="log.action.includes('PII') ? 'warning' : 'default'"
                />
              </n-timeline>
            </n-card>
          </div>
          <div>
            <div class="section-title" style="margin-top:0"><h2>名下账号</h2><span>共 {{ customer.account_count }} 个</span></div>
            <AccountTable ref="tableRef" :customer-id="id" :show-summary="false" @changed="load" />
          </div>
        </div>

        <CustomerFormModal v-model:show="editing" :customer="customer" @saved="load" />
        <OpenAccountsModal v-model:show="opening" :customer="customer" @created="onOpened" />
        <CredentialsModal v-model:show="creds.show" :title="`${customer.name} 的新账号`" :items="creds.items" :filename="`${customer.name}_开户凭据`" />
        <n-modal v-model:show="pii.show" preset="card" title="完整信息" style="width:420px">
          <dl v-if="pii.data" class="kv">
            <dt>姓名</dt><dd>{{ pii.data.name }}</dd>
            <dt>手机号</dt><dd class="mono">{{ pii.data.phone }}</dd>
            <dt>身份证号</dt><dd class="mono">{{ pii.data.id_number }}</dd>
          </dl>
          <p class="field-hint">本次查看已写入审计日志。</p>
        </n-modal>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--muted);
  font-size: 13px;
  cursor: pointer;
}
.back:hover { color: var(--primary); }
.tags { display: flex; align-items: center; gap: 6px; margin-top: 10px; }
</style>
