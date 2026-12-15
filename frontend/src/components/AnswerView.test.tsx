import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { NO_FILTERS, type Answer, type BottomLineBlock, type StudiesBlock } from '../api.ts'
import { AnswerView } from './AnswerView.tsx'

const NOW = '2026-12-15T10:00:00Z'

function makeAnswer(studies: Partial<StudiesBlock>, bottomLine: Partial<BottomLineBlock>): Answer {
  return {
    id: 'a1',
    question: 'Does temozolomide help?',
    topic: 'glioblastoma',
    filters: NO_FILTERS,
    parent_id: null,
    root_id: null,
    created_at: NOW,
    thread: [],
    studies: { status: 'pending', items: [], error: null, updated_at: NOW, ...studies },
    bottom_line: { status: 'pending', text: '', cited: [], error: null, updated_at: NOW, ...bottomLine },
    trials: {
      status: 'empty', items: [], stale: false, fetched_at: null, attempts: 0, error: null, updated_at: NOW,
    },
  }
}

const readyStudies: Partial<StudiesBlock> = {
  status: 'ready',
  items: [
    { ref: 3, pmid: '33', title: 'Cited RCT', year: 2005, journal: 'NEJM', study_type: 'Randomized controlled trial', cited: true },
    { ref: 1, pmid: '11', title: 'Uncited meta', year: 2017, journal: 'Lancet', study_type: 'Meta-analysis', cited: false },
  ],
}

function cardOrder(): string[] {
  return screen.getAllByRole('region').map((region) => region.getAttribute('aria-labelledby') ?? '')
}

describe('AnswerView', () => {
  it('renders the three blocks in fixed order even when studies finish first', () => {
    render(<AnswerView answer={makeAnswer(readyStudies, { status: 'pending' })} onRetry={vi.fn()} />)
    expect(cardOrder()).toEqual(['bottom-line-heading', 'studies-heading', 'clinical-trials-heading'])
    expect(screen.getByRole('status', { name: 'Writing the bottom line' })).toBeInTheDocument()
  })

  it('shows skeletons while both blocks are pending', () => {
    render(<AnswerView answer={makeAnswer({}, {})} onRetry={vi.fn()} />)
    expect(screen.getByRole('status', { name: 'Finding studies' })).toBeInTheDocument()
    expect(screen.getByRole('status', { name: 'Writing the bottom line' })).toBeInTheDocument()
  })

  it('shows each paper with its stored ref, not its list position', () => {
    render(
      <AnswerView
        answer={makeAnswer(readyStudies, { status: 'ready', text: 'Survival rose [3].', cited: [3] })}
        onRetry={vi.fn()}
      />,
    )
    const studies = screen.getAllByTestId('study')
    expect(within(studies[0]).getByText('3')).toBeInTheDocument()
    expect(within(studies[0]).getByText('Cited RCT')).toBeInTheDocument()
    expect(within(studies[1]).getByText('1')).toBeInTheDocument()
    const bottomLine = screen.getByRole('region', { name: /bottom line/i })
    expect(within(bottomLine).getByText('3')).toBeInTheDocument()
  })

  it('shows the insufficient message muted, with the studies still listed', () => {
    const message = "The papers found don't answer this question directly."
    render(
      <AnswerView answer={makeAnswer(readyStudies, { status: 'insufficient', text: message })} onRetry={vi.fn()} />,
    )
    expect(screen.getByText(message)).toBeInTheDocument()
    expect(screen.getAllByTestId('study')).toHaveLength(2)
  })

  it('shows an error with a retry button that retries that block', async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined)
    render(
      <AnswerView
        answer={makeAnswer(readyStudies, { status: 'failed', error: 'The bottom line could not be written.' })}
        onRetry={onRetry}
      />,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('The bottom line could not be written.')
    await userEvent.click(within(alert).getByRole('button', { name: /retry/i }))
    expect(onRetry).toHaveBeenCalledWith('bottom_line')
  })

  it('retries studies from a failed studies block', async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined)
    render(
      <AnswerView
        answer={makeAnswer({ status: 'failed', error: 'The studies could not be loaded.' }, { status: 'failed' })}
        onRetry={onRetry}
      />,
    )
    const studies = screen.getByRole('region', { name: /studies/i })
    await userEvent.click(within(studies).getByRole('button', { name: /retry/i }))
    expect(onRetry).toHaveBeenCalledWith('studies')
  })

  it('shows the filter it used and the no-match message when filters exclude every paper', () => {
    const answer = {
      ...makeAnswer({ status: 'empty' }, { status: 'empty' }),
      filters: { year_from: 2015, year_to: null, study_types: ['Randomized controlled trial' as const] },
    }
    render(<AnswerView answer={answer} onRetry={vi.fn()} />)
    expect(screen.getByTestId('filters-used')).toHaveTextContent('2015 or later')
    expect(screen.getByTestId('filters-used')).toHaveTextContent('Randomized controlled trial')
    expect(screen.getByText('No papers match these filters, so there is no bottom line.')).toBeInTheDocument()
  })

  it('renders a follow-up under the first question of its thread', async () => {
    const onOpen = vi.fn()
    const answer = {
      ...makeAnswer(readyStudies, { status: 'ready', text: 'Older patients gained [3].', cited: [3] }),
      id: 'a2',
      question: 'What about patients over 70?',
      parent_id: 'a1',
      root_id: 'a1',
      thread: [
        { id: 'a1', question: 'Does temozolomide help?', created_at: NOW, bottom_line: 'It helps.' },
        { id: 'a2', question: 'What about patients over 70?', created_at: NOW, bottom_line: '' },
      ],
    }
    render(<AnswerView answer={answer} onRetry={vi.fn()} onOpen={onOpen} onAsked={vi.fn()} />)
    const thread = screen.getByRole('list', { name: 'Conversation' })
    const entries = within(thread).getAllByRole('listitem')
    expect(entries[0]).toHaveTextContent('Does temozolomide help?')
    expect(entries[1]).toHaveTextContent('What about patients over 70?')
    await userEvent.click(within(entries[0]).getByRole('button', { name: 'Does temozolomide help?' }))
    expect(onOpen).toHaveBeenCalledWith('a1')
    expect(screen.getByLabelText('Ask a follow-up')).toBeInTheDocument()
  })
})
