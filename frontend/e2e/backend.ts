import { expect, type APIRequestContext, type Page } from '@playwright/test'

const API_URL = `http://127.0.0.1:${process.env.E2E_API_PORT ?? 8001}`

export type Controls = {
  summarizer?: 'ok' | 'fail' | 'insufficient'
  summarizer_delay?: number
  trials?: 'ok' | 'down' | 'empty'
  trials_delay?: number
}

export type Calls = { prompts: string[]; trials_calls: number }

export const GBM_QUESTION = 'Does adding temozolomide to radiotherapy improve survival in glioblastoma?'

export async function resetBackend(request: APIRequestContext, controls: Controls = {}): Promise<void> {
  const response = await request.post(`${API_URL}/api/__e2e/reset`, { data: controls })
  expect(response.ok()).toBe(true)
}

export async function setControls(request: APIRequestContext, controls: Controls): Promise<void> {
  const response = await request.post(`${API_URL}/api/__e2e/controls`, { data: controls })
  expect(response.ok()).toBe(true)
}

export async function getCalls(request: APIRequestContext): Promise<Calls> {
  const response = await request.get(`${API_URL}/api/__e2e/calls`)
  return (await response.json()) as Calls
}

export async function seedTrialsCache(request: APIRequestContext, topic: string, ageHours: number): Promise<void> {
  const response = await request.post(`${API_URL}/api/__e2e/trials-cache`, {
    data: { topic, age_hours: ageHours },
  })
  expect(response.ok()).toBe(true)
}

export function card(page: Page, title: 'Bottom line' | 'Studies' | 'Clinical trials') {
  return page.getByRole('region', { name: title })
}

export async function ask(page: Page, question: string): Promise<void> {
  await page.getByLabel('Treatment question').fill(question)
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
}

export async function expectAnswerComplete(page: Page): Promise<void> {
  await expect(page).toHaveURL(/\?q=[0-9a-f]{24}$/)
  await expect(card(page, 'Clinical trials')).toBeVisible()
  await expect(card(page, 'Bottom line').getByRole('status')).toHaveCount(0)
  await expect(card(page, 'Studies').getByRole('status')).toHaveCount(0)
  await expect(card(page, 'Clinical trials').getByRole('status')).toHaveCount(0)
}
