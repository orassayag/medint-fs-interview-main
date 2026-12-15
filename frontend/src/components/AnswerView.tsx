import type { ReactNode } from 'react'
import { CornerDownRight, SlidersHorizontal } from 'lucide-react'
import { hasFilters, type Answer, type Filters, type RetryBlock, type ThreadEntry } from '../api.ts'
import { BottomLineCard } from './BottomLineCard.tsx'
import { QuestionForm } from './QuestionForm.tsx'
import { StudiesCard } from './StudiesCard.tsx'
import { TrialsCard } from './TrialsCard.tsx'

type Props = {
  answer: Answer
  onRetry: (block: RetryBlock) => Promise<void>
  onOpen?: (id: string) => void
  onAsked?: (id: string) => void
}

function filterLabels(filters: Filters): string[] {
  const { year_from: from, year_to: to } = filters
  const years =
    from !== null && to !== null ? `${from}–${to}` : from !== null ? `${from} or later` : to !== null ? `Up to ${to}` : null
  return [...(years ? [years] : []), ...filters.study_types]
}

function Thread({ entries, currentId, onOpen }: { entries: ThreadEntry[]; currentId: string; onOpen?: (id: string) => void }) {
  return (
    <ol aria-label="Conversation" className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      {entries.map((entry, index) => {
        const isCurrent = entry.id === currentId
        return (
          <li key={entry.id} className={index > 0 ? 'flex gap-2 pl-4' : 'flex gap-2'}>
            {index > 0 && <CornerDownRight aria-hidden className="mt-1 size-4 shrink-0 text-slate-400" />}
            <div className="min-w-0 flex-1">
              {isCurrent ? (
                <p dir="auto" aria-current="step" className="font-semibold text-sky-800">
                  {entry.question}
                </p>
              ) : (
                <button
                  type="button"
                  dir="auto"
                  onClick={() => onOpen?.(entry.id)}
                  className="text-left font-medium text-slate-900 hover:text-sky-700 hover:underline focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none"
                >
                  {entry.question}
                </button>
              )}
              {!isCurrent && entry.bottom_line && (
                <p dir="auto" className="mt-0.5 line-clamp-2 text-sm text-slate-500">
                  {entry.bottom_line}
                </p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

export function AnswerView({ answer, onRetry, onOpen, onAsked }: Props): ReactNode {
  const isFiltered = hasFilters(answer.filters)
  return (
    <div className="space-y-4">
      {answer.thread.length > 1 && <Thread entries={answer.thread} currentId={answer.id} onOpen={onOpen} />}
      <div>
        <p className="text-xs font-medium tracking-wide text-sky-700 uppercase">{answer.topic}</p>
        <h2 dir="auto" className="text-xl font-semibold text-slate-900">
          {answer.question}
        </h2>
        {isFiltered && (
          <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid="filters-used">
            <SlidersHorizontal aria-hidden className="size-3.5" />
            <span>Filtered to:</span>
            {filterLabels(answer.filters).map((label) => (
              <span key={label} className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">
                {label}
              </span>
            ))}
          </p>
        )}
      </div>
      <BottomLineCard block={answer.bottom_line} isFiltered={isFiltered} onRetry={() => onRetry('bottom_line')} />
      <StudiesCard block={answer.studies} isFiltered={isFiltered} onRetry={() => onRetry('studies')} />
      <TrialsCard block={answer.trials} onRetry={() => onRetry('trials')} />
      {onAsked && <QuestionForm key={answer.id} parentId={answer.id} onAsked={onAsked} />}
    </div>
  )
}
