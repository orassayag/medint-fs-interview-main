import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { needsTrialsRefresh, type Trial, type TrialsBlock } from '../api.ts'
import { TRIALS_SHOWN_FIRST, TrialsCard } from './TrialsCard.tsx'

const NOW = '2026-12-15T10:00:00Z'

function makeTrial(index: number): Trial {
  return {
    nct_id: `NCT${index}`,
    title: `Trial ${index}`,
    status: 'RECRUITING',
    phases: ['PHASE3'],
    conditions: ['Heart Failure'],
    interventions: ['Dapagliflozin'],
    countries: ['France'],
    enrollment: 100,
    start_date: '2024-03',
    summary: '',
    url: `https://clinicaltrials.gov/study/NCT${index}`,
  }
}

function makeBlock(overrides: Partial<TrialsBlock>): TrialsBlock {
  return {
    status: 'ready',
    items: [makeTrial(1)],
    stale: false,
    fetched_at: NOW,
    attempts: 1,
    error: null,
    updated_at: NOW,
    ...overrides,
  }
}

describe('TrialsCard', () => {
  it('labels fresh trials with their fetch time', () => {
    render(<TrialsCard block={makeBlock({})} onRetry={vi.fn()} />)
    expect(screen.getByText(/Recruiting as of/)).toBeInTheDocument()
    expect(screen.queryByText(/not answering/)).not.toBeInTheDocument()
  })

  it('warns that stale trials come from an earlier fetch', () => {
    render(<TrialsCard block={makeBlock({ stale: true, attempts: 3 })} onRetry={vi.fn()} />)
    expect(screen.getByText(/not answering\. Showing trials last fetched/)).toBeInTheDocument()
    expect(screen.getAllByTestId('trial')).toHaveLength(1)
  })

  it('shows a failure with a retry that retries the trials', async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined)
    render(
      <TrialsCard
        block={makeBlock({ status: 'failed', items: [], fetched_at: null, error: 'Trials are unavailable right now.' })}
        onRetry={onRetry}
      />,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Trials are unavailable right now.')
    await userEvent.click(within(alert).getByRole('button', { name: /retry/i }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('keeps old trials visible while a refresh runs', () => {
    render(<TrialsCard block={makeBlock({ status: 'pending' })} onRetry={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('Refreshing trials')
    expect(screen.getAllByTestId('trial')).toHaveLength(1)
  })

  it('shows the top five and reveals the rest on request', async () => {
    const items = Array.from({ length: 8 }, (_, index) => makeTrial(index + 1))
    render(<TrialsCard block={makeBlock({ items })} onRetry={vi.fn()} />)
    expect(screen.getAllByTestId('trial')).toHaveLength(TRIALS_SHOWN_FIRST)
    await userEvent.click(screen.getByRole('button', { name: 'Show all 8 trials' }))
    expect(screen.getAllByTestId('trial')).toHaveLength(8)
  })
})

describe('needsTrialsRefresh', () => {
  const now = new Date(NOW).getTime()
  const hoursAgo = (hours: number) => new Date(now - hours * 3_600_000).toISOString()

  it('refreshes failed or day-old trials only', () => {
    expect(needsTrialsRefresh(makeBlock({ fetched_at: hoursAgo(23) }), now)).toBe(false)
    expect(needsTrialsRefresh(makeBlock({ fetched_at: hoursAgo(25) }), now)).toBe(true)
    expect(needsTrialsRefresh(makeBlock({ status: 'failed', fetched_at: null }), now)).toBe(true)
    expect(needsTrialsRefresh(makeBlock({ status: 'pending', fetched_at: hoursAgo(48) }), now)).toBe(false)
  })
})
