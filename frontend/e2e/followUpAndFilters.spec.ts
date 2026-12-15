import { expect, test } from '@playwright/test'
import { ask, card, expectAnswerComplete, GBM_QUESTION, getCalls, resetBackend } from './backend.ts'

const FOLLOW_UP = 'What about patients over 70?'

test.beforeEach(async ({ request }) => {
  await resetBackend(request)
})

test('a follow-up builds on the earlier question and shows the conversation', async ({ page, request }) => {
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expectAnswerComplete(page)

  await page.getByLabel('Ask a follow-up').fill(FOLLOW_UP)
  await page.getByRole('button', { name: 'Ask follow-up' }).click()

  await expect(page.getByRole('heading', { level: 2, name: FOLLOW_UP })).toBeVisible()
  await expectAnswerComplete(page)

  const conversation = page.getByRole('list', { name: 'Conversation' })
  await expect(conversation.getByRole('listitem')).toHaveCount(2)
  await expect(conversation.getByRole('button', { name: GBM_QUESTION })).toBeVisible()
  await expect(conversation).toContainText('Fake finding number 1')

  const { prompts } = await getCalls(request)
  expect(prompts).toHaveLength(2)
  expect(prompts[1]).toContain(`First question: ${GBM_QUESTION}`)
  expect(prompts[1]).toContain(`Latest question: ${FOLLOW_UP}`)
  expect(prompts[1]).not.toMatch(/Previous bottom line:.*\[\d+\]/)

  const history = page.getByRole('navigation', { name: 'History' }).getByRole('listitem')
  await expect(history).toHaveCount(2)
  await expect(history.first().getByLabel('Follow-up')).toBeVisible()

  await conversation.getByRole('button', { name: GBM_QUESTION }).click()
  await expect(page.getByRole('heading', { level: 2, name: GBM_QUESTION })).toBeVisible()
})

test('filters narrow the studies and are shown on the answer', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Treatment question').fill(GBM_QUESTION)
  await page.getByLabel('From year').fill('2005')
  await page.getByLabel('To year').fill('2020')
  await page.getByRole('button', { name: 'Randomized controlled trial' }).click()
  await page.getByRole('button', { name: 'Ask', exact: true }).click()

  await expectAnswerComplete(page)
  const usedFilters = page.getByTestId('filters-used')
  await expect(usedFilters).toContainText('2005–2020')
  await expect(usedFilters).toContainText('Randomized controlled trial')

  const studies = card(page, 'Studies').getByTestId('study')
  expect(await studies.count()).toBeGreaterThan(0)
  for (const study of await studies.all()) {
    await expect(study).toContainText('Randomized controlled trial')
    const year = Number(/\b(19|20)\d{2}\b/.exec((await study.locator('p').textContent()) ?? '')?.[0])
    expect(year).toBeGreaterThanOrEqual(2005)
    expect(year).toBeLessThanOrEqual(2020)
  }
})

test('filters that match nothing say so instead of failing', async ({ page, request }) => {
  await page.goto('/')
  await page.getByLabel('Treatment question').fill(GBM_QUESTION)
  await page.getByLabel('From year').fill('1980')
  await page.getByLabel('To year').fill('1980')
  await page.getByRole('button', { name: 'Guideline' }).click()
  await page.getByRole('button', { name: 'Ask', exact: true }).click()

  await expect(card(page, 'Studies')).toContainText('No papers match these filters.')
  await expect(card(page, 'Bottom line')).toContainText('No papers match these filters, so there is no bottom line.')
  expect((await getCalls(request)).prompts).toHaveLength(0)
})

test('a "from" year after the "to" year blocks sending', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Treatment question').fill(GBM_QUESTION)
  await page.getByLabel('From year').fill('2020')
  await page.getByLabel('To year').fill('2010')

  await expect(page.getByText('The "from" year must not be after the "to" year.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Ask', exact: true })).toBeDisabled()
})

test('a follow-up keeps the first question\'s filters', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Treatment question').fill(GBM_QUESTION)
  await page.getByRole('button', { name: 'Randomized controlled trial' }).click()
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expectAnswerComplete(page)

  await page.getByLabel('Ask a follow-up').fill(FOLLOW_UP)
  await page.getByRole('button', { name: 'Ask follow-up' }).click()
  await expect(page.getByRole('heading', { level: 2, name: FOLLOW_UP })).toBeVisible()
  await expect(page.getByTestId('filters-used')).toContainText('Randomized controlled trial')
})
