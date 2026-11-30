import { defineConfig } from '@playwright/test'
import path from 'path'

/**
 * **快档** e2e 配置 ✓ ✓
 *
 * ## 这一档跑什么 ✓
 *
 * 8 个页面 + 主链路（提交 → 进度 → 报告）✓ ✓
 * → **不调真模型** ✓ ✓ → **不花钱、不慢、结果确定** ✓ ✓。
 *
 * ## 为什么后端要另起一个 ✓ ✓
 *
 * ⚠️ **不能复用现役的 8010** ✓ ✗ —— 它指着**真模型** ✓ ✗
 * → e2e 打真模型 = 慢 + 烧钱 + 模型抽风就红 ✓ ✗。
 * → 所以这里自起一个 **8011** ✓ ✓，`OPENAI_BASE_URL` 指向**本地桩模型** ✓ ✓
 * → **接口是真的，只有模型是假的** ✓ ✓。
 *
 * ⚠️ **前端也要另起（3110）** ✓ ✗ —— 现役的 3100 **代理的是 8010** ✓ ✗
 * → 复用它 = 打真模型 ✓ ✗。
 *
 * | 服务 | e2e 用 | 现役 | 为什么不能复用 |
 * |---|---|---|---|
 * | 桩 LLM | 8099 | — | 新起 |
 * | 后端 | 8011 | 8010 | 8010 指着真模型 |
 * | 前端 | 3110 | 3000 / 3100 | 3100 代理 8010 |
 *
 * ## @live 那档在另一个配置里 ✓ ✓
 *
 * → `playwright.live.config.ts` ✓ ✓（真模型 ✓ —— 那个**要人盯着** ✓ ✓）。
 * → 本文件**明确排除** `live.spec.ts` ✓ ✓。
 */
const ROOT = path.resolve(__dirname, '..')
const BACKEND = path.join(ROOT, 'backend')

/**
 * ⚠️ **venv 的可执行文件**两套路径 ✓ ✓ —— Windows 是 `.venv\Scripts\` ✓ ✓
 * → Linux（CI ✓ ✓）是 `.venv/bin/` ✓ ✗ → 写死 Windows 路径 **CI 必挂** ✓ ✗。
 */
const PYTHON = process.platform === 'win32'
  ? path.join(BACKEND, '.venv', 'Scripts', 'python.exe')
  : path.join(BACKEND, '.venv', 'bin', 'python')

/**
 * ⚠️ **浏览器** ✓ ✓
 *
 * - 本机（Windows ✓ ✓）→ **系统 Edge** ✓ ✓ → **不用下浏览器** ✓ ✓
 * - CI（Linux ✓ ✓）→ **没有 Edge** ✓ ✗ → 用 Playwright 自带的 chromium ✓ ✓
 *   （CI 里跑 `npx playwright install --with-deps chromium` ✓ ✓）
 */
const BROWSER_CHANNEL = process.env.E2E_BROWSER_CHANNEL
  ?? (process.platform === 'win32' ? 'msedge' : undefined)

export const STUB_PORT = 8099
export const BACKEND_PORT = 8011
export const FRONTEND_PORT = 3110
export const BASE_URL = `http://localhost:${FRONTEND_PORT}`

export default defineConfig({
  testDir: './e2e',
  // ⚠️ **live 那档不在这里跑** ✓ ✓ —— 它要真模型 ✓ ✗ → 另一个配置 ✓ ✓
  testIgnore: '**/live.spec.ts',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list']],

  use: {
    baseURL: BASE_URL,
    // ⚠️ **用系统 Edge** ✓ ✓ —— 跟 `exp/*.mjs` 一致 ✓ ✓
    // → **不用下浏览器** ✓ ✓ → 本机立刻能跑 ✓ ✓
    // → （真机验是硬规矩 ✓ ✓ —— jsdom 测不出「生效了但看不见」✓ ✓）
    channel: BROWSER_CHANNEL,
    viewport: { width: 1440, height: 1000 },
    // ⚠️ **截图只在失败时留** ✓ ✓ —— 成功的一堆截图没人看 ✓ ✗
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure'
  },

  // ⚠️ **不要用 `devices['Desktop Chrome']`** ✓ ✗ —— 它自带 `viewport: 1280x720` ✓ ✗
  // → 会把上面那个 1440x1000 **覆盖掉** ✓ ✗ → 真机看的尺寸跟 exp 脚本对不上 ✓ ✗
  projects: [{ name: 'fast' }],

  webServer: [
    {
      // ---- 桩 LLM ----
      command: `"${PYTHON}" exp/stub_llm_server.py --port ${STUB_PORT}`,
      cwd: BACKEND,
      url: `http://127.0.0.1:${STUB_PORT}/v1/health`,
      reuseExistingServer: false,
      timeout: 30_000,
      stdout: 'pipe',
      stderr: 'pipe'
    },
    {
      // ---- 后端（指着桩模型）----
      command: `"${PYTHON}" -m uvicorn app.main:app --port ${BACKEND_PORT}`,
      cwd: BACKEND,
      url: `http://127.0.0.1:${BACKEND_PORT}/health`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        OPENAI_BASE_URL: `http://127.0.0.1:${STUB_PORT}/v1`,
        // ⚠️ **key 随便给** ✓ ✓ —— 请求根本不发到真模型 ✓ ✓
        OPENAI_API_KEY: 'stub-key',
        // ⚠️ **CORS 要带上 e2e 的前端端口** ✓ ✓ —— 否则浏览器拦请求 ✓ ✗
        CORS_ORIGINS: `http://localhost:${FRONTEND_PORT},http://127.0.0.1:${FRONTEND_PORT}`
      },
      stdout: 'pipe',
      stderr: 'pipe'
    },
    {
      // ---- 前端 ----
      // ⚠️ **必须 `--bypass-lock`** ✓ ✓ —— Vite 8 有「同项目只能起一个 dev server」的锁 ✓ ✓
      // → 本机已经跑着一个 3100 ✓ ✗ → 不绕过就起不来 3110 ✓ ✗
      // → 绕过之后**两个 dev server 并存** ✓ ✓ → 端口不同 ✓ ✓ → 互不干扰 ✓ ✓。
      command: 'npx vite --bypass-lock',
      cwd: path.resolve(__dirname),
      url: BASE_URL,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_DEV_PORT: String(FRONTEND_PORT),
        // ⚠️ **代理要指 e2e 那个后端** ✓ ✓
        VITE_API_TARGET: `http://127.0.0.1:${BACKEND_PORT}`
      },
      stdout: 'pipe',
      stderr: 'pipe'
    }
  ],

  globalSetup: './e2e/global-setup.ts'
})
