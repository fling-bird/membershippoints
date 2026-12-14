<script setup>
import {computed,ref,useId,onMounted,onBeforeUnmount} from 'vue'
const props=defineProps({modelValue:String,options:{type:Array,required:true},label:{type:String,required:true}})
const emit=defineEmits(['update:modelValue'])
const id=useId(),root=ref(null),trigger=ref(null),open=ref(false),active=ref(0)
const selected=computed(()=>props.options.find(x=>x.value===props.modelValue))
function show(){active.value=Math.max(0,props.options.findIndex(x=>x.value===props.modelValue));open.value=true}
function choose(index){const item=props.options[index];if(!item)return;emit('update:modelValue',item.value);open.value=false;trigger.value?.focus()}
function keydown(event){
 if(['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key)){
  event.preventDefault()
  if(!open.value){show();return}
  if(event.key==='ArrowDown')active.value=(active.value+1)%props.options.length
  else if(event.key==='ArrowUp')active.value=(active.value-1+props.options.length)%props.options.length
  else if(event.key==='Home')active.value=0
  else if(event.key==='End')active.value=props.options.length-1
  else choose(active.value)
 }else if(event.key==='Escape'){event.preventDefault();open.value=false}
 else if(event.key==='Tab')open.value=false
}
function outside(event){if(!root.value?.contains(event.target))open.value=false}
onMounted(()=>document.addEventListener('pointerdown',outside))
onBeforeUnmount(()=>document.removeEventListener('pointerdown',outside))
</script>
<template>
<div ref="root" class="app-select" @focusout="event=>{if(!root?.contains(event.relatedTarget))open=false}">
 <button ref="trigger" type="button" class="select-trigger" role="combobox" aria-haspopup="listbox" :aria-label="label" :aria-expanded="open" :aria-controls="id" :aria-activedescendant="open ? `${id}-${active}` : undefined" @click="open ? open=false : show()" @keydown="keydown"><span>{{selected?.label || '请选择'}}</span><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
 <ul v-if="open" :id="id" role="listbox" :aria-label="label" class="select-options"><li v-for="(item,index) in options" :id="`${id}-${index}`" :key="item.value" role="option" :aria-selected="item.value===modelValue" :class="{highlighted:index===active,selected:item.value===modelValue}" @pointermove="active=index" @mousedown.prevent @click="choose(index)"><span>{{item.label}}</span><span v-if="item.value===modelValue" aria-hidden="true">✓</span></li></ul>
</div>
</template>
<style scoped>
.app-select{position:relative;width:100%;min-width:0}
.app-select .select-trigger{display:flex;justify-content:space-between;width:100%;min-height:40px;padding:8px 12px;border:1px solid var(--border);border-radius:8px;background:white;color:#304540;font-size:14px;line-height:20px;font-weight:400;text-align:left}
.app-select .select-trigger:hover{background:#f5f8f6;border-color:#7ac3ae}
.select-options{position:absolute;top:calc(100% + 4px);left:0;right:0;z-index:60;list-style:none;margin:0;padding:4px;border:1px solid var(--border);border-radius:8px;background:white;box-shadow:0 8px 24px #173e3320;max-height:240px;overflow:auto}
.select-options li{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 12px;border-radius:4px;cursor:pointer;font-size:14px;line-height:20px;color:#304540}
.select-options li.highlighted{background:#eaf4ef}
.select-options li.selected{color:var(--green);font-weight:600}
</style>
