import { execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { BACKEND, PYTHON } from './runtime'

/**
 * **全局准备** ✓ ✓ —— 跑一次，贯穿全部 spec ✓ ✓
 *
 * ## 做什么 ✓
 *
 * 调 `backend/exp/seed_e2e.py` ✓ ✓ —— 建账号 + 落一份**结构真**的报告 ✓ ✓
 * → 结果写进 `e2e/.seed.json` ✓ ✓ → 各 spec 读它 ✓ ✓。
 *
 * ## 为什么要有这一步 ✓
 *
 * ⚠️ **后端没有注册端点** ✓ ✓ —— 只有 `/login` `/me` ✓ ✓
 * → e2e 的账号**只能直接写库建** ✓ ✓。
 * ⚠️ **报告也要先落一份** ✓ ✓ —— 「我的报告」与报告页**得有东西可看** ✓ ✓
 * → 不然那两页只能测「空态」✓ ✗。
 *
 * ## 失败要响 ✓ ✓
 *
 * 种子失败**不能吞掉** ✓ ✓ —— 后面每个 spec 都会因为「没有账号」而红 ✓ ✗
 * → 那报错信息**跟真正的失败长得一样** ✓ ✗ → **难查** ✓ ✗
 * → 所以这里**直接抛** ✓ ✓ → 一眼看到「是种子没成」✓ ✓。
 */
const SEED_FILE = path.resolve(__dirname, '.seed.json')

/**
 * ⚠️ **Python 路径只有一份** ✓ ✓ —— 见 `runtime.ts` ✓ ✓
 *
 * → 之前这里**写死成 Windows 路径** ✗（`.venv/Scripts/python.exe` ✗）
 * → CI 上 Linux ✓ ✗ → **ENOENT** ✗ → `e2e 数据准备失败` ✗
 * → 而 webServer 那边的同名逻辑**已经是修好的** ✓ ✗ → **两份不一致** ✓ ✗
 * → 现在**共用一份** ✓ ✓ → 不会再出现「修了一处漏了另一处」✓ ✓
 */

export interface SeedData {
  username: string
  password: string
  user_id: number
  report_id: number
  job_id: number
  score: number
  coverage: number
  // ⚠️ **候选词的 id** ✓ ✓ —— 词表治理的写操作用例要用 ✓ ✓
  candidate_for_approve: number
  candidate_for_reject: number
  candidate_name_for_approve: string
  candidate_name_for_reject: string
}

export default function globalSetup(): void {
  console.log('▶ 准备 e2e 数据（建账号 + 落一份报告）…')
  let raw: string
  try {
    raw = execFileSync(PYTHON, [path.join(BACKEND, 'exp', 'seed_e2e.py')], {
      cwd: BACKEND,
      encoding: 'utf8',
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' }
    })
  } catch (err) {
    // ⚠️ **种子失败要响** ✓ ✓ —— 后面每个 spec 都会红 ✓ ✗ → 那报错会**误导** ✓ ✗
    const detail = err instanceof Error ? err.message : String(err)
    throw new Error(`e2e 数据准备失败：${detail}`)
  }

  // ⚠️ **stdout 最后一行才是 JSON** ✓ ✓ —— 前面可能有别的输出 ✓ ✓
  const line = raw.trim().split(/\r?\n/).filter(Boolean).pop() ?? ''
  let data: SeedData
  try {
    data = JSON.parse(line)
  } catch {
    throw new Error(`e2e 数据准备失败：拿不到种子 JSON。原始输出：\n${raw}`)
  }
  if (!data.job_id) {
    throw new Error(`e2e 数据准备失败：种子没有给出 job_id。原始输出：\n${raw}`)
  }

  mkdirSync(path.dirname(SEED_FILE), { recursive: true })
  writeFileSync(SEED_FILE, JSON.stringify(data, null, 2), 'utf8')
  console.log(
    `  ✓ 账号 ${data.username} / 报告 report_id=${data.report_id} job_id=${data.job_id}` +
      ` / 分数 ${Number(data.score).toFixed(1)}`
  )
}
