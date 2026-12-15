import { useState, type FormEvent, type ReactNode } from 'react'
import { Loader2, Send } from 'lucide-react'
import {
  askQuestion,
  NO_FILTERS,
  STUDY_TYPES,
  TopicRequiredError,
  type Filters,
  type StudyType,
  type Topic,
} from '../api.ts'

type Props = { onAsked: (id: string) => void; parentId?: string }

const MIN_YEAR = 1980
const MAX_YEAR = new Date().getFullYear()

const chipClass =
  'rounded-full border px-3 py-1 text-sm focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none disabled:opacity-60'

function parseYear(value: string): number | null {
  const year = Number.parseInt(value, 10)
  return Number.isNaN(year) ? null : year
}

function FilterRow({ filters, onChange }: { filters: Filters; onChange: (filters: Filters) => void }) {
  const toggle = (studyType: StudyType) => {
    const isSelected = filters.study_types.includes(studyType)
    onChange({
      ...filters,
      study_types: isSelected
        ? filters.study_types.filter((selected) => selected !== studyType)
        : [...filters.study_types, studyType],
    })
  }

  return (
    <fieldset className="mt-3 space-y-2">
      <legend className="mb-1.5 text-sm font-medium text-slate-700">Narrow the papers (optional)</legend>
      <div className="grid grid-cols-2 gap-3 sm:max-w-xs">
        {(['year_from', 'year_to'] as const).map((key) => (
          <label key={key} className="text-xs text-slate-500">
            {key === 'year_from' ? 'From year' : 'To year'}
            <input
              type="number"
              inputMode="numeric"
              min={MIN_YEAR}
              max={MAX_YEAR}
              value={filters[key] ?? ''}
              onChange={(event) => onChange({ ...filters, [key]: parseYear(event.target.value) })}
              placeholder={key === 'year_from' ? String(MIN_YEAR) : String(MAX_YEAR)}
              className="mt-1 block h-9 w-full rounded-lg border border-slate-300 px-2 text-sm text-slate-900 focus-visible:border-sky-500 focus-visible:ring-2 focus-visible:ring-sky-200 focus-visible:outline-none"
            />
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Study types">
        {STUDY_TYPES.map((studyType) => {
          const isSelected = filters.study_types.includes(studyType)
          return (
            <button
              key={studyType}
              type="button"
              aria-pressed={isSelected}
              onClick={() => toggle(studyType)}
              className={`${chipClass} ${
                isSelected
                  ? 'border-sky-600 bg-sky-600 text-white hover:bg-sky-700'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {studyType}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

export function QuestionForm({ onAsked, parentId }: Props): ReactNode {
  const isFollowUp = parentId !== undefined
  const [question, setQuestion] = useState('')
  const [filters, setFilters] = useState<Filters>(NO_FILTERS)
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [topicChoices, setTopicChoices] = useState<Topic[]>([])

  const hasYearError =
    filters.year_from !== null && filters.year_to !== null && filters.year_from > filters.year_to
  const canSend = !isSending && question.trim().length >= 3 && !hasYearError

  const send = async (topic?: Topic) => {
    setIsSending(true)
    setError(null)
    try {
      const id = await askQuestion(question.trim(), isFollowUp ? { parentId } : { topic, filters })
      setTopicChoices([])
      if (isFollowUp) setQuestion('')
      onAsked(id)
    } catch (caught) {
      if (caught instanceof TopicRequiredError) {
        setTopicChoices(caught.topics)
        setError(caught.message)
      } else {
        setError(caught instanceof Error ? caught.message : 'Could not send the question.')
      }
    } finally {
      setIsSending(false)
    }
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (canSend) void send()
  }

  const fieldId = isFollowUp ? 'follow-up' : 'question'

  return (
    <form onSubmit={submit} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <label htmlFor={fieldId} className="mb-1.5 block text-sm font-medium text-slate-700">
        {isFollowUp ? 'Ask a follow-up' : 'Treatment question'}
      </label>
      <textarea
        id={fieldId}
        dir="auto"
        rows={isFollowUp ? 2 : 3}
        value={question}
        maxLength={500}
        onChange={(event) => {
          setQuestion(event.target.value)
          setTopicChoices([])
        }}
        placeholder={
          isFollowUp
            ? 'e.g. What about patients over 70?'
            : 'e.g. Would adding temozolomide to radiotherapy help a newly diagnosed glioblastoma patient live longer?'
        }
        className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-slate-900 placeholder:text-slate-400 focus-visible:border-sky-500 focus-visible:ring-2 focus-visible:ring-sky-200 focus-visible:outline-none"
      />
      {!isFollowUp && <FilterRow filters={filters} onChange={setFilters} />}
      {hasYearError && (
        <p role="alert" className="mt-2 text-sm text-amber-700">
          The "from" year must not be after the "to" year.
        </p>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-amber-700">
          {error}
        </p>
      )}
      {topicChoices.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {topicChoices.map((topic) => (
            <button
              key={topic}
              type="button"
              disabled={isSending}
              onClick={() => void send(topic)}
              className={`${chipClass} border-sky-200 bg-sky-50 text-sky-800 capitalize hover:bg-sky-100`}
            >
              {topic}
            </button>
          ))}
        </div>
      )}
      <div className="mt-3 flex justify-end">
        <button
          type="submit"
          disabled={!canSend}
          className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 font-medium text-white hover:bg-sky-700 focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:outline-none active:bg-sky-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isSending ? <Loader2 aria-hidden className="size-4 animate-spin" /> : <Send aria-hidden className="size-4" />}
          {isFollowUp ? 'Ask follow-up' : 'Ask'}
        </button>
      </div>
    </form>
  )
}
