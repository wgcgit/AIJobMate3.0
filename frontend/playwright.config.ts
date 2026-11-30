import { defineConfig } from '@playwright/test'
import path from 'path'
import fs from 'fs'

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

/**
 * ⚠️ **e2e 用自己的库** ✓ ✓ —— `AIJM_V31_E2E` ✓ ✓
 *
 * ## 为什么 ✓ ✓
 *
 * **词表治理页有写操作** ✓ ✓ ——「通过」把候选词**合并进标准标签的同义词表** ✓ ✓
 * → 那是**改标准词表**的活 ✓ ✗
 * → 跑在**开发库**上 → **开发库的词表被污染** ✓ ✗
 * → 而且 approve 是**合并**（加同义词 ✓ ✓）→ **删不干净** ✓ ✗ → **不可回滚** ✓ ✗。
 *
 * → 所以 e2e **必须有自己的库** ✓ ✓ → 开发库**一个字都不动** ✓ ✓
 * → **CI 本来就是全新库** ✓ ✓ → CI 里**直接就能跑** ✓ ✓。
 *
 * ## 库名从哪来 ✓ ✓
 *
 * ⚠️ **不写死连接串** ✓ ✗ —— 本机 MySQL 的密码跟 CI 不一样 ✓ ✗
 * → 所以**从现役的 `DATABASE_URL` 换库名** ✓ ✓
 * → 来源优先级 ✓ ✓：
 * 1. `process.env.DATABASE_URL` ✓ ✓ —— **CI 走这条** ✓ ✓（workflow 里设了 ✓ ✓）
 * 2. `backend/.env` 里的 ✓ ✓ —— 本机走这条 ✓ ✓
 * 3. 兜底默认值 ✓ ✓
 */
const E2E_DB_NAME = process.env.E2E_DB_NAME ?? 'AIJM_V31_E2E'

function resolveDatabaseUrl(): string {
  const fromEnv = process.env.DATABASE_URL
  if (fromEnv) return swapDbName(fromEnv, E2E_DB_NAME)

  // 本机：backend/.env ✓ ✓
  try {
    const dotenv = require('fs').readFileSync(
      path.join(BACKEND, '.env'), 'utf8'
    ) as string
    const line = dotenv
      .split(/\r?\n/)
      .find(l => l.trim().startsWith('DATABASE_URL='))
    if (line) {
      const url = line.trim().slice('DATABASE_URL='.length).replace(/^["']|["']$/g, '')
      return swapDbName(url, E2E_DB_NAME)
    }
  } catch {
    // 没有 .env —— 兜底 ✓ ✓
  }
  return `mysql+pymysql://root:@127.0.0.1:3306/${E2E_DB_NAME}`
}

/** 只换库名，不动主机/端口/用户/密码 ✓ ✓ */
function swapDbName(url: string, dbName: string): string {
  const at = url.lastIndexOf('/')
  if (at < 0) return url
  return `${url.slice(0, at + 1)}${dbName}`
}

const E2E_DATABASE_URL = resolveDatabaseUrl()

/**
 * ⚠️ **把它写回 `process.env`** ✓ ✓ —— **globalSetup 也需要它** ✓ ✓
 *
 * → `globalSetup` 跑在 **Playwright 主进程**里 ✓ ✓ → 同一个 `process.env` ✓ ✓
 * → 而 `webServer.env` **只**作用于 webServer 子进程 ✓ ✗ → **globalSetup 拿不到** ✓ ✗
 * → 种子脚本 `seed_e2e.py` 要写库 ✓ ✓ → 它**必须**指到 e2e 那个库 ✓ ✓
 * → 不然它会**写进开发库** ✓ ✗ → **污染开发数据** ✓ ✗。
 */
process.env.DATABASE_URL = E2E_DATABASE_URL

/**
 * ⚠️ **候选词只给快档种** ✓ ✓ —— 开关 ✓ ✓
 *
 * → 快档跑在 **e2e 专用库**上 ✓ ✓ → 种了**不污染开发库** ✓ ✓
 * → @live 档跑在**开发库**上 ✓ ✗ → **不种** ✓ ✓
 * → （`playwright.live.config.ts` 里**不设**这个变量 ✓ ✓ → 默认不种 ✓ ✓）
 */
process.env.E2E_SEED_CANDIDATES = '1'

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
      // ---- 后端（指着桩模型 + 自己的库）----
      //
      // ⚠️ **先建库再起服务** ✓ ✓ —— `prepare_e2e_db` **删库 + 重建** ✓ ✓
      // → 每次 e2e 都是**确定的状态** ✓ ✓ → 词表断言**能写死** ✓ ✓
      // → 约 6 秒 ✓ ✓（实测 ✓ ✓）→ 比重灌词表便宜 ✓ ✓
      command: `"${PYTHON}" exp/prepare_e2e_db.py && "${PYTHON}" -m uvicorn app.main:app --port ${BACKEND_PORT}`,
      cwd: BACKEND,
      url: `http://127.0.0.1:${BACKEND_PORT}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        // ⚠️ **e2e 专用库** ✓ ✓ —— 开发库一个字都不动 ✓ ✓
        DATABASE_URL: E2E_DATABASE_URL,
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
