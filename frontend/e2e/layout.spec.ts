import { expect, test } from '@playwright/test'
import { ask, expectAnswerComplete, GBM_QUESTION, resetBackend } from './backend.ts'

test.use({ viewport: { width: 375, height: 800 } })

test('an answer fits a 375px phone screen without sideways scrolling', async ({ page, request }) => {
  await resetBackend(request)
  await page.goto('/')
  await ask(page, GBM_QUESTION)
  await expectAnswerComplete(page)

  const overflow = await page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
  expect(overflow).toBe(0)
})
