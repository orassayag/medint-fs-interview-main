import { expect, test } from '@playwright/test'
import { ask, card, expectAnswerComplete, GBM_QUESTION, getCalls, resetBackend, setControls } from './backend.ts'

test.beforeEach(async ({ request }) => {
  await resetBackend(request)
})

test('answers a question with the three blocks in order', async ({ page, request }) => {
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  await expect(page.getByRole('heading', { level: 2, name: GBM_QUESTION })).toBeVisible()
  await expect(page).toHaveURL(/\?q=[0-9a-f]{24}$/)
  await expectAnswerComplete(page)

  const headings = await page.locator('section[aria-labelledby] > h2').allTextContents()
  expect(headings).toEqual(['Bottom line', 'Studies', 'Clinical trials'])

  const bottomLine = card(page, 'Bottom line')
  await expect(bottomLine).toContainText('Fake finding number 1')
  await expect(bottomLine).not.toContainText('[99]')
  await expect(bottomLine).not.toContainText('99')

  const studies = card(page, 'Studies').getByTestId('study')
  expect(await studies.count()).toBeGreaterThan(2)
  await expect(studies.nth(0)).toContainText('Cited')
  await expect(studies.nth(1)).toContainText('Cited')
  await expect(studies.nth(2)).not.toContainText('Cited')
  await expect(studies.first().getByRole('link')).toHaveAttribute('href', /^https:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/\d+\/$/)

  const trials = card(page, 'Clinical trials')
  await expect(trials.getByTestId('trial')).toHaveCount(5)
  await expect(trials).not.toContainText('finished trial')
  await trials.getByRole('button', { name: 'Show all 7 trials' }).click()
  await expect(trials.getByTestId('trial')).toHaveCount(7)

  const { prompts } = await getCalls(request)
  expect(prompts).toHaveLength(1)
  expect(prompts[0]).toContain(`Question: ${GBM_QUESTION}`)
})

test('shows each block as soon as it is ready, without waiting for slow ones', async ({ page, request }) => {
  await setControls(request, { summarizer_delay: 3, trials_delay: 6 })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  await expect(card(page, 'Studies').getByTestId('study').first()).toBeVisible()
  await expect(card(page, 'Bottom line').getByRole('status', { name: 'Writing the bottom line' })).toBeVisible()
  await expect(card(page, 'Clinical trials').getByRole('status', { name: 'Finding recruiting trials' })).toBeVisible()

  await expect(card(page, 'Bottom line')).toContainText('Fake finding number 1')
  await expect(card(page, 'Clinical trials').getByRole('status')).toBeVisible()

  await expect(card(page, 'Clinical trials').getByTestId('trial').first()).toBeVisible()
})

test('asks which condition when the question names none', async ({ page }) => {
  await page.goto('/')
  await ask(page, 'Is metformin better than sulfonylureas?')

  await expect(page.getByText('Pick the condition this question is about.')).toBeVisible()
  await page.getByRole('button', { name: 'type 2 diabetes' }).click()

  await expect(page.getByRole('heading', { level: 2, name: 'Is metformin better than sulfonylureas?' })).toBeVisible()
  await expectAnswerComplete(page)
  await expect(card(page, 'Studies').getByTestId('study').first()).toBeVisible()
})

test('asks which condition when the question names more than one', async ({ page }) => {
  await page.goto('/')
  await ask(page, 'Do SGLT2 inhibitors help heart failure patients with diabetes?')

  await expect(page.getByText('This question mentions more than one condition — pick one.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'heart failure' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'type 2 diabetes' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'sepsis' })).toHaveCount(0)
})

test('keeps Ask disabled until the question is long enough', async ({ page }) => {
  await page.goto('/')
  const askButton = page.getByRole('button', { name: 'Ask', exact: true })
  await expect(askButton).toBeDisabled()
  await page.getByLabel('Treatment question').fill('ab')
  await expect(askButton).toBeDisabled()
  await page.getByLabel('Treatment question').fill('abc')
  await expect(askButton).toBeEnabled()
})

test('tells the clinician when Claude finds the papers off-topic', async ({ page, request }) => {
  await setControls(request, { summarizer: 'insufficient' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  await expect(card(page, 'Bottom line')).toContainText("The papers found don't answer this question directly")
  await expect(card(page, 'Studies').getByTestId('study').first()).toBeVisible()
  await expect(card(page, 'Studies')).not.toContainText('Cited')
})

test('shows a clear message for an unknown answer link', async ({ page }) => {
  await page.goto('/?q=000000000000000000000000')
  await expect(page.getByRole('alert')).toContainText("No answer with id '000000000000000000000000'")
})
