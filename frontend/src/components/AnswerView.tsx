import type { Answer, RetryBlock } from '../api.ts'
import { BottomLineCard } from './BottomLineCard.tsx'
import { StudiesCard } from './StudiesCard.tsx'
import { TrialsCard } from './TrialsCard.tsx'

type Props = { answer: Answer; onRetry: (block: RetryBlock) => Promise<void> }

export function AnswerView({ answer, onRetry }: Props) {
  return (
    <div className="space-y-4">
      <div>
        <p className="text-xs font-medium tracking-wide text-sky-700 uppercase">{answer.topic}</p>
        <h2 dir="auto" className="text-xl font-semibold text-slate-900">
          {answer.question}
        </h2>
      </div>
      <BottomLineCard block={answer.bottom_line} onRetry={() => onRetry('bottom_line')} />
      <StudiesCard block={answer.studies} onRetry={() => onRetry('studies')} />
      <TrialsCard />
    </div>
  )
}
