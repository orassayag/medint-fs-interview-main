import { expect, test } from '@playwright/test'
import { ask, card, expectAnswerComplete, GBM_QUESTION, getCalls, resetBackend, setControls } from './backend.ts'

const SEPSIS_QUESTION = 'Do early antibiotics reduce mortality in septic shock?'

test.beforeEach(async ({ request }) => {
  await resetBackend(request)
})

test('a returning clinician sees the stored answer without a new Claude call', async ({ page, request }) => {
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expectAnswerComplete(page)
  const answerUrl = page.url()
  const bottomLine = await card(page, 'Bottom line').textContent()

  await page.goto('about:blank')
  await page.goto(answerUrl)

  await expect(card(page, 'Bottom line')).toHaveText(bottomLine ?? '')
  await expect(card(page, 'Clinical trials').getByTestId('trial').first()).toBeVisible()
  const calls = await getCalls(request)
  expect(calls.prompts).toHaveLength(1)
  expect(calls.trials_calls).toBe(1)
})

test('leaving before the answer is ready still lets it finish for the return visit', async ({ page, request }) => {
  await setControls(request, { summarizer_delay: 2, trials_delay: 2 })
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expect(page).toHaveURL(/\?q=/)
  const answerUrl = page.url()

  await page.goto('about:blank')
  await expect.poll(async () => (await getCalls(request)).prompts.length, { timeout: 10_000 }).toBe(1)
  await page.waitForTimeout(2_500)

  await page.goto(answerUrl)
  await expect(card(page, 'Bottom line')).toContainText('Fake finding number 1')
  await expect(card(page, 'Clinical trials').getByTestId('trial').first()).toBeVisible()
  await expect(card(page, 'Bottom line').getByRole('status')).toHaveCount(0)
})

test('reopening an answer whose trials failed refreshes them automatically', async ({ page, request }) => {
  await setControls(request, { trials: 'down' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expect(card(page, 'Clinical trials').getByRole('alert')).toBeVisible()
  const answerUrl = page.url()

  await setControls(request, { trials: 'ok' })
  await page.goto(answerUrl)
  await expect(card(page, 'Clinical trials').getByTestId('trial')).toHaveCount(5)
})

test('history lists past questions newest first and opens them', async ({ page }) => {
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expectAnswerComplete(page)
  await ask(page, SEPSIS_QUESTION)
  await expect(page.getByRole('heading', { level: 2, name: SEPSIS_QUESTION })).toBeVisible()
  await expectAnswerComplete(page)

  const history = page.getByRole('navigation', { name: 'History' })
  const entries = history.getByRole('listitem')
  await expect(entries).toHaveCount(2)
  await expect(entries.nth(0)).toContainText(SEPSIS_QUESTION)
  await expect(entries.nth(0)).toContainText('Done')
  await expect(entries.nth(0).getByRole('button')).toHaveAttribute('aria-current', 'page')
  await expect(entries.nth(1)).toContainText(GBM_QUESTION)

  await entries.nth(1).getByRole('button').click()
  await expect(page.getByRole('heading', { level: 2, name: GBM_QUESTION })).toBeVisible()
  await expect(entries.nth(1).getByRole('button')).toHaveAttribute('aria-current', 'page')

  await page.goBack()
  await expect(page.getByRole('heading', { level: 2, name: SEPSIS_QUESTION })).toBeVisible()
})

test('history marks an answer with a failed block as partial', async ({ page, request }) => {
  await setControls(request, { trials: 'down' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expect(card(page, 'Clinical trials').getByRole('alert')).toBeVisible()

  await expect(page.getByRole('navigation', { name: 'History' }).getByRole('listitem').first()).toContainText('Partial')
})
