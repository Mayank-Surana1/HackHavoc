import { useEffect, useState, type FormEvent } from 'react'
import { Plus } from 'lucide-react'
import { request } from '../api'
import { StatusBadge } from '../components/StatusBadge'
import type { Question } from '../types'

export function QuestionFormPage({ token, onError }: { token: string; onError: (message: string) => void }) {
  const [submitted, setSubmitted] = useState(false)
  const [questions, setQuestions] = useState<Question[]>([])

  async function loadQuestions() {
    try {
      setQuestions(await request<Question[]>('/questions/mine', token))
    } catch (cause) {
      onError((cause as Error).message)
    }
  }

  useEffect(() => { void loadQuestions() }, [token])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      await request('/questions', token, {
        method: 'POST',
        body: JSON.stringify({
          topic: form.get('topic'),
          difficulty: Number(form.get('difficulty')),
          body: form.get('body'),
        }),
      })
      formElement.reset()
      setSubmitted(true)
      await loadQuestions()
    } catch (cause) {
      onError((cause as Error).message)
    }
  }

  return (
    <div className="max-w-3xl space-y-5">
      <form onSubmit={submit} className="rounded-2xl border border-line bg-white p-5 shadow-soft sm:p-7">
        <h2 className="font-semibold">Submit a question</h2>
        <p className="mt-1 text-xs text-muted">Questions are attached to your setter account and enter the review queue.</p>
        <label className="mt-6 block text-sm font-medium">Question text
          <textarea name="body" minLength={10} maxLength={10000} required rows={5} placeholder="Write a clear, self-contained question…" className="mt-2 w-full resize-y rounded-xl border border-line px-4 py-3 text-sm outline-none focus:border-accent focus:ring-4 focus:ring-accent/10" />
        </label>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">Topic
            <input name="topic" required maxLength={100} placeholder="e.g. Data structures" className="mt-2 w-full rounded-xl border border-line px-4 py-3 text-sm outline-none focus:border-accent" />
          </label>
          <label className="text-sm font-medium">Difficulty
            <select name="difficulty" className="mt-2 w-full rounded-xl border border-line bg-white px-4 py-3 text-sm">
              <option value="1">1 · Foundational</option><option value="2">2 · Easy</option><option value="3">3 · Intermediate</option><option value="4">4 · Advanced</option><option value="5">5 · Expert</option>
            </select>
          </label>
        </div>
        {submitted && <p className="mt-4 text-sm text-emerald-700">Question submitted for review.</p>}
        <button className="mt-6 inline-flex items-center gap-2 rounded-xl bg-accent px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700"><Plus size={16} /> Submit question</button>
      </form>
      <section className="overflow-hidden rounded-2xl border border-line bg-white shadow-soft">
        <div className="border-b border-line px-5 py-4">
          <h2 className="text-sm font-semibold">Your submitted questions</h2>
          <p className="mt-1 text-xs text-muted">Review status is updated by an administrator.</p>
        </div>
        {questions.length ? questions.map(question => (
          <article key={question.id} className="flex items-start justify-between gap-4 border-b border-line p-5 last:border-0">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold">{question.topic}</span>
                <span className="text-xs text-muted">Difficulty {question.difficulty}/5</span>
              </div>
              <p className="mt-2 line-clamp-3 whitespace-pre-wrap text-sm leading-6 text-muted">{question.body}</p>
            </div>
            <StatusBadge status={question.status} />
          </article>
        )) : <p className="px-5 py-8 text-center text-sm text-muted">Your submissions will appear here.</p>}
      </section>
    </div>
  )
}
