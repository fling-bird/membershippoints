<script setup>
import { useRouter } from 'vue-router'
import { navigationError } from './auth'
const router = useRouter()
import { dateZhCN, zhCN } from 'naive-ui'
import { themeOverrides } from './theme'
</script>

<template>
  <n-config-provider :locale="zhCN" :date-locale="dateZhCN" :theme-overrides="themeOverrides">
    <n-message-provider>
      <n-dialog-provider>
        <n-alert v-if="navigationError" type="error" style="margin:16px" role="alert">
          {{ navigationError.message }}
          <n-button text type="primary" @click="router.push(navigationError.path)">重试</n-button>
        </n-alert>
        <router-view />
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>
