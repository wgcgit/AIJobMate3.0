import fs from 'fs'
import path from 'path'

/**
 * **e2e 运行时的共用东西** ✓ ✓
 *
 * ⚠️ **这个文件存在的理由** ✓ ✓ —— 2026-11-30 的 CI 第一次真跑就红了 ✓ ✗
 *
 * → 坑一：webServer 里的 Python 路径**写死成 venv** ✗
 *   → workflow 是 `pip install -r backend/requirements.txt` ✓ ✓
 *   → 依赖装进**系统 Python** ✓ ✓ → **没建 venv** ✓ ✗
 *   → CI 上 `/home/runner/.../backend/.venv/bin/python: not found` ✗ → `Exit code: 127` ✗
 *
 * → 坑二：**globalSetup 里还有另一份** ✗ —— 而且那份是 **Windows 专用** ✗
 *   → `backend/.venv/Scripts/python.exe` ✗ → Linux 上 **ENOENT** ✗
 *   → 第一轮只修了 webServer ✓ ✗ → **globalSetup 没修** ✓ ✗ → 第二轮照样红 ✓ ✗
 *
 * → 教训 ✓ ✓：**同一个东西写两遍** ✓ ✗ → **修的时候只改一处** ✓ ✗
 * → 所以**抽成一份** ✓ ✓ → 三处（快档配置 ✓ / @live 配置 ✓ / globalSetup ✓）**共用** ✓ ✓
 * → 以后只有**一个地方**要改 ✓ ✓。
 */

/** 后端目录 ✓ ✓ */
export const BACKEND = path.resolve(__dirname, '..', '..', 'backend')

/**
 * ⚠️ **venv 可能压根不存在** ✓ ✓ —— **CI 上就没有** ✓ ✗
 *
 * → 有 venv 就用 venv ✓ ✓（本机 Windows ✓ ✓ → 跟以前一样 ✓ ✓）
 * → 没有就退回**系统 python** ✓ ✓（CI Linux ✓ ✓ → 依赖**已经装在那儿了** ✓ ✓）
 *
 * ⚠️ **参数可传** ✓ ✓ —— 为了**能测这条分支** ✓ ✓
 * → CI 上**正好**走的就是这条分支 ✓ ✓（CI 没有 venv ✓ ✗）✓
 * → 本机永远走「有 venv」那条 ✓ ✗ → **这条分支本机测不到** ✓ ✗
 * → 所以给它留个口子在 ✓ ✓ → 单测里造个临时目录 ✓ ✓ → 两条分支**都能测** ✓ ✓
 */
export function resolvePython(backendDir: string = BACKEND): string {
  const venvPython = process.platform === 'win32'
    ? path.join(backendDir, '.venv', 'Scripts', 'python.exe')
    : path.join(backendDir, '.venv', 'bin', 'python')

  if (fs.existsSync(venvPython)) return venvPython

  return process.platform === 'win32' ? 'python' : 'python3'
}

/** 解析好的 Python 路径 ✓ ✓ */
export const PYTHON = resolvePython()
