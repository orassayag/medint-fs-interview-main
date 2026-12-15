import { useState, type ReactNode } from 'react'
import { ExternalLink, FlaskConical, RefreshCw, TriangleAlert } from 'lucide-react'
import type { Trial, TrialsBlock } from '../api.ts'
import { Card, Failed, Muted, Skeleton } from './Card.tsx'

export const TRIALS_SHOWN_FIRST = 5

type Props = { block: TrialsBlock; onRetry: () => Promise<void> }

const fetchedFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

function formatFetched(fetchedAt: string | null): string {
  return fetchedAt ? fetchedFormat.format(new Date(fetchedAt)) : 'an unknown time'
}

function phaseLabel(phases: string[]): string | null {
  const shown = phases.filter((phase) => phase !== 'NA').map((phase) => phase.replace('PHASE', 'Phase '))
  return shown.length > 0 ? shown.join('/') : null
}

function TrialItem({ trial }: { trial: Trial }) {
  const details = [
    phaseLabel(trial.phases),
    trial.enrollment ? `${trial.enrollment.toLocaleString()} participants` : null,
    trial.countries.length > 0
      ? trial.countries.length > 3
        ? `${trial.countries.slice(0, 3).join(', ')} +${trial.countries.length - 3}`
        : trial.countries.join(', ')
      : null,
  ].filter(Boolean)

  return (
    <li data-testid="trial" className="py-3 first:pt-0 last:pb-0">
      <a
        href={trial.url}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-start gap-1 font-medium text-slate-900 hover:text-sky-700 hover:underline focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none"
      >
        {trial.title}
        <ExternalLink aria-hidden className="mt-1 size-3.5 shrink-0 text-slate-400" />
      </a>
      {trial.interventions.length > 0 && (
        <p className="mt-0.5 text-sm text-slate-700">{trial.interventions.join(' · ')}</p>
      )}
      <p className="mt-0.5 text-xs text-slate-500">{[trial.nct_id, ...details].join(' · ')}</p>
    </li>
  )
}

function TrialList({ block }: { block: TrialsBlock }) {
  const [isShowingAll, setIsShowingAll] = useState(false)
  const shown = isShowingAll ? block.items : block.items.slice(0, TRIALS_SHOWN_FIRST)
  const isRefreshing = block.status === 'pending'

  return (
    <div className="space-y-3">
      {block.stale ? (
        <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          The trials registry is not answering. Showing trials last fetched {formatFetched(block.fetched_at)}.
        </p>
      ) : (
        <p className="text-xs text-slate-500">Recruiting as of {formatFetched(block.fetched_at)}</p>
      )}
      {isRefreshing && (
        <p role="status" className="flex items-center gap-1.5 text-xs text-sky-700">
          <RefreshCw aria-hidden className="size-3.5 animate-spin" />
          Refreshing trials…
        </p>
      )}
      <ul className="divide-y divide-slate-100">
        {shown.map((trial) => (
          <TrialItem key={trial.nct_id} trial={trial} />
        ))}
      </ul>
      {block.items.length > TRIALS_SHOWN_FIRST && (
        <button
          type="button"
          onClick={() => setIsShowingAll((value) => !value)}
          className="text-sm font-medium text-sky-700 hover:underline focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none"
        >
          {isShowingAll ? 'Show fewer' : `Show all ${block.items.length} trials`}
        </button>
      )}
    </div>
  )
}

export function TrialsCard({ block, onRetry }: Props): ReactNode {
  const hasItems = block.items.length > 0
  return (
    <Card title="Clinical trials" icon={<FlaskConical aria-hidden className="size-4" />}>
      {block.status === 'pending' && !hasItems && (
        <Skeleton label="Finding recruiting trials" lines={4} />
      )}
      {(block.status === 'ready' || (block.status === 'pending' && hasItems)) && <TrialList block={block} />}
      {block.status === 'empty' && <Muted>No trials for this condition are recruiting right now.</Muted>}
      {block.status === 'failed' && (
        <Failed message={block.error ?? 'Trials are unavailable right now.'} onRetry={onRetry} />
      )}
    </Card>
  )
}
