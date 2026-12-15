export const TOPICS = ['glioblastoma', 'type 2 diabetes', 'heart failure', 'sepsis'] as const
export type Topic = (typeof TOPICS)[number]

export type BlockStatus = 'pending' | 'ready' | 'failed' | 'empty'
export type BottomLineStatus = BlockStatus | 'insufficient'
export type RetryBlock = 'studies' | 'bottom_line'

export type Study = {
  ref: number
  pmid: string
  title: string
  year: number | null
  journal: string
  study_type: string
  cited: boolean
}

export type StudiesBlock = {
  status: BlockStatus
  items: Study[]
  error: string | null
  updated_at: string
}

export type BottomLineBlock = {
  status: BottomLineStatus
  text: string
  cited: number[]
  error: string | null
  updated_at: string
}

export type TrialsBlock = {
  status: BlockStatus
  items: Record<string, unknown>[]
  stale: boolean
  fetched_at: string | null
  attempts: number
  error: string | null
  updated_at: string
}

export type Answer = {
  id: string
  question: string
  topic: Topic
  created_at: string
  studies: StudiesBlock
  bottom_line: BottomLineBlock
  trials: TrialsBlock
}

export class TopicRequiredError extends Error {
  readonly topics: Topic[]

  constructor(message: string, topics: Topic[]) {
    super(message)
    this.name = 'TopicRequiredError'
    this.topics = topics
  }
}

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function detailOf(response: Response): Promise<unknown> {
  try {
    const body: unknown = await response.json()
    return typeof body === 'object' && body !== null && 'detail' in body ? body.detail : null
  } catch {
    return null
  }
}

async function failWith(response: Response, fallback: string): Promise<never> {
  const detail = await detailOf(response)
  throw new ApiError(typeof detail === 'string' ? detail : fallback, response.status)
}

export async function askQuestion(question: string, topic?: Topic): Promise<string> {
  const response = await fetch('/api/questions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(topic ? { question, topic } : { question }),
  })
  if (response.status === 422) {
    const detail = await detailOf(response)
    if (typeof detail === 'object' && detail !== null && 'topics' in detail && 'message' in detail) {
      throw new TopicRequiredError(String(detail.message), detail.topics as Topic[])
    }
    throw new ApiError('Please write a question of at least 3 characters.', 422)
  }
  if (!response.ok) return failWith(response, 'Could not send the question.')
  const body = (await response.json()) as { id: string }
  return body.id
}

export async function getAnswer(id: string): Promise<Answer> {
  const response = await fetch(`/api/questions/${encodeURIComponent(id)}`)
  if (!response.ok) return failWith(response, 'Could not load the answer.')
  return (await response.json()) as Answer
}

export async function retryBlock(id: string, block: RetryBlock): Promise<void> {
  const response = await fetch(
    `/api/questions/${encodeURIComponent(id)}/retry?block=${block}`,
    { method: 'POST' },
  )
  // 409 means a rebuild is already running; polling will pick it up either way.
  if (!response.ok && response.status !== 409) {
    return failWith(response, 'Could not retry.')
  }
}

export function isTerminal(answer: Answer): boolean {
  return [answer.studies.status, answer.bottom_line.status, answer.trials.status].every(
    (status) => status !== 'pending',
  )
}
