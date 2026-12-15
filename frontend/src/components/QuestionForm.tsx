import { useState, type FormEvent } from 'react'
import { Loader2, Send } from 'lucide-react'
import { askQuestion, TopicRequiredError, type Topic } from '../api.ts'

type Props = { onAsked: (id: string) => void }

export function QuestionForm({ onAsked }: Props) {
  const [question, setQuestion] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [topicChoices, setTopicChoices] = useState<Topic[]>([])

  const send = async (topic?: Topic) => {
    setIsSending(true)
    setError(null)
    try {
      const id = await askQuestion(question.trim(), topic)
      setTopicChoices([])
      onAsked(id)
    } catch (caught) {
      if (caught instanceof TopicRequiredError) {
        setTopicChoices(caught.topics)
        setError(caught.message)
      } else {
        setError(caught instanceof Error ? caught.message : 'Could not send the question.')
      }
    } finally {
      setIsSending(false)
    }
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (question.trim().length >= 3) void send()
  }

  return (
    <form onSubmit={submit} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <label htmlFor="question" className="mb-1.5 block text-sm font-medium text-slate-700">
        Treatment question
      </label>
      <textarea
        id="question"
        dir="auto"
        rows={3}
        value={question}
        maxLength={500}
        onChange={(event) => {
          setQuestion(event.target.value)
          setTopicChoices([])
        }}
        placeholder="e.g. Would adding temozolomide to radiotherapy help a newly diagnosed glioblastoma patient live longer?"
        className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-slate-900 placeholder:text-slate-400 focus-visible:border-sky-500 focus-visible:ring-2 focus-visible:ring-sky-200 focus-visible:outline-none"
      />
      {error && (
        <p role="alert" className="mt-2 text-sm text-amber-700">
          {error}
        </p>
      )}
      {topicChoices.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {topicChoices.map((topic) => (
            <button
              key={topic}
              type="button"
              disabled={isSending}
              onClick={() => void send(topic)}
              className="rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-sm text-sky-800 capitalize hover:bg-sky-100 focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:outline-none disabled:opacity-60"
            >
              {topic}
            </button>
          ))}
        </div>
      )}
      <div className="mt-3 flex justify-end">
        <button
          type="submit"
          disabled={isSending || question.trim().length < 3}
          className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 font-medium text-white hover:bg-sky-700 focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:outline-none active:bg-sky-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isSending ? <Loader2 aria-hidden className="size-4 animate-spin" /> : <Send aria-hidden className="size-4" />}
          Ask
        </button>
      </div>
    </form>
  )
}
