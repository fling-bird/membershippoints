<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { request } from '../api'
import { persistSession } from '../auth'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const message = ref('')
const form = reactive({ username: 'admin', password: '' })

async function signIn() {
  loading.value = true
  message.value = ''
  try {
    const result = await request('/admin/auth/login', { method: 'POST', body: JSON.stringify(form) })
    persistSession(result)
    router.replace(route.query.redirect || '/')
  } catch (error) {
    message.value = error.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="login-shell">
    <section class="login-art">
      <div class="brand-mark">积</div>
      <div>
        <h2>每一笔发放的积分，<br />都要看得见、管得住。</h2>
        <p>进行中任务、累计净发放和待兑换积分集中在一处。开户、调整、兑换全程留痕。</p>
      </div>
      <small style="color:#5f6b84; letter-spacing:0.14em">MEMBER POINTS · OPERATIONS CONSOLE</small>
    </section>
    <section class="login-panel">
      <form class="login-card" @submit.prevent="signIn">
        <div class="brand-mark">积</div>
        <h1>登录运营台</h1>
        <p>使用管理员账号登录，权限按角色自动生效。</p>
        <n-form-item label="管理员账号" :show-feedback="false" style="margin-bottom:16px">
          <n-input v-model:value="form.username" size="large" autocomplete="username" placeholder="请输入账号" />
        </n-form-item>
        <n-form-item label="密码" :show-feedback="false" style="margin-bottom:24px">
          <n-input v-model:value="form.password" size="large" type="password" show-password-on="click" autocomplete="current-password" placeholder="请输入密码" />
        </n-form-item>
        <n-button type="primary" size="large" block attr-type="submit" :loading="loading">进入控制台</n-button>
        <n-alert v-if="message" type="error" style="margin-top:16px">{{ message }}</n-alert>
      </form>
    </section>
  </main>
</template>
