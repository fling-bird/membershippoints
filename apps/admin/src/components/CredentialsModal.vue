<script setup>
import { computed } from 'vue'
import { useMessage } from 'naive-ui'
import { downloadCsv } from '../api'
import Icon from './Icon.vue'

const props = defineProps({
  show: Boolean,
  title: { type: String, default: '账号凭据' },
  items: { type: Array, default: () => [] },
  filename: { type: String, default: '账号凭据' },
})
const emit = defineEmits(['update:show'])
const message = useMessage()

const visible = computed({
  get: () => props.show,
  set: value => emit('update:show', value),
})

async function exportCsv() {
  try {
    await downloadCsv(props.filename, [
      { title: '登录账号', value: row => row.username },
      { title: '初始密码', value: row => row.initial_password },
    ], props.items)
  } catch (error) {
    message.error(error.message)
  }
}

async function copyAll() {
  const text = props.items.map(item => `${item.username}\t${item.initial_password}`).join('\n')
  await navigator.clipboard.writeText(text)
  message.success(`已复制 ${props.items.length} 组账号密码`)
}
</script>

<template>
  <n-modal v-model:show="visible" preset="card" :title="title" style="width:560px" :mask-closable="false">
    <n-alert type="warning" :show-icon="false" style="margin-bottom:14px">
      请导出或复制本次账号凭据。关闭后仅超级管理员可在会员账号的密码列查看当前密码，查看会记录审计；其他人员需要时只能重置密码。
    </n-alert>
    <div class="cred-list">
      <div v-for="item in items" :key="item.account_id" class="cred-row">
        <span class="username">{{ item.username }}</span>
        <span class="mono">{{ item.initial_password }}</span>
      </div>
    </div>
    <template #footer>
      <n-space justify="end">
        <n-button @click="copyAll">
          <template #icon><Icon name="copy" :size="15" /></template>
          复制全部
        </n-button>
        <n-button type="primary" @click="exportCsv">
          <template #icon><Icon name="download" :size="15" /></template>
          导出 CSV
        </n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<style scoped>
.cred-list {
  max-height: 360px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 10px;
}
.cred-row {
  display: flex;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--line-soft);
}
.cred-row:last-child { border-bottom: 0; }
.cred-row:nth-child(odd) { background: #fbfaf6; }
</style>
