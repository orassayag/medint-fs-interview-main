import { expect, test } from '@playwright/test'
import {
  ask,
  card,
  expectAnswerComplete,
  GBM_QUESTION,
  getCalls,
  resetBackend,
  seedTrialsCache,
  setControls,
} from './backend.ts'

test.beforeEach(async ({ request }) => {
  await resetBackend(request)
})

test('a trials outage fails only the trials block, and Retry recovers it', async ({ page, request }) => {
  await setControls(request, { trials: 'down' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  const trials = card(page, 'Clinical trials')
  await expect(trials.getByRole('alert')).toContainText('Trials are unavailable right now')
  await expect(card(page, 'Bottom line')).toContainText('Fake finding number 1')
  await expect(card(page, 'Studies').getByTestId('study').first()).toBeVisible()
  expect((await getCalls(request)).trials_calls).toBe(3)

  await setControls(request, { trials: 'ok' })
  await trials.getByRole('button', { name: 'Retry' }).click()
  await expect(trials.getByTestId('trial')).toHaveCount(5)
  expect((await getCalls(request)).prompts).toHaveLength(1)
})

test('a Claude outage fails only the bottom line, and Retry recovers it', async ({ page, request }) => {
  await setControls(request, { summarizer: 'fail' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  const bottomLine = card(page, 'Bottom line')
  await expect(bottomLine.getByRole('alert')).toContainText('The bottom line could not be written.')
  await expect(card(page, 'Studies').getByTestId('study').first()).toBeVisible()
  await expect(card(page, 'Studies')).not.toContainText('Cited')
  await expect(card(page, 'Clinical trials').getByTestId('trial').first()).toBeVisible()

  await setControls(request, { summarizer: 'ok' })
  await bottomLine.getByRole('button', { name: 'Retry' }).click()
  await expect(bottomLine).toContainText('Fake finding number 1')
  await expect(card(page, 'Studies').getByTestId('study').first()).toContainText('Cited')
  expect((await getCalls(request)).trials_calls).toBe(1)
})

test('shows the last known trials, marked stale, while the registry is down', async ({ page, request }) => {
  await seedTrialsCache(request, 'glioblastoma', 30)
  await setControls(request, { trials: 'down' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  const trials = card(page, 'Clinical trials')
  await expect(trials).toContainText('The trials registry is not answering. Showing trials last fetched')
  await expect(trials.getByTestId('trial')).toHaveCount(2)
})

test('a fresh trials cache answers without calling the registry', async ({ page, request }) => {
  await seedTrialsCache(request, 'glioblastoma', 1)
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  await expectAnswerComplete(page)
  await expect(card(page, 'Clinical trials')).toContainText('Recruiting as of')
  expect((await getCalls(request)).trials_calls).toBe(0)
})

test('no recruiting trials is shown as an empty result, not an error', async ({ page, request }) => {
  await setControls(request, { trials: 'empty' })
  await page.goto('/')
  await ask(page, GBM_QUESTION)

  await expect(card(page, 'Clinical trials')).toContainText('No trials for this condition are recruiting right now.')
  await expect(card(page, 'Clinical trials').getByRole('alert')).toHaveCount(0)
})
