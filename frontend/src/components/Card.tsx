import { useState, type ReactNode } from 'react'
import { RotateCw } from 'lucide-react'

type CardProps = { title: string; icon: ReactNode; children: ReactNode }

export function Card({ title, icon, children }: CardProps): ReactNode {
  const headingId = `${title.toLowerCase().replaceAll(' ', '-')}-heading`
  return (
    <section
      aria-labelledby={headingId}
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <h2
        id={headingId}
        className="mb-3 flex items-center gap-2 text-sm font-semibold tracking-wide text-slate-500 uppercase"
      >
        {icon}
        {title}
      </h2>
      {children}
    </section>
  )
}

export function Skeleton({ label, lines = 3 }: { label: string; lines?: number }): ReactNode {
  return (
    <div role="status" aria-label={label} className="space-y-2">
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="h-4 animate-pulse rounded bg-slate-200"
          style={{ width: `${100 - index * 12}%` }}
        />
      ))}
    </div>
  )
}

export function Muted({ children }: { children: ReactNode }): ReactNode {
  return <p className="text-sm text-slate-500">{children}</p>
}

type FailedProps = { message: string; onRetry: () => Promise<void> }

export function Failed({ message, onRetry }: FailedProps): ReactNode {
  const [isRetrying, setIsRetrying] = useState(false)

  const retry = async () => {
    setIsRetrying(true)
    try {
      await onRetry()
    } finally {
      setIsRetrying(false)
    }
  }

  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-red-700">
      <span>{message}</span>
      <button
        type="button"
        onClick={retry}
        disabled={isRetrying}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-md border border-red-200 px-3 py-1.5 font-medium hover:bg-red-50 focus-visible:ring-2 focus-visible:ring-red-400 focus-visible:outline-none disabled:opacity-60"
      >
        <RotateCw aria-hidden className={`size-4 ${isRetrying ? 'animate-spin' : ''}`} />
        {isRetrying ? 'Retrying…' : 'Retry'}
      </button>
    </div>
  )
}

export function RefBadge({ refNumber }: { refNumber: number }): ReactNode {
  return (
    <span className="inline-flex min-w-6 items-center justify-center rounded bg-sky-100 px-1.5 text-xs font-semibold text-sky-800">
      {refNumber}
    </span>
  )
}
