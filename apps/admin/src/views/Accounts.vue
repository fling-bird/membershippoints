<script setup>
import AccountTable from '../components/AccountTable.vue'
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <div class="eyebrow">会员运营</div>
        <h1>会员账号</h1>
        <p>同一会员的账号按编号连续排列。勾选后可以批量启停或重置密码；点账号查看任务、积分和流水。</p>
      </div>
    </div>
    <AccountTable />
  </div>
</template>
