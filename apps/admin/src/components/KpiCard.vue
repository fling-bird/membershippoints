<script setup>
import { number } from '../api'

defineProps({
  label: String,
  value: { type: [Number, String], default: 0 },
  hint: String,
  tone: { type: String, default: 'ink' },
  asPoints: { type: Boolean, default: true },
})
</script>

<template>
  <div class="kpi" :class="tone">
    <small>{{ label }}</small>
    <div class="value">
      <b>{{ typeof value === 'string' ? value : number(value) }}</b>
      <span v-if="asPoints">积分</span>
    </div>
    <em v-if="hint">{{ hint }}</em>
  </div>
</template>

<style scoped>
.kpi {
  position: relative;
  padding: 18px 20px;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 14px;
  overflow: hidden;
}
.kpi::before {
  content: "";
  position: absolute;
  left: 0;
  top: 18px;
  bottom: 18px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--line);
}
.kpi.gold::before { background: var(--gold); }
.kpi.brand::before { background: var(--primary); }
.kpi.teal::before { background: var(--teal); }
small {
  display: block;
  color: var(--muted);
  font-size: 13px;
}
.value {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 10px 0 6px;
}
b {
  font-family: var(--mono);
  font-size: 26px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  line-height: 1.15;
}
.kpi.gold b { color: var(--gold); }
.kpi.brand b { color: var(--primary); }
.value span { color: var(--muted); font-size: 13px; }
em {
  font-style: normal;
  color: var(--muted);
  font-size: 12px;
}
</style>
