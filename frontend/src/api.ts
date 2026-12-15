const TOPICS = ['glioblastoma', 'type 2 diabetes', 'heart failure', 'sepsis'] as const
export type Topic = (typeof TOPICS)[number]

export type BlockStatus = 'pending' | 'ready' | 'failed' | 'empty'
export type BottomLineStatus = BlockStatus | 'insufficient'
export type RetryBlock = 'studies' | 'bottom_line' | 'trials'
export type OverallStatus = 'pending' | 'ready' | 'failed'

export const STUDY_TYPES = [
  'Meta-analysis',
  'Systematic review',
  'Randomized controlled trial',
  'Guideline',
  'Clinical trial',
  'Review',
  'Observational study',
  'Case report',
] as const
export type StudyType = (typeof STUDY_TYPES)[number]

export type Filters = {
  year_from: number | null
  year_to: number | null
  study_types: StudyType[]
}

export const NO_FILTERS: Filters = { year_from: null, year_to: null, study_types: [] }

const TRIALS_MAX_AGE_MS = 24 * 60 * 60 * 1000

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

export type Trial = {
  nct_id: string
  title: string
  status: string
  phases: string[]
  conditions: string[]
  interventions: string[]
  countries: string[]
  enrollment: number | null
  start_date: string | null
  summary: string
  url: string
}

export type TrialsBlock = {
  status: BlockStatus
  items: Trial[]
  stale: boolean
  fetched_at: string | null
  attempts: number
  error: string | null
  updated_at: string
}

export type ThreadEntry = {
  id: string
  question: string
  created_at: string
  bottom_line: string
}

export type Answer = {
  id: string
  question: string
  topic: Topic
  filters: Filters
  parent_id: string | null
  root_id: string | null
  created_at: string
  studies: StudiesBlock
  bottom_line: BottomLineBlock
  trials: TrialsBlock
  thread: ThreadEntry[]
}

export type HistoryItem = {
  id: string
  question: string
  topic: Topic
  created_at: string
  status: OverallStatus
  is_follow_up: boolean
}

type AskOptions = { topic?: Topic; filters?: Filters; parentId?: string }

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

export function hasFilters(filters: Filters): boolean {
  return filters.year_from !== null || filters.year_to !== null || filters.study_types.length > 0
}

export async function askQuestion(question: string, options: AskOptions = {}): Promise<string> {
  const { topic, filters, parentId } = options
  const response = await fetch('/api/questions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      ...(topic && { topic }),
      ...(filters && hasFilters(filters) && { filters }),
      ...(parentId && { parent_id: parentId }),
    }),
  })
  if (response.status === 422) {
    const detail = await detailOf(response)
    if (typeof detail === 'object' && detail !== null && 'topics' in detail && 'message' in detail) {
      const matched = 'matched' in detail ? (detail.matched as Topic[]) : []
      throw new TopicRequiredError(String(detail.message), matched.length > 0 ? matched : (detail.topics as Topic[]))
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

export async function listHistory(limit: number = 20): Promise<HistoryItem[]> {
  const response = await fetch(`/api/questions?limit=${limit}`)
  if (!response.ok) return failWith(response, 'Could not load the history.')
  return (await response.json()) as HistoryItem[]
}

export function needsTrialsRefresh(trials: TrialsBlock, now: number = Date.now()): boolean {
  if (trials.status === 'pending') return false
  if (trials.status === 'failed' || trials.fetched_at === null) return true
  return now - new Date(trials.fetched_at).getTime() > TRIALS_MAX_AGE_MS
}

export function isTerminal(answer: Answer): boolean {
  return [answer.studies.status, answer.bottom_line.status, answer.trials.status].every(
    (status) => status !== 'pending',
  )
}
