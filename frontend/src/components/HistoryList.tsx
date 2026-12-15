import { useEffect, useState, type ReactNode } from 'react'
import { CornerDownRight, History } from 'lucide-react'
import { listHistory, type HistoryItem, type OverallStatus } from '../api.ts'
import { Muted, Skeleton } from './Card.tsx'

type Props = { currentId: string | null; reloadKey: string; onOpen: (id: string) => void }

const STATUS_STYLES: Record<OverallStatus, { label: string; className: string }> = {
  pending: { label: 'Building', className: 'bg-sky-50 text-sky-700' },
  ready: { label: 'Done', className: 'bg-emerald-50 text-emerald-700' },
  failed: { label: 'Partial', className: 'bg-amber-50 text-amber-800' },
}

const askedFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function HistoryList({ currentId, reloadKey, onOpen }: Props): ReactNode {
  const [items, setItems] = useState<HistoryItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let isCancelled = false
    listHistory()
      .then((loaded) => {
        if (isCancelled) return
        setItems(loaded)
        setError(null)
      })
      .catch((caught: unknown) => {
        if (!isCancelled) setError(caught instanceof Error ? caught.message : 'Could not load the history.')
      })
    return () => {
      isCancelled = true
    }
  }, [reloadKey])

  return (
    <nav aria-labelledby="history-heading" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h2
          id="history-heading"
          className="flex items-center gap-2 text-sm font-semibold tracking-wide text-slate-500 uppercase"
        >
          <History aria-hidden className="size-4" />
          History
        </h2>
        {items && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{items.length}</span>
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      {!items && !error && <Skeleton label="Loading history" lines={4} />}
      {items?.length === 0 && <Muted>Questions you ask will appear here.</Muted>}
      {items && items.length > 0 && (
        <ul className="-mx-2 max-h-[28rem] space-y-1 overflow-y-auto">
          {items.map((item) => {
            const status = STATUS_STYLES[item.status]
            const isCurrent = item.id === currentId
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onOpen(item.id)}
                  aria-current={isCurrent ? 'page' : undefined}
                  className={`flex w-full gap-2 rounded-lg px-2 py-2 text-left hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none ${
                    isCurrent ? 'bg-sky-50 hover:bg-sky-50' : ''
                  }`}
                >
                  {item.is_follow_up && (
                    <CornerDownRight aria-label="Follow-up" className="mt-0.5 size-4 shrink-0 text-slate-400" />
                  )}
                  <span className="min-w-0 flex-1">
                    <span dir="auto" className="line-clamp-2 text-sm font-medium text-slate-900">
                      {item.question}
                    </span>
                    <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                      <span className="capitalize">{item.topic}</span>
                      <span>{askedFormat.format(new Date(item.created_at))}</span>
                      <span className={`rounded-full px-2 py-0.5 ${status.className}`}>{status.label}</span>
                    </span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </nav>
  )
}
