<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { number, percent, request, points } from '../api'
import { chartPalette } from '../theme'
import EChart from '../components/EChart.vue'
import KpiCard from '../components/KpiCard.vue'

const router = useRouter()
const loading = ref(false)
const error = ref('')
const granularity = ref('day')
const overview = ref({})
const trend = ref({ items: [] })

const trendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { top: 0, right: 0, data: ['发放积分', '兑换完成'] },
  grid: { left: 16, right: 16, top: 36, bottom: 8, containLabel: true },
  xAxis: { type: 'category', data: trend.value.items.map(item => item.bucket), boundaryGap: false },
  yAxis: { type: 'value' },
  series: [
    { name: '发放积分', type: 'line', smooth: true, symbol: 'none', areaStyle: { opacity: 0.08 }, data: trend.value.items.map(item => item.issued_points) },
    { name: '兑换完成', type: 'line', smooth: true, symbol: 'none', data: trend.value.items.map(item => item.redeemed_points) },
  ],
}))

const structureOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}<br/>{c} ({d}%)' },
  legend: { bottom: 0 },
  series: [{
    type: 'pie',
    radius: ['48%', '72%'],
    center: ['50%', '44%'],
    label: { formatter: '{b}\n{d}%' },
    data: [
      { name: '已兑换', value: overview.value.redeemed_points || 0 },
      { name: '可用', value: overview.value.available_points || 0 },
      { name: '冻结', value: overview.value.frozen_points || 0 },
    ],
  }],
}))

const structure = computed(() => {
  const o = overview.value
  const total = (o.redeemed_points || 0) + (o.available_points || 0) + (o.frozen_points || 0) + (o.unissued_points || 0)
  return [
    { label: '已兑换', value: o.redeemed_points || 0, color: '#6f7f99' },
    { label: '可用', value: o.available_points || 0, color: '#e3b55f' },
    { label: '冻结', value: o.frozen_points || 0, color: '#4fa3a5' },
  ].map(item => ({ ...item, share: total ? (item.value / total) * 100 : 0 }))
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [o, t] = await Promise.all([
      request('/admin/stats/overview'),
      request(`/admin/stats/trend?granularity=${granularity.value}&span=${granularity.value === 'day' ? 30 : 12}`),
    ])
    overview.value = o
    trend.value = t
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <div class="eyebrow">概览</div>
        <h1>运营概览</h1>
        <p>查看积分发放、兑换和任务执行情况；库存与补货状态请查看任务池看板。</p>
      </div>
      <n-space>
        <n-radio-group v-model:value="granularity" size="small" @update:value="load">
          <n-radio-button value="day">近 30 天</n-radio-button>
          <n-radio-button value="month">近 12 个月</n-radio-button>
        </n-radio-group>
        <n-button @click="load" :loading="loading">刷新</n-button>
      </n-space>
    </div>
    <n-alert v-if="error" type="error" style="margin-bottom:16px">{{ error }}</n-alert>

    <section class="hero">
      <div class="hero-main">
        <small>累计净发放积分</small>
        <b>{{ number(overview.issued_points) }}</b>
        <span>固定积分任务，无月度及累计额度限制</span>
      </div>
      <div class="hero-side">
        <div class="hero-bar">
          <i v-for="item in structure" :key="item.label" :style="{ width: `${item.share}%`, background: item.color }" />
        </div>
        <div class="hero-legend">
          <div v-for="item in structure" :key="item.label">
            <small><i :style="{ background: item.color }" />{{ item.label }}</small>
            <b>{{ number(item.value) }}</b>
          </div>
        </div>
      </div>
    </section>

    <div class="kpi-grid">
      <KpiCard label="待兑换" :value="overview.pending_redeem_points" :hint="`可用 ${points(overview.available_points)} · 冻结 ${points(overview.frozen_points)}`" tone="gold" />
      <KpiCard label="已兑换" :value="overview.redeemed_points" hint="已完成线下兑换登记" tone="brand" />
      <KpiCard label="本月已发放" :value="overview.month_issued_points" hint="按上海时区自然月" tone="teal" />
      <KpiCard label="7 日活跃账号" :value="overview.active_accounts_7d" :as-points="false" hint="近 7 天完成过任务" />
    </div>
    <div class="kpi-grid" style="margin-top:16px">
      <KpiCard label="进行中任务" :value="overview.active_tasks" :as-points="false" />
      <KpiCard label="到期待入账" :value="overview.pending_settlement_tasks" :as-points="false" />
      <KpiCard label="今日完成" :value="overview.today_completed_tasks" :as-points="false" />
      <KpiCard label="会员账号" :value="overview.accounts" :as-points="false" />
    </div>
    <div class="chart-grid">
      <n-card title="积分发放趋势">
        <EChart :option="trendOption" />
      </n-card>
      <n-card title="已发放积分构成">
        <EChart :option="structureOption" />
      </n-card>
    </div>
    <div style="margin-top:16px">
      <n-card title="今天要处理">
        <div class="todo-list todo-row">
          <div class="todo-item">
            <div><b>待审核兑换</b><div class="muted">{{ overview.pending_redemptions || 0 }} 笔</div></div>
            <n-button text type="primary" @click="router.push('/redemptions')">去处理</n-button>
          </div>
          <div class="todo-item">
            <div><b>到期待入账任务</b><div class="muted">{{ overview.pending_settlement_tasks || 0 }} 个</div></div>
            <n-button text type="primary" @click="router.push('/accounts')">去查看</n-button>
          </div>

        </div>
      </n-card>
    </div>
  </div>
</template>

<style scoped>
.hero {
  display: grid;
  grid-template-columns: minmax(280px, 1fr) 1.4fr;
  gap: 32px;
  align-items: center;
  padding: 28px 32px;
  margin-bottom: 16px;
  border-radius: 16px;
  color: #e8ecf4;
  background:
    radial-gradient(circle at 92% -20%, rgba(227, 181, 95, 0.22), transparent 45%),
    linear-gradient(140deg, #18305a, #0f1b2f 70%);
}
.hero-main { display: grid; gap: 8px; }
.hero small { color: #8f9bb3; font-size: 13px; }
.hero-main b {
  font-family: var(--mono);
  font-size: 40px;
  font-weight: 500;
  letter-spacing: -0.02em;
  color: #f3d9a4;
}
.hero-main span { color: #aeb8cc; font-size: 13px; }
.hero-bar {
  display: flex;
  height: 12px;
  border-radius: 999px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.08);
}
.hero-bar i { display: block; height: 100%; transition: width 0.6s ease; }
.hero-legend { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 18px; }
.hero-legend > div { display: grid; gap: 6px; }
.hero-legend small { display: flex; align-items: center; gap: 6px; }
.hero-legend small i { width: 8px; height: 8px; border-radius: 2px; }
.hero-legend b { font-family: var(--mono); font-weight: 500; font-size: 18px; }
.todo-row { grid-template-columns: repeat(3, 1fr); }
@media (max-width: 960px) {
  .hero { grid-template-columns: 1fr; }
}
</style>
