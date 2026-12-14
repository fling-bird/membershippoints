import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'

const clientRoot = fileURLToPath(new URL('.', import.meta.url))
const productionApi = 'https://domainexample.com'

export default defineConfig(({ command, mode }) => {
  const env = { ...loadEnv(mode, clientRoot, ''), ...process.env }
  const localMode = mode === 'test' || mode === 'development'
  const apiUrl = env.VITE_API_URL?.trim() || (localMode ? 'http://localhost:8000' : productionApi)
  if (command === 'build') {
    let url
    try { url = new URL(apiUrl) } catch { throw new Error('客户端 API 地址无效，请检查 VITE_API_URL。') }
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
      throw new Error('客户端 API 必须是 HTTP(S) 地址，且不能包含凭据。')
    }
    if (mode !== 'test' && (url.protocol !== 'https:' || ['localhost', '127.0.0.1', '::1', '[::1]'].includes(url.hostname))) {
      throw new Error('正式客户端禁止使用本机或非 HTTPS API 地址。')
    }
  }
  return {
    plugins: [vue()],
    define: { 'import.meta.env.VITE_API_URL': JSON.stringify(apiUrl) },
    server: { port: 5174, strictPort: true },
  }
})
