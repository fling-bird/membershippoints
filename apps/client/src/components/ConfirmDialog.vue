<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
const props = defineProps({ show: Boolean, busy: Boolean, title: String, disabled: Boolean, confirmText: { type: String, default: '确认申请' } })
const emit = defineEmits(['cancel', 'confirm'])
const dialog = ref(null)
let previousFocus
watch(() => props.show, async show => {
  await nextTick()
  if (show && !dialog.value.open) { previousFocus = document.activeElement; dialog.value.showModal() }
  else if (!show && dialog.value.open) { dialog.value.close(); previousFocus?.focus?.() }
})
function cancel() { if (!props.busy) emit('cancel') }
onBeforeUnmount(() => { dialog.value?.close(); previousFocus?.focus?.() })
</script>
<template>
  <dialog ref="dialog" class="confirm-dialog" aria-labelledby="confirm-title" @cancel.prevent="cancel">
    <h2 id="confirm-title">{{ title }}</h2>
    <div class="confirm-content"><slot /></div>
    <div class="confirm-actions">
      <button class="cancel-button" :disabled="busy" autofocus @click="cancel">取消</button>
      <button :disabled="busy || disabled" @click="emit('confirm')">{{ busy ? '正在提交…' : confirmText }}</button>
    </div>
  </dialog>
</template>
<style scoped>
.confirm-dialog { box-sizing:border-box; width:480px; max-width:calc(100vw - 32px); max-height:calc(100vh - 48px); overflow:auto; border:1px solid #dce4e0; border-radius:16px; padding:24px; background:#fff; color:#18352b; }
.confirm-dialog::backdrop { background:rgba(23,46,40,.4); }
.confirm-dialog h2 { margin:0 0 16px; font-size:20px; line-height:28px; font-weight:600; }
.confirm-content { font-size:14px; line-height:20px; }
.confirm-actions { display:flex; justify-content:flex-end; gap:12px; margin-top:24px; }
.confirm-actions button { padding:8px 12px; }
.cancel-button { background:#eef1f5; color:#334155; }
button:focus-visible { outline:2px solid #168f5d; outline-offset:2px; }
</style>
