import { describe, it, expect, afterAll } from 'vitest'
import fs from 'fs'
import os from 'os'
import path from 'path'
import { resolvePython } from '../e2e/runtime'

/**
 * **e2e 的 Python 路径解析** ✓ ✓
 *
 * ## 为什么要有这条测试 ✓ ✓
 *
 * 2026-11-30 的 CI **第一轮**就红了 ✓ ✗ → `backend/.venv/bin/python: not found` ✗
 * → 修完 webServer 那份 ✓ ✗ → **第二轮照样红** ✓ ✗ → 因为 globalSetup 里**还有一份** ✗
 * → 而那份还是 **Windows 专用**的 ✗ → Linux 上 **ENOENT** ✗
 *
 * ⚠️ **同一个东西写两遍** ✓ ✗ → **修的时候只改一处** ✓ ✗ → **这是根因** ✓ ✓
 * → 现在只有一份 ✓ ✓ → 这条测试**盯住那条分支** ✓ ✓
 *
 * ## ⚠️ 本机测不到 CI 那条分支 ✓ ✗
 *
 * → 本机**有 venv** ✓ ✓ → 永远走「有 venv」那条 ✓ ✗
 * → CI 上**没有 venv** ✓ ✗ → 走「退回系统 python」那条 ✓ ✓
 * → 所以这里**造个临时目录** ✓ ✓ → 两条分支**都测得到** ✓ ✓
 * → 这条测试**在 CI 上正好测的是 CI 自己** ✓ ✓
 */
describe('resolvePython', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'e2e-runtime-'))
  afterAll(() => {
    fs.rmSync(tmp, { recursive: true, force: true })
  })

  it('没有 venv 时退回系统 python（CI 上就是这条）', () => {
    const p = resolvePython(path.join(tmp, '这里没有venv'))
    expect(p === 'python' || p === 'python3').toBe(true)
  })

  it('有 venv 时用 venv 里的那个', () => {
    const dir = path.join(tmp, '有venv')
    const venvPython =
      process.platform === 'win32'
        ? path.join(dir, '.venv', 'Scripts', 'python.exe')
        : path.join(dir, '.venv', 'bin', 'python')
    fs.mkdirSync(path.dirname(venvPython), { recursive: true })
    fs.writeFileSync(venvPython, '')

    expect(resolvePython(dir)).toBe(venvPython)
  })

  it('两条分支的差别只有一个：路径是不是 venv 里那个', () => {
    const withVenv = resolvePython(path.join(tmp, '有venv'))
    const withoutVenv = resolvePython(path.join(tmp, '这里没有venv'))
    expect(withVenv).not.toBe(withoutVenv)
  })
})
