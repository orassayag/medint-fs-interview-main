import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QuestionForm } from './QuestionForm.tsx'

function mockCreated(id = 'new-id') {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id }), { status: 201 }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function sentBody(fetchMock: ReturnType<typeof vi.fn>): Record<string, unknown> {
  const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
  return JSON.parse(String(init.body)) as Record<string, unknown>
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('QuestionForm', () => {
  it('sends the chosen filters with the question', async () => {
    const fetchMock = mockCreated()
    const onAsked = vi.fn()
    render(<QuestionForm onAsked={onAsked} />)

    await userEvent.type(screen.getByLabelText('Treatment question'), 'Does metformin help in type 2 diabetes?')
    await userEvent.type(screen.getByLabelText('From year'), '2015')
    await userEvent.click(screen.getByRole('button', { name: 'Randomized controlled trial' }))
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))

    expect(sentBody(fetchMock)).toEqual({
      question: 'Does metformin help in type 2 diabetes?',
      filters: { year_from: 2015, year_to: null, study_types: ['Randomized controlled trial'] },
    })
    expect(onAsked).toHaveBeenCalledWith('new-id')
  })

  it('sends no filters when none are chosen', async () => {
    const fetchMock = mockCreated()
    render(<QuestionForm onAsked={vi.fn()} />)
    await userEvent.type(screen.getByLabelText('Treatment question'), 'Does metformin help?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(sentBody(fetchMock)).toEqual({ question: 'Does metformin help?' })
  })

  it('blocks a year range that runs backwards', async () => {
    mockCreated()
    render(<QuestionForm onAsked={vi.fn()} />)
    await userEvent.type(screen.getByLabelText('Treatment question'), 'Does metformin help?')
    await userEvent.type(screen.getByLabelText('From year'), '2020')
    await userEvent.type(screen.getByLabelText('To year'), '2010')
    expect(screen.getByRole('alert')).toHaveTextContent('must not be after')
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
  })

  it('offers only the conditions the question mentioned when it named more than one', async () => {
    const detail = {
      message: 'This question mentions more than one condition — pick one.',
      matched: ['type 2 diabetes', 'heart failure'],
      topics: ['glioblastoma', 'type 2 diabetes', 'heart failure', 'sepsis'],
    }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail }), { status: 422 })))
    render(<QuestionForm onAsked={vi.fn()} />)
    await userEvent.type(screen.getByLabelText('Treatment question'), 'Diabetes with heart failure?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))

    expect(await screen.findByRole('button', { name: 'heart failure' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'type 2 diabetes' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'sepsis' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'glioblastoma' })).not.toBeInTheDocument()
  })

  it('sends a follow-up with its parent id and no filter row', async () => {
    const fetchMock = mockCreated('child')
    render(<QuestionForm parentId="parent" onAsked={vi.fn()} />)
    expect(screen.queryByLabelText('From year')).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Ask a follow-up'), 'What about patients over 70?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask follow-up' }))
    expect(sentBody(fetchMock)).toEqual({ question: 'What about patients over 70?', parent_id: 'parent' })
  })
})
