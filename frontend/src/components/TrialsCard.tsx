import { FlaskConical } from 'lucide-react'
import { Card, Muted } from './Card.tsx'

export function TrialsCard() {
  return (
    <Card title="Clinical trials" icon={<FlaskConical aria-hidden className="size-4" />}>
      <Muted>Recruiting trials will appear here.</Muted>
    </Card>
  )
}
