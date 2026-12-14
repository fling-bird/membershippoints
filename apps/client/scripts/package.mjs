import { spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { delimiter, resolve } from 'node:path'

const args = process.argv.slice(2)
let mode = 'prod'
const forwarded = []
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--mode') mode = args[++i]
  else if (args[i].startsWith('--mode=')) mode = args[i].slice(7)
  else forwarded.push(args[i])
}
if (!['test', 'prod'].includes(mode)) {
  console.error('打包模式仅支持 --mode test 或 --mode prod。')
  process.exit(1)
}
const root = fileURLToPath(new URL('../', import.meta.url))
const env = { ...process.env }
// npm inherits the current shell, which may not have loaded Rust's env file.
const pathKey = Object.keys(env).find(key => key.toLowerCase() === 'path') || 'PATH'
const cargoBin = resolve(env.CARGO_HOME || resolve(homedir(), '.cargo'), 'bin')
env[pathKey] = [env[pathKey], cargoBin].filter(Boolean).join(delimiter)
const helpOnly = forwarded.includes('--help') || forwarded.includes('-h')
if (!helpOnly) {
  for (const command of ['cargo', 'rustc']) {
    const check = spawnSync(command, ['--version'], { env, encoding: 'utf8' })
    if (check.error || check.status !== 0) {
      console.error(`无法使用 Rust 工具 ${command}，暂时不能生成桌面安装包。`)
      console.error('请按 https://rustup.rs 安装 Rust stable，然后重新运行打包命令。')
      console.error('已安装时，请检查 CARGO_HOME 和 PATH，并运行 cargo --version、rustc --version 确认工具链可用。')
      if (check.stderr?.trim()) console.error(check.stderr.trim())
      process.exit(1)
    }
  }
}
const config = mode === 'test'
  ? JSON.parse(readFileSync(new URL('../src-tauri/tauri.local-test.conf.json', import.meta.url), 'utf8'))
  : {}
// Platform scripts choose the bundles; keep the test identity and signing settings.
if (config.bundle) delete config.bundle.targets
config.build = { ...config.build, beforeBuildCommand: `npm run build -- --mode ${mode}` }
const require = createRequire(import.meta.url)
const cli = require.resolve('@tauri-apps/cli/tauri.js')
const result = spawnSync(process.execPath, [cli, 'build', ...forwarded, '--config', JSON.stringify(config)], {
  cwd: root, stdio: 'inherit', env,
})
if (result.error) console.error(result.error.message)
process.exit(result.status ?? 1)
