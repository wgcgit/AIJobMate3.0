import { expect, test } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * **词表治理的写操作** ✓ ✓ —— 「通过」与「驳回」 ✓ ✓
 *
 * ## 这两条为什么单开一个文件 ✓ ✓
 *
 * 前面那些页面用例**只读** ✓ ✓ → 「能打开、文案在、控制台干净」 ✓ ✓
 * → **写操作一个都没覆盖** ✓ ✗ → 审批与合并**坏了没人知道** ✓ ✗
 * → 而这两处**改的是标准词表** ✓ ✗ → **是库里最有杀伤力的写操作** ✓ ✓。
 *
 * ## ⚠️ 这两条**会改库** ✓ ✓ —— 所以**必须**有隔离 ✓ ✓
 *
 * 「通过」= 把候选词**合并进标准标签的同义词表** ✓ ✓
 * → 那是**改标准词表**的活 ✓ ✗
 * → 跑在**开发库**上 → **开发库的词表被污染** ✓ ✗
 * → 而且 approve 是**合并**（加同义词 ✓ ✓）→ **删不干净** ✓ ✗ → **不可回滚** ✓ ✗。
 *
 * → 所以 e2e **有自己的库**（`AIJM_V31_E2E` ✓ ✓）
 * → 见 `playwright.config.ts` 的 `E2E_DATABASE_URL` ✓ ✓ 与 `backend/exp/prepare_e2e_db.py` ✓ ✓
 * → **开发库一个字都不动** ✓ ✓
 * → **CI 本来就是全新库** ✓ ✓ → CI 里**直接就能跑** ✓ ✓。
 *
 * ## 为什么每条用例**各用一个候选词** ✓ ✓
 *
 * approve / reject **都只改状态** ✓ ✓ → 同一个词点两次 ✓ ✗ → 第二次就**找不到它** ✓ ✗
 * → **两条用例会互相踩** ✓ ✗ → 所以种子造**两个不同的词** ✓ ✓。
 */

const CANDIDATE_APPROVE = 'E2E候选词甲'
const CANDIDATE_REJECT = 'E2E候选词乙'

/** 打开候选池那个页签 ✓ ✓ */
async function openCandidatePool(page: import('@playwright/test').Page): Promise<void> {
  // ⚠️ **naive-ui 的页签不是 `role=tab`** ✓ ✓ —— 它渲染成普通 div ✓ ✓
  await page.getByText('候选池').first().click()
  // ⚠️ **等表格真的画出来** ✓ ✓ —— 页签切换是异步的 ✓ ✗
  await expect(page.locator('th', { hasText: '候选词' })).toBeVisible()
}

test.describe('词表治理：写操作', () => {
  test('候选词「通过」→ 合并成标准标签的同义词', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()

    await login(page, seed)
    await page.goto('/admin/tags')
    await openCandidatePool(page)

    const row = page.locator('tr').filter({ hasText: CANDIDATE_APPROVE })
    await expect(row).toBeVisible()

    await row.getByRole('button', { name: '通过' }).click()

    // ---- 合并弹窗 ----
    await expect(page.getByText('合并到标准标签')).toBeVisible()

    // ⚠️ **选第一个标准标签** ✓ ✓ —— 选哪个不重要 ✓ ✓
    // → 重要的是**它真的被加进了同义词表** ✓ ✓
    await page.locator('.n-modal .n-select').click()
    const option = page.locator('.n-base-select-option').first()
    await expect(option).toBeVisible()
    // ⚠️ **选项文字是「名称（岗位族）」** ✓ ✓ —— 见 `Tags.vue` 的 `tagOptions` ✓ ✓
    // → 而**搜索是按 `standard_name` 匹配的** ✓ ✓
    // → 直接拿整段去搜 → **搜不到** ✓ ✗ → 得把后缀截掉 ✓ ✓
    const tagName = (await option.innerText()).trim().replace(/（[^）]*）$/, '')
    expect(tagName.length).toBeGreaterThan(0)

    await option.click()
    await page.getByRole('button', { name: '确认合并' }).click()
    await expect(page.getByText('已合并')).toBeVisible()

    // ---- 它从待审池里消失了 ----
    await expect(page.getByText(CANDIDATE_APPROVE)).toHaveCount(0)

    // ---- ⚠️ **同义词真的加上了** ✓ ✓ —— 这才是「合并」的证据 ✓ ✓
    //
    // ⚠️ **不能只看候选消失** ✓ ✗ —— 那只证明**状态改了** ✓ ✗
    // → 「合并」是**加同义词** ✓ ✓ → 没加的话**功能是坏的** ✓ ✗
    // → 所以切到标准标签页，**搜那个标签** ✓ ✓ → 看同义词里有没有它 ✓ ✓
    await page.getByText('标准标签').first().click()
    await page.getByPlaceholder('搜索标签名').fill(tagName)
    await page.getByRole('button', { name: '查询' }).click()
    await expect(page.locator('.syn-list', { hasText: CANDIDATE_APPROVE })).toBeVisible()

    expectNoConsoleErrors(errors)
  })

  test('候选词「驳回」→ 从待审池消失，但**词条还在**（可追溯）', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()

    await login(page, seed)
    await page.goto('/admin/tags')
    await openCandidatePool(page)

    const row = page.locator('tr').filter({ hasText: CANDIDATE_REJECT })
    await expect(row).toBeVisible()

    await row.getByRole('button', { name: '驳回' }).click()
    await expect(page.getByText('已驳回')).toBeVisible()

    // ---- 待审池里没有了 ----
    await expect(page.getByText(CANDIDATE_REJECT)).toHaveCount(0)

    // ---- ⚠️ **但它没被删** ✓ ✓ —— 「驳回」是**标记**，不是删除 ✓ ✓
    // → PRD 说得很清楚：**驳回只是把它标成 rejected，不删** ✓ ✓
    // → 「删了就没法追溯『当时为什么会冒出这个词』」✓ ✓
    // → 这个断言**守着那条设计决定** ✓ ✓
    // ⚠️ **要带 token** ✓ ✓ —— `page.request` **不继承**浏览器的 Authorization ✓ ✗
    // → token 在 `localStorage.token` ✓ ✓（见 `src/api/client.ts` ✓ ✓）
    const token = await page.evaluate(() => localStorage.getItem('token'))
    const res = await page.request.get(
      `/api/v1/vocabulary/candidates?status=rejected`,
      { headers: { Authorization: `Bearer ${token}` } }
    )
    expect(res.ok()).toBeTruthy()
    const body = await res.json()
    const found = body.items.find(
      (c: { id: number; tag_name: string }) =>
        c.tag_name === CANDIDATE_REJECT && c.id === seed.candidate_for_reject
    )
    expect(found, '驳回的候选词应该还在库里，只是状态变了').toBeTruthy()
    expect(found.status).toBe('rejected')

    expectNoConsoleErrors(errors)
  })
})
