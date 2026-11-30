import { defineConfig } from '@playwright/test'
import path from 'path'
import fs from 'fs'

/**
 * **@live 档** e2e 配置 ✓ ✓ —— **真模型** ✓ ✓
 *
 * ## 这一档跑什么 ✓
 *
 * **接上真模型跑一次完整评分** ✓ ✓
 * → 提交 → SSE 进度 → 报告四块 ✓ ✓。
 *
 * ## 为什么单独一个配置 ✓ ✓
 *
 * ⚠️ **快档的后端指着桩模型** ✓ ✓ → 那一档**测不出「真模型接得上吗」** ✓ ✗
 * → V3.1 在这里翻过车 ✓ ✓ —— 桩模型让链路「跑得通」✓ ✓，**真模型才让它「跑得对」** ✓ ✓
 * → MiniMax-M2.7 的 `<think>` 块把 JSON 提取打坏 ✓ ✓
 * → **结构化每次都失败并静默降级成规则匹配** ✓ ✗（不报错、不警告 ✓ ✗ → 只是结果更粗 ✓ ✗）
 * → **桩模型一个都测不出来** ✓ ✓。
 *
 * ## 怎么跑 ✓
 *
 * ⚠️ **要先有真 key** ✓ ✓ —— `.env` 里的 `OPENAI_API_KEY` ✓ ✓；
 * ⚠️ **慢** ✓ ✓ —— 真模型几十秒 ✓ ✓；
 * ⚠️ **不进 CI** ✓ ✓ —— CI 里没有真 key ✓ ✗ → 也**不该**有 ✓ ✓。
 *
 * ```bash
 * npm run test:e2e:live
 * ```
 */
const ROOT = path.resolve(__dirname, '..')
const BACKEND = path.join(ROOT, 'backend')
/**
 * ⚠️ **venv 可能压根不存在** ✓ ✓ —— **CI 上就没有** ✓ ✗
 *
 * → workflow 是 `pip install -r backend/requirements.txt` ✓ ✓
 *   → 依赖装进了**系统 Python** ✓ ✓ → **没有建 venv** ✓ ✗
 * → 而这里原来**写死** `backend/.venv/bin/python` ✗
 *   → CI 上：`/home/runner/.../backend/.venv/bin/python: not found` ✗
 *   → `Exit code: 127` ✗ → **e2e 整个 job 挂掉** ✗
 *
 * → 所以：**有 venv 就用 venv** ✓ ✓，**没有就退回系统 python** ✓ ✓
 *   → 本机（Windows）→ venv ✓ ✓ → 跟以前一样 ✓ ✓
 *   → CI（Linux）→ 系统 python ✓ ✓ → 依赖**已经装在那儿了** ✓ ✓
 */
const VENV_PYTHON = process.platform === 'win32'
  ? path.join(BACKEND, '.venv', 'Scripts', 'python.exe')
  : path.join(BACKEND, '.venv', 'bin', 'python')

const PYTHON = fs.existsSync(VENV_PYTHON)
  ? VENV_PYTHON
  : (process.platform === 'win32' ? 'python' : 'python3')

export const LIVE_BACKEND_PORT = 8010
export const LIVE_FRONTEND_PORT = 3100
export const LIVE_BASE_URL = `http://localhost:${LIVE_FRONTEND_PORT}`

export default defineConfig({
  testDir: './e2e',
  // ⚠️ **只跑 live 那一个** ✓ ✓ —— 其余的快档跑 ✓ ✓
  testMatch: '**/live.spec.ts',
  timeout: 240_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],

  use: {
    baseURL: LIVE_BASE_URL,
    channel: process.env.E2E_BROWSER_CHANNEL
      ?? (process.platform === 'win32' ? 'msedge' : undefined),
    viewport: { width: 1440, height: 1000 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure'
  },

  projects: [{ name: 'live' }],

  webServer: [
    {
      // ---- 后端（**真模型** ✓ —— 不覆盖任何 LLM 环境变量 ✓）----
      command: `"${PYTHON}" -m uvicorn app.main:app --port ${LIVE_BACKEND_PORT}`,
      cwd: BACKEND,
      url: `http://127.0.0.1:${LIVE_BACKEND_PORT}/health`,
      // ⚠️ **优先用已经在跑的** ✓ ✓ —— 本机开发时那个是开着 ✓ ✓
      reuseExistingServer: true,
      timeout: 60_000,
      stdout: 'pipe',
      stderr: 'pipe'
    },
    {
      // ---- 前端 ----
      command: 'npx vite --bypass-lock',
      cwd: path.resolve(__dirname),
      url: LIVE_BASE_URL,
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        VITE_DEV_PORT: String(LIVE_FRONTEND_PORT),
        VITE_API_TARGET: `http://127.0.0.1:${LIVE_BACKEND_PORT}`
      },
      stdout: 'pipe',
      stderr: 'pipe'
    }
  ],

  globalSetup: './e2e/global-setup.ts'
})
