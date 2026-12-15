import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NO_FILTERS, type Answer, type BlockStatus, type BottomLineStatus } from '../api.ts'
import { POLL_INTERVAL_MS, useAnswer } from './useAnswer.ts'

const NOW = '2026-12-15T10:00:00Z'

function answerWith(studies: BlockStatus, bottomLine: BottomLineStatus): Answer {
  return {
    id: 'a1',
    question: 'Q?',
    topic: 'sepsis',
    filters: NO_FILTERS,
    parent_id: null,
    root_id: null,
    created_at: NOW,
    thread: [],
    studies: { status: studies, items: [], error: null, updated_at: NOW },
    bottom_line: { status: bottomLine, text: '', cited: [], error: null, updated_at: NOW },
    trials: {
      status: 'empty', items: [], stale: false, fetched_at: null, attempts: 0, error: null, updated_at: NOW,
    },
  }
}

function respondWith(...answers: Answer[]) {
  const fetchMock = vi.fn()
  for (const answer of answers) {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(answer), { status: 200 }))
  }
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function advance(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds)
  })
}

describe('useAnswer', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('polls until every block is terminal, then stops', async () => {
    const fetchMock = respondWith(
      answerWith('pending', 'pending'),
      answerWith('ready', 'pending'),
      answerWith('ready', 'ready'),
    )
    const { result } = renderHook(() => useAnswer('a1'))

    await advance(0)
    expect(result.current.answer?.studies.status).toBe('pending')
    await advance(POLL_INTERVAL_MS)
    expect(result.current.answer?.studies.status).toBe('ready')
    await advance(POLL_INTERVAL_MS)
    expect(result.current.answer?.bottom_line.status).toBe('ready')

    await advance(POLL_INTERVAL_MS * 5)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('restarts polling after refresh()', async () => {
    const fetchMock = respondWith(
      answerWith('ready', 'failed'),
      answerWith('ready', 'pending'),
      answerWith('ready', 'ready'),
    )
    const { result } = renderHook(() => useAnswer('a1'))
    await advance(POLL_INTERVAL_MS * 3)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(result.current.answer?.bottom_line.status).toBe('failed')

    act(() => result.current.refresh())
    await advance(0)
    expect(result.current.answer?.bottom_line.status).toBe('pending')
    await advance(POLL_INTERVAL_MS)
    expect(result.current.answer?.bottom_line.status).toBe('ready')
    await advance(POLL_INTERVAL_MS * 3)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('does not poll without an id', async () => {
    const fetchMock = respondWith()
    const { result } = renderHook(() => useAnswer(null))
    await advance(POLL_INTERVAL_MS * 2)
    expect(fetchMock).not.toHaveBeenCalled()
    expect(result.current.answer).toBeNull()
  })

  it('keeps polling through a transient network error', async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('network down'))
      .mockResolvedValueOnce(new Response(JSON.stringify(answerWith('ready', 'ready')), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useAnswer('a1'))
    await advance(0)
    expect(result.current.error).toBe('network down')
    await advance(POLL_INTERVAL_MS)
    expect(result.current.answer?.studies.status).toBe('ready')
    expect(result.current.error).toBeNull()
  })
})
