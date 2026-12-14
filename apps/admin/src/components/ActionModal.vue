<script setup>
defineProps({ show: Boolean, title: String, confirmText: { type: String, default: '确认' }, busy: Boolean, disabled: Boolean, error: String })
const emit = defineEmits(['cancel', 'confirm'])
</script>

<template>
  <n-modal :show="show" preset="card" :title="title" class="action-modal" :style="{ width: '600px', maxWidth: 'calc(100vw - 32px)' }" :mask-closable="!busy" :close-on-esc="!busy" :closable="!busy" :bordered="false" @update:show="value => { if (!value && !busy) emit('cancel') }">
    <div class="body-6"><slot /></div>
    <n-alert v-if="error" type="error" class="action-error" role="alert">{{ error }}</n-alert>
    <template #footer>
      <n-space justify="end" :size="12">
        <n-button :disabled="busy" @click="emit('cancel')">取消</n-button>
        <n-button type="primary" :disabled="disabled || busy" @click="emit('confirm')">{{ busy ? '正在保存…' : confirmText }}</n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<style scoped>
.action-modal { border-radius: 16px; }
.body-6 { font-size: 14px; line-height: 20px; font-weight: 400; text-wrap: pretty; }
.action-error { margin-top: 16px; }
</style>
