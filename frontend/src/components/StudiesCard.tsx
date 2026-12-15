import type { ReactNode } from 'react'
import { BookOpen, ExternalLink } from 'lucide-react'
import type { StudiesBlock } from '../api.ts'
import { Card, Failed, Muted, RefBadge, Skeleton } from './Card.tsx'

type Props = { block: StudiesBlock; isFiltered?: boolean; onRetry: () => Promise<void> }

export function StudiesCard({ block, isFiltered = false, onRetry }: Props): ReactNode {
  return (
    <Card title="Studies" icon={<BookOpen aria-hidden className="size-4" />}>
      {block.status === 'pending' && <Skeleton label="Finding studies" lines={5} />}
      {block.status === 'empty' && (
        <Muted>
          {isFiltered ? 'No papers match these filters.' : 'No papers in the library match this question.'}
        </Muted>
      )}
      {block.status === 'failed' && (
        <Failed message={block.error ?? 'The studies could not be loaded.'} onRetry={onRetry} />
      )}
      {block.status === 'ready' && (
        <ol className="divide-y divide-slate-100">
          {block.items.map((study) => (
            <li key={study.pmid} data-testid="study" className="flex gap-3 py-3 first:pt-0 last:pb-0">
              <RefBadge refNumber={study.ref} />
              <div className="min-w-0 flex-1">
                <a
                  href={`https://pubmed.ncbi.nlm.nih.gov/${study.pmid}/`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-start gap-1 font-medium text-slate-900 hover:text-sky-700 hover:underline focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none"
                >
                  {study.title}
                  <ExternalLink aria-hidden className="mt-1 size-3.5 shrink-0 text-slate-400" />
                </a>
                <p className="mt-0.5 text-sm text-slate-500">
                  {[study.journal, study.year ?? 'year unknown'].filter(Boolean).join(' · ')}
                </p>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                  {study.study_type}
                </span>
                {study.cited && (
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs text-emerald-700">
                    Cited
                  </span>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}
