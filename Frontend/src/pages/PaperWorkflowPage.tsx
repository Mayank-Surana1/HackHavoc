import { Fragment, useEffect, useState, type FormEvent } from 'react'
import { ArrowDownToLine, Plus, ShieldCheck, Trash2 } from 'lucide-react'
import { request } from '../api'
import { StatusBadge } from '../components/StatusBadge'
import type { Centre, Paper, Session } from '../types'

type Props = {
  session: Session
  papers: Paper[]
  busy: boolean
  onVote: (id: string, vote: 'approve' | 'reject') => void
  onRelease: (id: string) => void
  onCreate: (payload: unknown) => Promise<void>
  onDelete: (id: string) => void
  onDownload: (id: string) => void
  onVerifyPaperAccess: (id: string, code: string) => Promise<void>
  verifiedPaperContents: Record<string, string>
  verifiedPaperWatermarks: Record<string, { centre_name: string; watermark_code: string }>
}

export function PaperWorkflowPage({ session, papers, busy, onVote, onRelease, onCreate, onDelete, onDownload, onVerifyPaperAccess, verifiedPaperContents, verifiedPaperWatermarks }: Props) {
  const isAdmin = session.role === 'admin'
  const title = session.role === 'trustee' ? 'Review queue' : session.role === 'centre' ? 'Released to your centre' : 'All examination papers'
  const [openReview, setOpenReview] = useState<string | null>(null)
  const [reviewText, setReviewText] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [accessCodes, setAccessCodes] = useState<Record<string, string>>({})
  const [verifyingPaperId, setVerifyingPaperId] = useState<string | null>(null)
  const [visiblePaperId, setVisiblePaperId] = useState<string | null>(null)

  async function toggleReview(paperId: string) {
    if (openReview === paperId) {
      setOpenReview(null)
      setReviewText('')
      return
    }
    setReviewError('')
    try {
      const result = await request<{ content: string }>(`/papers/${paperId}/review-content`, session.access_token)
      setReviewText(result.content)
      setOpenReview(paperId)
    } catch (cause) {
      setReviewError((cause as Error).message)
    }
  }

  async function submitAccessCode(event: FormEvent<HTMLFormElement>, paperId: string) {
    event.preventDefault()
    const code = accessCodes[paperId] ?? ''
    setVerifyingPaperId(paperId)
    try {
      await onVerifyPaperAccess(paperId, code)
      setVisiblePaperId(paperId)
    } catch {
      // The app-level error banner displays the API's specific message.
    } finally {
      setVerifyingPaperId(null)
    }
  }

  return (
    <>
      {isAdmin && <NewPaperForm token={session.access_token} busy={busy} onCreate={onCreate} />}
      <section className="overflow-hidden rounded-2xl border border-line bg-white shadow-soft">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold">{title}</h2>
            <p className="mt-1 text-xs text-muted">
              {session.role === 'trustee'
                ? 'Review both candidates. The first candidate to receive three approvals wins and closes the other candidate.'
                : session.role === 'centre'
                  ? 'Enter the current six-digit code from your enrolled authenticator app to open a paper.'
                  : session.role === 'admin'
                    ? 'Two matched candidates enter one trustee review batch. The approved winner can be released to its centres.'
                    : 'Status changes are recorded in the audit trail.'}
            </p>
          </div>
          <span className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-xs text-muted">{papers.length} records</span>
        </div>
        {reviewError && <p className="border-b border-rose-100 bg-rose-50 px-5 py-3 text-sm text-rose-700">{reviewError}</p>}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left">
            <thead className="bg-slate-50/80 text-[11px] uppercase tracking-wider text-muted">
              <tr>{['Paper / centre', 'Release time', 'Trustee approvals', 'Status', ''].map(label => <th key={label} className="px-5 py-3 font-semibold">{label}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-line">
              {papers.map(paper => (
                <Fragment key={paper.id}>
                <tr className="transition hover:bg-slate-50/60">
                  <td className="px-5 py-4">
                    <p className="text-sm font-semibold">{paper.id}</p>
                    <p className="mt-1 text-xs text-muted">
                      {paper.candidate_number ? `Candidate ${paper.candidate_number} of 2 · ` : ''}
                      {session.role === 'centre' ? `Version ${paper.version}` : `Shared with ${paper.recipient_count ?? 1} centre${(paper.recipient_count ?? 1) === 1 ? '' : 's'} · version ${paper.version}`}
                    </p>
                  </td>
                  <td className="px-5 py-4 text-sm text-muted">{new Date(paper.release_at).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                  <td className="px-5 py-4">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100">
                        <div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${Math.min((paper.approvals ?? 0) / 5 * 100, 100)}%` }} />
                      </div>
                      <span className="text-xs font-medium">{paper.approvals ?? 0} / 5</span>
                    </div>
                  </td>
                  <td className="px-5 py-4"><StatusBadge status={paper.status} /></td>
                  <td className="px-5 py-4 text-right">
                    {session.role === 'trustee' && paper.status === 'awaiting_review' ? (
                      <div className="flex justify-end gap-2">
                        <button onClick={() => void toggleReview(paper.id)} className="rounded-lg border border-line px-3 py-2 text-xs font-medium hover:bg-slate-50">{openReview === paper.id ? 'Hide paper' : 'Review paper'}</button>
                        <button disabled={busy || openReview !== paper.id} onClick={() => onVote(paper.id, 'reject')} className="rounded-lg border border-line px-3 py-2 text-xs font-medium hover:border-rose-200 hover:text-rose-600 disabled:opacity-50">Reject</button>
                        <button disabled={busy || openReview !== paper.id} onClick={() => onVote(paper.id, 'approve')} className="rounded-lg bg-ink px-3 py-2 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50">Approve</button>
                      </div>
                    ) : session.role === 'admin' && paper.status !== 'released' ? (
                      <div className="flex justify-end gap-2">
                        {paper.status === 'approved' && <button disabled={busy} onClick={() => onRelease(paper.id)} className="rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50">Release paper</button>}
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            const candidate = paper.candidate_number ? `Candidate ${paper.candidate_number}` : 'this paper'
                            if (window.confirm(`Delete ${candidate}? Its trustee votes and centre access grants will also be removed. Released papers cannot be deleted.`)) {
                              onDelete(paper.id)
                            }
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-700 transition hover:bg-rose-50 disabled:opacity-50"
                        >
                          <Trash2 size={14} /> Delete
                        </button>
                      </div>
                    ) : session.role === 'centre' && paper.status === 'released' ? verifiedPaperContents[paper.id] ? (
                      <button type="button" onClick={() => setVisiblePaperId(current => current === paper.id ? null : paper.id)} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-xs font-medium hover:bg-slate-50">
                        <ShieldCheck size={14} />{visiblePaperId === paper.id ? 'Hide paper' : 'View verified paper'}
                      </button>
                    ) : (
                      <form onSubmit={event => void submitAccessCode(event, paper.id)} className="flex items-center justify-end gap-2">
                        <input
                          aria-label="Six-digit authenticator code"
                          name={`code-${paper.id}`}
                          type="text"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          pattern="[0-9]{6}"
                          maxLength={6}
                          required
                          value={accessCodes[paper.id] ?? ''}
                          onChange={event => setAccessCodes(current => ({ ...current, [paper.id]: event.target.value.replace(/\D/g, '').slice(0, 6) }))}
                          placeholder="6-digit code"
                          className="w-32 rounded-lg border border-line px-3 py-2 text-xs text-ink placeholder:text-slate-500 focus:border-accent focus:outline-none focus:ring-2 focus:ring-blue-100"
                        />
                        <button disabled={verifyingPaperId === paper.id || accessCodes[paper.id]?.length !== 6} className="rounded-lg bg-ink px-3 py-2 text-xs font-semibold text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50">
                          {verifyingPaperId === paper.id ? 'Checking…' : 'Verify'}
                        </button>
                      </form>
                    ) : <span className="text-xs text-muted">—</span>}
                  </td>
                </tr>
                {session.role === 'centre' && visiblePaperId === paper.id && verifiedPaperContents[paper.id] && (
                  <tr><td colSpan={5} className="bg-slate-50 px-5 py-4">
                    <div className="mb-3 flex items-center justify-between gap-3">
                      <div>
                        <h3 className="text-sm font-semibold">Verified examination paper</h3>
                        <p className="mt-1 text-xs text-muted">Access remains available until the exam access window expires.</p>
                        {verifiedPaperWatermarks[paper.id] && <p className="mt-1 text-xs font-semibold text-slate-700">Centre copy: {verifiedPaperWatermarks[paper.id].centre_name} · watermark {verifiedPaperWatermarks[paper.id].watermark_code}</p>}
                      </div>
                      <button type="button" onClick={() => onDownload(paper.id)} className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-2 text-xs font-medium hover:bg-slate-50"><ArrowDownToLine size={14} /> Download PDF</button>
                    </div>
                    <pre className="max-h-[34rem] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-white p-4 text-xs leading-6 text-ink">{formatQuestionPaper(verifiedPaperContents[paper.id])}</pre>
                  </td></tr>
                )}
                </Fragment>
              ))}
              {openReview && <tr><td colSpan={5} className="bg-slate-50 px-5 py-4"><pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-white p-4 text-xs leading-5 text-ink">{reviewText}</pre></td></tr>}
              {papers.length === 0 && <tr><td colSpan={5} className="px-5 py-12 text-center text-sm text-muted">No papers to show yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

function NewPaperForm({ token, busy, onCreate }: { token: string; busy: boolean; onCreate: (payload: unknown) => Promise<void> }) {
  const [centres, setCentres] = useState<Centre[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    request<Centre[]>('/admin/centres?status=approved', token)
      .then(setCentres)
      .catch(cause => setError((cause as Error).message))
  }, [token])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const releaseTime = new Date(String(form.get('release_at')))
    const examStartTime = new Date(String(form.get('exam_start_at')))
    await onCreate({
      centre_id: form.get('centre_id') === 'all' ? null : form.get('centre_id'),
      release_at: releaseTime.toISOString(),
      exam_start_at: examStartTime.toISOString(),
    })
  }

  return (
    <form onSubmit={submit} className="mb-5 rounded-2xl border border-line bg-white p-5 shadow-soft">
      <div className="flex items-center gap-2"><Plus size={16} className="text-accent" /><h2 className="text-sm font-semibold">Generate two matched paper candidates</h2></div>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <label className="text-xs font-medium text-muted">Send to
          <select name="centre_id" required defaultValue="all" className="mt-1.5 w-full rounded-lg border border-line bg-white px-3 py-2.5 text-sm text-ink">
            <option value="all" disabled={centres.length === 0}>All approved centres ({centres.length})</option>
            {centres.map(centre => <option key={centre.id} value={centre.id}>{centre.centre_name}</option>)}
          </select>
        </label>
        <label className="text-xs font-medium text-muted">Scheduled release time
          <input name="release_at" type="datetime-local" required className="mt-1.5 w-full rounded-lg border border-line px-3 py-2.5 text-sm text-ink" />
        </label>
        <label className="text-xs font-medium text-muted">Examination start time
          <input name="exam_start_at" type="datetime-local" required className="mt-1.5 w-full rounded-lg border border-line px-3 py-2.5 text-sm text-ink" />
        </label>
      </div>
      {error && <p className="mt-2 text-xs text-rose-700">{error}</p>}
      <p className="mt-2 text-xs text-muted">This creates two distinct 30-question candidates with the same difficulty distribution. Trustees select a winner by voting; three approvals close the other candidate. The admin then releases the winner, and each selected centre gets a uniquely watermarked PDF after authenticator verification.</p>
      <button disabled={busy || centres.length === 0} className="mt-3 rounded-lg bg-ink px-3.5 py-2.5 text-xs font-semibold text-white disabled:opacity-60">
        {busy ? 'Generating two candidates…' : 'Generate two candidates for trustee review'}
      </button>
    </form>
  )
}

function formatQuestionPaper(content: string): string {
  try {
    const paper = JSON.parse(content) as { title?: string; questions?: Array<{ topic: string; difficulty: number; body: string; options?: string[] }> }
    if (!Array.isArray(paper.questions)) return content
    const questions = paper.questions.map((question, index) => [
      `${index + 1}. ${question.body}  [${question.topic} · Level ${question.difficulty}]`,
      ...(question.options ?? []).map((option, optionIndex) => `   ${String.fromCharCode(65 + optionIndex)}. ${option}`),
    ].join('\n')).join('\n\n')
    return `${paper.title ?? 'Examination Paper'}\n\n${questions}`
  } catch {
    return content
  }
}
