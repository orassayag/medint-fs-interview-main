import { Fragment, type ReactNode } from 'react'
import { Lightbulb } from 'lucide-react'
import type { BottomLineBlock } from '../api.ts'
import { Card, Failed, Muted, RefBadge, Skeleton } from './Card.tsx'

type Props = { block: BottomLineBlock; isFiltered?: boolean; onRetry: () => Promise<void> }

function WithCitations({ text }: { text: string }) {
  const parts = text.split(/(\[\d+\])/)
  return (
    <p dir="auto" className="leading-relaxed text-slate-800">
      {parts.map((part, index) => {
        const match = /^\[(\d+)\]$/.exec(part)
        return match ? (
          <sup key={index} className="mx-0.5">
            <RefBadge refNumber={Number(match[1])} />
          </sup>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        )
      })}
    </p>
  )
}

export function BottomLineCard({ block, isFiltered = false, onRetry }: Props): ReactNode {
  return (
    <Card title="Bottom line" icon={<Lightbulb aria-hidden className="size-4" />}>
      {block.status === 'pending' && <Skeleton label="Writing the bottom line" />}
      {block.status === 'ready' && <WithCitations text={block.text} />}
      {block.status === 'insufficient' && <Muted>{block.text}</Muted>}
      {block.status === 'empty' && (
        <Muted>
          {isFiltered
            ? 'No papers match these filters, so there is no bottom line.'
            : 'No papers matched, so there is no bottom line.'}
        </Muted>
      )}
      {block.status === 'failed' && (
        <Failed message={block.error ?? 'The bottom line could not be written.'} onRetry={onRetry} />
      )}
    </Card>
  )
}
