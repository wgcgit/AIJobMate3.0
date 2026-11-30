import { expect, test } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * **@live** —— 真模型跑一次完整评分 ✓ ✓
 *
 * ## 为什么要有这一档 ✓ ✓
 *
 * ⚠️ **桩模型让链路「跑得通」** ✓ ✓ → **真模型才让它「跑得对」** ✓ ✓
 * → V3.1 接上真模型的**第一次**就崩出四个问题 ✓ ✓ —— 桩模型**一个都测不出来** ✓ ✓
 * → 其中最要命的是 `<think>` 块把 JSON 提取打坏 ✓ ✓
 * → **结构化每次都失败并静默降级成规则匹配** ✓ ✗（不报错、不警告 ✓ ✗）。
 *
 * ## 怎么跑 ✓
 *
 * ```bash
 * npm run test:e2e:live
 * ```
 *
 * ⚠️ **要真 key** ✓ ✓ + **慢** ✓ ✓（真模型几十秒 ✓ ✓）→ **不进 CI** ✓ ✓。
 */

/** 一份够长的 JD ✓ ✓ —— 带时间戳 ✓ ✓（避开 24 小时重跑窗口 ✓ ✓）*/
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

test.describe('@live：真模型跑一次完整评分', () => {
  test('提交 → 进度 → 报告四块（真模型 ✓ ✓）', async ({ page }) => {
    test.slow()
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)

    await page.goto('/analysis')
    await page.waitForLoadState('networkidle')
    const areas = page.locator('textarea')
    await areas.nth(0).fill(makeJd(new Date().toISOString()))
    await areas.nth(1).fill(RESUME)

    await page.getByRole('button', { name: '开始评分' }).click()
    await page.waitForURL(/\/process/, { timeout: 30_000 })

    // ⚠️ **真模型要几十秒** ✓ ✓ → 超时给足 ✓ ✓
    await page.waitForSelector('button:has-text("查看报告")', { timeout: 180_000 })
    await page.getByRole('button', { name: '查看报告' }).click()
    await page.waitForURL(/\/report\/\d+/, { timeout: 20_000 })
    await page.waitForLoadState('networkidle')

    await expect(page.getByText('硬性条件').first()).toBeVisible()
    await expect(page.getByText('证据矩阵').first()).toBeVisible()
    expectNoConsoleErrors(errors)
  })

  test('真模型这一条：结构化**不能静默降级** ✓ ✓', async ({ page }) => {
    test.slow()
    const seed = readSeed()
    await login(page, seed)

    // ⚠️ **直接查这次分析的产物** ✓ ✓ —— 报告页只给结论 ✓ ✗
    // → **降级与否**得看**后端怎么说** ✓ ✓
    const res = await page.request.get(
      `/api/v1/analysis/requirements/${seed.job_id}`,
      { headers: { Authorization: `Bearer ${await tokenOf(page)}` } }
    )
    expect(res.ok(), `要求列表取不到：${res.status()}`).toBeTruthy()
    const body = await res.json()

    // ⚠️ **降级的报告里，要求数会明显偏少** ✓ ✓（规则匹配只认几条固定的 ✓ ✓）
    // → 真模型拆出来的要求**应该更多** ✓ ✓
    const items = body.items || body.requirements || []
    expect(items.length, '真模型拆出来的要求太少 —— 是不是静默降级成规则匹配了？').toBeGreaterThan(3)
  })
})

async function tokenOf(page: import('@playwright/test').Page): Promise<string> {
  return page.evaluate(() => localStorage.getItem('token') || '')
}
