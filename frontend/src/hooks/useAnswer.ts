import { useCallback, useEffect, useState } from 'react'
import { ApiError, getAnswer, isTerminal, type Answer } from '../api.ts'

export const POLL_INTERVAL_MS = 1500

type Loaded = { id: string; answer: Answer | null; error: string | null }
type AnswerState = { answer: Answer | null; error: string | null; refresh: () => void }

export function useAnswer(id: string | null): AnswerState {
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const [generation, setGeneration] = useState(0)

  useEffect(() => {
    if (!id) return
    let isCancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const poll = async () => {
      try {
        const answer = await getAnswer(id)
        if (isCancelled) return
        setLoaded({ id, answer, error: null })
        if (isTerminal(answer)) return
      } catch (caught) {
        if (isCancelled) return
        const message = caught instanceof Error ? caught.message : 'Could not load the answer.'
        setLoaded((previous) => ({
          id,
          answer: previous?.id === id ? previous.answer : null,
          error: message,
        }))
        if (caught instanceof ApiError && caught.status === 404) return
      }
      timer = setTimeout(poll, POLL_INTERVAL_MS)
    }

    void poll()
    return () => {
      isCancelled = true
      clearTimeout(timer)
    }
  }, [id, generation])

  const refresh = useCallback(() => setGeneration((value) => value + 1), [])

  const current = loaded && loaded.id === id ? loaded : null
  return { answer: current?.answer ?? null, error: current?.error ?? null, refresh }
}
