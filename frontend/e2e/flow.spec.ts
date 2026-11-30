import { expect, test } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * 主链路：**提交 → 进度 → 报告** ✓ ✓
 *
 * ## 这一档在验什么 ✓ ✓
 *
 * 走**真实接口** ✓ ✓（后端是真后端 ✓ ✓ → 只是模型是桩的 ✓ ✓）
 * → 结构化、证据抽取、检索、判定、聚合、落库**全是真的** ✓ ✓
 * → 只有那两次模型调用是假的 ✓ ✓。
 *
 * ## ⚠️ JD 必须每次都不一样 ✓ ✓
 *
 * 后端有 **24 小时重跑窗口** ✓ ✓（PRD §N8 ✓ ✓）
 * → 同样的 (用户, JD, 简历) 命中窗口就**直接返回既有报告** ✓ ✗
 * → 那就**不跑分析** ✓ ✗ → **进度页不会出现** ✓ ✗ → 这个用例**测不到东西** ✓ ✗
 * → 所以 JD 里塞一个时间戳 ✓ ✓。
 */

/** 一份够长的 JD（后端要求 ≥ 100 字 ✓）✓ ✓ */
function makeJd(stamp: string): string {
  return (
    `高级后端工程师（交易系统）· ${stamp}\n\n` +
    '岗位职责：\n' +
    '- 主导订单系统的后端架构设计与开发\n' +
    '- 负责核心链路的性能优化与稳定性建设\n' +
    '- 设计并落地 MySQL 数据库模型与索引方案\n' +
    '\n任职要求：\n' +
    '- 精通 Java，使用 Spring Boot / Spring Cloud 构建服务\n' +
    '- 熟悉 MySQL 数据库设计与性能优化，具备慢查询治理经验\n' +
    '- 熟悉 Redis 缓存设计，了解分布式锁\n' +
    '- 3 年以上互联网后端开发经验\n' +
    '- 本科及以上学历，计算机相关专业\n'
  )
}

const RESUME =
  '张工\n高级后端工程师 | 6 年经验\n\n' +
  '工作经历\n\n' +
  '2023.06 - 至今  某电商平台  高级后端工程师\n' +
  '- 主导订单系统的后端开发，使用 Java 与 Spring Boot 搭建下单链路，' +
  '日订单量 200 万，接口 P99 从 800ms 优化到 120ms\n' +
  '- 负责 MySQL 分库分表改造，慢查询从 1.2 万条降到 30 条\n' +
  '- 引入 Redis 缓存与分布式锁，大促期间库存超卖问题解决\n\n' +
  '2020.07 - 2023.05  某科技公司  后端工程师\n' +
  '- 参与订单中台开发，负责接口编写与联调\n\n' +
  '教育背景\n2016.09 - 2020.06  XX 大学  软件工程  本科\n\n' +
  '技能\nJava、Spring Boot、MySQL、Redis、Git\n'

test.describe('主链路：提交 → 进度 → 报告', () => {
  /**
   * ⚠️ **这条用例之前撞上过一个真 bug** ✓ ✓ —— **现在修好了** ✓ ✓
   *
   * ## 那个 bug 是什么 ✓
   *
   * **报告页的 URL id 用的不是同一个 id 空间** ✓ ✓：
   *
   * | 来源 | 那个 id 是什么 |
   * |---|---|
   * | `POST /analysis` 返回的 `job_id` | ⚠️ **修之前**是 `jobs` 表的 id ✓ ✗ |
   * | `GET /analysis/reports` 每条的 `job_id` | `job_snapshots` 表的 id ✓ ✓ |
   * | `GET /analysis/report/{id}` 按什么查 | `job_snapshots.id` ✓ ✓ |
   *
   * → 提交页拿到的是 **`jobs.id`** ✓ ✗ → 拿它去查报告 → **404** ✓ ✗
   * → **报告页打不开** ✓ ✗ → **主链路断在最后一步** ✓ ✗。
   *
   * ## 为什么之前没露馅 ✓
   *
   * 两个表**各自从 1 开始递增** ✓ ✓ → 早期两边**恰好一样** ✓ ✓
   * → 一旦用户**手动建过 JD**（`jobs` 表多一行 ✓ ✗）或者**跑过种子脚本** ✓ ✗
   * → 两边就**错开了** ✓ ✗ → **主链路就断了** ✓ ✗。
   *
   * ## 怎么修的 ✓
   *
   * **提交时就建 JD 快照** ✓ ✓ → 返回**快照 id** ✓ ✓ → `persist_analysis` **复用**它 ✓ ✓
   * → **不动表结构** ✓ ✓ → 五个调用点**全在同一个 id 空间** ✓ ✓。
   *
   * 回归测试在 `backend/tests/test_analysis_id_space.py` ✓ ✓（用 SQLite 内存库 ✓ ✓）。
   */
  test('填 JD 与简历 → 评分 → 看到四块报告', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)

    // ---- 提交 ----
    await page.goto('/analysis')
    await page.waitForLoadState('networkidle')
    const areas = page.locator('textarea')
    await expect(areas).toHaveCount(2)
    await areas.nth(0).fill(makeJd(new Date().toISOString()))
    await areas.nth(1).fill(RESUME)

    const submit = page.getByRole('button', { name: '开始评分' })
    await expect(submit).toBeEnabled()
    await submit.click()

    // ---- 进度页 ----
    // ⚠️ **等 URL 进 /process** ✓ ✓ —— 不是等按钮 ✓ ✗
    // → 按钮在**别的页面**也可能有 ✓ ✗
    await page.waitForURL(/\/process/, { timeout: 30_000 })

    // ⚠️ **等「查看报告」按钮出现** ✓ ✓ —— 不是等 URL 变 ✓ ✓
    // → 完成后**不会自动跳报告页** ✓ ✓（设计如此 ✓ ✓：让用户先看到状态 ✓ ✓）
    // → 所以这里等按钮 ✓ ✓ → 点它 ✓ ✓
    await page.waitForSelector('button:has-text("查看报告")', { timeout: 120_000 })
    await page.getByRole('button', { name: '查看报告' }).click()

    // ---- 报告页 ----
    await page.waitForURL(/\/report\/\d+/, { timeout: 20_000 })
    await page.waitForLoadState('networkidle')

    await expect(page.getByText('硬性条件').first()).toBeVisible()
    await expect(page.getByText('证据矩阵').first()).toBeVisible()
    expectNoConsoleErrors(errors)
  })

  test('门槛「未提及」不许写成「不可投」', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await page.goto(`/report/${seed.job_id}`)
    await page.waitForLoadState('networkidle')

    // ⚠️ **门槛三态** ✓ ✓ —— 「未提及」**不触发**「不可投」✓ ✓（PRD §聚合与护栏 ✓ ✓）
    // → 报告里**不能**出现「不可投」✓ ✓ —— 除非确实有门槛「不通过」✓ ✓
    const body = (await page.textContent('body')) ?? ''
    expect(body).not.toContain('不可投')
    expectNoConsoleErrors(errors)
  })
})
