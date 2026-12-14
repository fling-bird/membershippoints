import { computed, ref } from 'vue'
import { request } from './api'

export const navigationError = ref(null)

export const token = ref(localStorage.getItem('admin_token') || '')
let cachedMe = null
try { cachedMe = JSON.parse(localStorage.getItem('admin_me') || 'null') } catch { localStorage.removeItem('admin_me') }
export const me = ref(cachedMe)

export const isAuthed = computed(() => Boolean(token.value))

export function can(permission) {
  return Boolean(me.value?.permissions?.includes('*') || me.value?.permissions?.includes(permission))
}

export function persistSession(result) {
  navigationError.value = null
  localStorage.setItem('admin_session_id', crypto.randomUUID())
  lastChecked = 0
  token.value = result.access_token
  me.value = result.user
  localStorage.setItem('admin_token', result.access_token)
  localStorage.setItem('admin_refresh_token', result.refresh_token)
  localStorage.setItem('admin_me', JSON.stringify(result.user))
}

export function signOut() {
  navigationError.value = null
  localStorage.removeItem('admin_session_id')
  lastChecked = 0
  token.value = ''
  me.value = null
  localStorage.removeItem('admin_token')
  localStorage.removeItem('admin_refresh_token')
  localStorage.removeItem('admin_me')
}

let lastChecked = 0
export async function ensureMe() {
  if (!token.value) return null
  if (me.value && Date.now() - lastChecked < 60000) return me.value
  me.value = await request('/admin/me')
  lastChecked = Date.now()
  localStorage.setItem('admin_me', JSON.stringify(me.value))
  return me.value
}
