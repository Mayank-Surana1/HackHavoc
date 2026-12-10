import { useEffect, useState } from 'react'
import { Check, RefreshCw, X } from 'lucide-react'
import { request } from '../api'
import { StatusBadge } from '../components/StatusBadge'
import type { Question } from '../types'

export function QuestionReviewPage({ token, onError }: { token: string; onError: (message: string) => void }) {
  const [questions, setQuestions] = useState<Question[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)

  async function loadQueue() {
    try {
      setQuestions(await request<Question[]>('/admin/questions?status=submitted', token))
    } catch (cause) {
      onError((cause as Error).message)
    }
  }

  async function decide(questionId: string, approve: boolean) {
    setBusyId(questionId)
    try {
      await request(`/admin/questions/${questionId}/decision?approve=${approve}`, token, { method: 'POST' })
      await loadQueue()
    } catch (cause) {
      onError((cause as Error).message)
    } finally {
      setBusyId(null)
    }
  }

  useEffect(() => { void loadQueue() }, [token])

  return (
    <section className="overflow-hidden rounded-2xl border border-black border-line bg-white shadow-soft">
      <div className="flex items-center justify-between border-b border-black border-line px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold">Setter submissions</h2>
          <p className="mt-1 text-xs text-muted">Only approved questions can be used to prepare a paper.</p>
        </div>
        <button onClick={loadQueue} className="inline-flex items-center gap-2 text-sm font-medium text-accent"><RefreshCw size={14} /> Refresh</button>
      </div>
      <div className="divide-y divide-line">
        {questions.map(question => (
          <article key={question.id} className="p-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold">{question.topic}</span>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-muted">Difficulty {question.difficulty}/5</span>
              <span className="text-xs text-muted">Setter: {question.setter_name}</span>
              <StatusBadge status={question.status} />
            </div>
            <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-ink">{question.body}</p>
            {question.options?.length ? (
              <ol className="mt-2 space-y-1 text-sm text-muted">
                {question.options.map((option, index) => <li key={index}>{String.fromCharCode(65 + index)}. {option}</li>)}
              </ol>
            ) : null}
            <div className="mt-4 flex justify-end gap-2">
              <button disabled={busyId === question.id} onClick={() => decide(question.id, false)} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-xs font-medium hover:border-rose-200 hover:text-rose-600"><X size={14} /> Reject</button>
              <button disabled={busyId === question.id} onClick={() => decide(question.id, true)} className="inline-flex items-center gap-1.5 rounded-lg border border-line border-black px-3 py-2 text-xs font-medium text-black hover:bg-slate-700 hover:text-white"><Check size={14} /> Approve</button>
            </div>
          </article>
        ))}
        {questions.length === 0 && <p className="px-5 py-12 text-center text-sm text-muted">No questions are waiting for review.</p>}
      </div>
    </section>
  )
}
