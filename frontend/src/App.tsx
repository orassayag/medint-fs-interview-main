import { useEffect, useState } from 'react'
import { Stethoscope } from 'lucide-react'
import { retryBlock, type RetryBlock } from './api.ts'
import { AnswerView } from './components/AnswerView.tsx'
import { Skeleton } from './components/Card.tsx'
import { QuestionForm } from './components/QuestionForm.tsx'
import { useAnswer } from './hooks/useAnswer.ts'

function idFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get('q')
}

function App() {
  const [answerId, setAnswerId] = useState<string | null>(idFromUrl)
  const [retryError, setRetryError] = useState<string | null>(null)
  const { answer, error, refresh } = useAnswer(answerId)

  useEffect(() => {
    const onPopState = () => setAnswerId(idFromUrl())
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const openAnswer = (id: string) => {
    const url = new URL(window.location.href)
    url.searchParams.set('q', id)
    window.history.pushState(null, '', url)
    setRetryError(null)
    setAnswerId(id)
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

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl items-center gap-2 px-4 py-3">
          <span className="flex size-8 items-center justify-center rounded-lg bg-sky-600 text-white">
            <Stethoscope aria-hidden className="size-4" />
          </span>
          <span className="font-semibold">Evidence answers</span>
        </div>
      </header>
      <main className="mx-auto max-w-4xl space-y-6 px-4 py-6">
        <div>
          <h1 className="text-2xl font-semibold">Ask a treatment question</h1>
          <p className="text-sm text-slate-500">
            Glioblastoma, type 2 diabetes, heart failure or sepsis — answered from published studies.
          </p>
        </div>
        <QuestionForm onAsked={openAnswer} />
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
        {answer && <AnswerView answer={answer} onRetry={retry} />}
      </main>
    </div>
  )
}

export default App
