import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Stethoscope } from 'lucide-react'
import { isTerminal, needsTrialsRefresh, retryBlock, type RetryBlock } from './api.ts'
import { AnswerView } from './components/AnswerView.tsx'
import { Skeleton } from './components/Card.tsx'
import { HistoryList } from './components/HistoryList.tsx'
import { QuestionForm } from './components/QuestionForm.tsx'
import { useAnswer } from './hooks/useAnswer.ts'

function idFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get('q')
}

function App(): ReactNode {
  const [answerId, setAnswerId] = useState<string | null>(idFromUrl)
  const [askedCount, setAskedCount] = useState(0)
  const [retryError, setRetryError] = useState<string | null>(null)
  const { answer, error, refresh } = useAnswer(answerId)
  const trialsCheckedIds = useRef(new Set<string>())

  useEffect(() => {
    const onPopState = () => setAnswerId(idFromUrl())
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  useEffect(() => {
    if (!answer || trialsCheckedIds.current.has(answer.id)) return
    trialsCheckedIds.current.add(answer.id)
    if (!needsTrialsRefresh(answer.trials)) return
    retryBlock(answer.id, 'trials')
      .catch((caught: unknown) => {
        setRetryError(caught instanceof Error ? caught.message : 'Could not refresh the trials.')
      })
      .finally(refresh)
  }, [answer, refresh])

  const openAnswer = (id: string) => {
    if (id !== answerId) {
      const url = new URL(window.location.href)
      url.searchParams.set('q', id)
      window.history.pushState(null, '', url)
    }
    setRetryError(null)
    setAnswerId(id)
  }

  const onAsked = (id: string) => {
    trialsCheckedIds.current.add(id)
    setAskedCount((count) => count + 1)
    openAnswer(id)
  }

  const retry = async (block: RetryBlock) => {
    if (!answerId) return
    setRetryError(null)
    try {
      await retryBlock(answerId, block)
    } catch (caught) {
      setRetryError(caught instanceof Error ? caught.message : 'Could not retry.')
    }
    refresh()
  }

  const historyKey = `${askedCount}:${answer?.id ?? ''}:${answer && isTerminal(answer) ? 'done' : 'building'}`

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-3">
          <span className="flex size-8 items-center justify-center rounded-lg bg-sky-600 text-white">
            <Stethoscope aria-hidden className="size-4" />
          </span>
          <span className="font-semibold">Evidence answers</span>
        </div>
      </header>
      <main className="mx-auto grid max-w-6xl items-start gap-6 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0 space-y-6 lg:col-start-1 lg:row-start-1">
          <div>
            <h1 className="text-2xl font-semibold">Ask a treatment question</h1>
            <p className="text-sm text-slate-500">
              Glioblastoma, type 2 diabetes, heart failure or sepsis — answered from published studies.
            </p>
          </div>
          <QuestionForm onAsked={onAsked} />
        </div>
        <aside className="lg:sticky lg:top-6 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <HistoryList currentId={answerId} reloadKey={historyKey} onOpen={openAnswer} />
        </aside>
        <div className="min-w-0 space-y-6 lg:col-start-1 lg:row-start-2">
          {retryError && (
            <p role="alert" className="text-sm text-red-700">
              {retryError}
            </p>
          )}
          {answerId && error && !answer && (
            <p role="alert" className="text-sm text-red-700">
              {error}
            </p>
          )}
          {answerId && !answer && !error && <Skeleton label="Loading the answer" />}
          {answer && <AnswerView answer={answer} onRetry={retry} onOpen={openAnswer} onAsked={onAsked} />}
        </div>
      </main>
    </div>
  )
}

export default App
