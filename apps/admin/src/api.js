const API = import.meta.env?.VITE_API_URL || 'http://localhost:8000'

export function points(value) {
  return `${Number(value || 0).toLocaleString('zh-CN')} 积分`
}

export function number(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

export function signed(value) {
  const n = Number(value || 0)
  return `${n > 0 ? '+' : ''}${n.toLocaleString('zh-CN')}`
}

function toDate(value) {
  return new Date(value + (String(value).includes('Z') || String(value).includes('+') ? '' : 'Z'))
}

export function fmt(value) {
  if (!value) return '-'
  return toDate(value).toLocaleString('zh-CN', { hour12: false })
}

export function fmtDate(value) {
  if (!value) return '-'
  return toDate(value).toLocaleDateString('zh-CN')
}

export function expiry(value) {
  if (!value) return { text: '未设置', type: 'default' }
  const days = Math.ceil((toDate(value) - Date.now()) / 86400000)
  if (days <= 0) return { text: `已到期 ${fmtDate(value)}`, type: 'error' }
  return { text: days <= 3 ? `剩 ${days} 天 ${fmtDate(value)}` : fmtDate(value), type: days <= 3 ? 'warning' : 'success' }
}

export function percent(part, whole) {
  if (!whole) return 0
  return Math.min(100, Math.round((Number(part || 0) / Number(whole)) * 100))
}

export const statusText = {
  SUBMITTED: '待审核',
  APPROVED: '已批准',
  REJECTED: '已退回',
  AVAILABLE: '待领取',
  CLAIMED: '计时中',
  COMPLETED: '已完成',
  EXPIRED: '已过期',
  CANCELLED: '已取消',
  ACTIVE: '启用',
  DISABLED: '停用',
  DRAFT: '草稿',
  PUBLISHED: '已发布',
  PAUSED: '已暂停',
  REGULAR: '常规',
  DECAY: '衰减',
}

export const ledgerText = {
  CHECKIN_ISSUE: '任务积分',
  REDEEM_FREEZE: '兑换冻结',
  REDEEM_RETURN: '兑换退回',
  REDEEM_COMPLETE: '兑换完成',
  ADJUSTMENT: '人工调整',
  DAILY_SIGNIN: '每日签到',
  RENEWAL_FEE: '账号续费',
}

export const auditText = {
  MACHINE_APPLICATION_HANDLED:'处理开通申请',FAQ_CREATED:'新建常见问题',FAQ_UPDATED:'更新常见问题',ANNOUNCEMENT_CREATED:'新建公告',ANNOUNCEMENT_UPDATED:'更新公告',FEEDBACK_HANDLED:'处理会员反馈',SERVICE_POLICY_UPDATED:'更新积分商城设置',REDEMPTION_PRODUCT_CREATED:'新增商城商品',REDEMPTION_PRODUCT_UPDATED:'编辑商城商品',CLIENT_RELEASE_CREATED:'新建客户端版本',CLIENT_RELEASE_UPDATED:'更新客户端发布',
  CUSTOMER_CREATED: '新建会员',
  CUSTOMER_UPDATED: '编辑会员',
  CUSTOMER_PII_VIEWED: '查看敏感信息',
  BATCH_ACCOUNTS_CREATED: '批量开户',
  ACCOUNT_CREATED: '创建账号',
  ACCOUNT_STATUS_CHANGED: '账号启停',
  ACCOUNT_PASSWORD_RESET: '重置密码',
  ACCOUNT_PASSWORD_VIEWED: '查看账号密码',
  ACCOUNT_RENEWED: '会员续费',
  ACCOUNT_EXTENDED: '手动延期',
  MEMBERSHIP_SETTINGS_UPDATED: '更新签到与续费设置',
  ACCOUNT_PLAN_SWITCHED: '切换方案',
  ACCOUNTS_BATCH_ENABLE: '批量启用',
  ACCOUNTS_BATCH_DISABLE: '批量停用',
  ACCOUNTS_BATCH_SWITCH_PLAN: '批量切换方案',
  ACCOUNTS_BATCH_RESET_PASSWORD: '批量重置密码',
  DEVICE_UNBOUND: '解绑设备',
  CLIENT_LOGIN: '会员登录',
  ADMIN_LOGIN: '管理员登录',
  ADMIN_PASSWORD_RESET: '重置管理员密码',
  POOL_CONFIG_UPDATED: '更新任务池补货策略',
  POOL_REPLENISHED: '手动补货',
  POOL_ORDERS_REMOVED: '下架池中订单',
  TASK_CONFIG_UPDATED: '更新统一任务配置',
  PLAN_CREATED: '创建方案',
  PLAN_PUBLISHED: '发布方案',
  PLAN_PAUSED: '暂停方案',
  TASK_CANCELLED: '取消任务',
  ADMIN_CREATED: '新增管理员',
  ADMIN_STATUS_CHANGED: '管理员启停',
  POINTS_ADJUSTED: '调整积分',
  DATA_EXPORTED: '导出数据',
  POINTS_ADJUSTMENT_REQUESTED: '提交积分调整',
  REDEMPTION_APPROVED: '批准兑换',
  REDEMPTION_REJECTED: '退回兑换',
  REDEMPTION_COMPLETED: '登记兑换完成',
}

export function qs(params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== '') search.set(key, value)
  })
  const text = search.toString()
  return text ? `?${text}` : ''
}

let refreshPromise = null
async function refreshSession() {
  if (!refreshPromise) {
    const credential = localStorage.getItem('admin_refresh_token')
    refreshPromise = (async () => {
      if (!credential) return false
      const response = await fetch(`${API}/admin/auth/refresh`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({refresh_token:credential})})
      if (response.status >= 500) throw new Error('服务暂不可用，请稍后重试')
      if (!response.ok) return false
      const session = await response.json()
      if (localStorage.getItem('admin_refresh_token') !== credential) return Boolean(localStorage.getItem('admin_token'))
      localStorage.setItem('admin_token',session.access_token)
      localStorage.setItem('admin_refresh_token',session.refresh_token)
      return true
    })().finally(() => { refreshPromise = null })
  }
  return refreshPromise
}
function expiredSession() {
  localStorage.removeItem('admin_token'); localStorage.removeItem('admin_refresh_token'); localStorage.removeItem('admin_me')
  if (!window.location.pathname.includes('/login')) window.location.assign('/login')
}
export async function request(path, options = {}, retried = false) {
  const sessionId = localStorage.getItem('admin_session_id')
  const assertSession = () => {
    if (localStorage.getItem('admin_session_id') !== sessionId) throw new Error('登录已切换，请重新操作')
  }
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
  const token = localStorage.getItem('admin_token')
  if (token) headers.Authorization = `Bearer ${token}`
  const response = await fetch(`${API}${path}`, { ...options, headers })
  assertSession()
  if (response.status === 401 && path !== '/admin/auth/refresh' && path !== '/admin/auth/login') {
    if (!retried) {
      const renewed = await refreshSession()
      assertSession()
      if (renewed) return request(path, options, true)
    }
    expiredSession()
    throw new Error('登录已失效，请重新登录')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({})), detail = data.detail
    const error = new Error((Array.isArray(detail) ? detail.map(item => item.msg).join('；') : detail?.message || detail) || '请求失败')
    error.status = response.status; error.code = detail?.code
    throw error
  }
  const data = response.status === 204 ? null : await response.json()
  assertSession()
  return data
}

export async function fetchAll(path, params = {}) {
  const items = []
  let page = 1
  while (true) {
    const data = await request(`${path}${qs({ ...params, page, page_size: 500 })}`)
    items.push(...(data.items || []))
    if (!data.total || items.length >= data.total || !(data.items || []).length) break
    page += 1
  }
  return items
}

export async function downloadCsv(filename, columns, rows) {
  await request('/admin/exports', { method: 'POST', body: JSON.stringify({ name: filename.replace(/\.csv$/, '').slice(0, 64), rows: rows.length }) })
  const escape = (value) => {
    const text = value === null || value === undefined ? '' : String(value)
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  const lines = [columns.map(col => escape(col.title)).join(',')]
  rows.forEach(row => lines.push(columns.map(col => escape(col.value(row))).join(',')))
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8' }))
  link.download = filename.endsWith('.csv') ? filename : `${filename}.csv`
  link.click()
  URL.revokeObjectURL(link.href)
}

// Keep the operation identity across lost responses and page reloads.
export async function mutate(path, body, method='POST') {
  const serialized=JSON.stringify(body)
  const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(method+path+serialized))
  const storage='admin_operation:'+Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('')
  const key=sessionStorage.getItem(storage)||crypto.randomUUID()
  sessionStorage.setItem(storage,key)
  const result=await request(path,{method,headers:{'Idempotency-Key':key},body:serialized})
  sessionStorage.removeItem(storage)
  return result
}
