import { Activity, ArrowUpRight, Check, ChevronDown, ClipboardList, Fingerprint, Shield } from 'lucide-react'
import { StatusBadge } from '../components/StatusBadge'
import type { Paper, Session } from '../types'

export function OverviewPage({ session, papers, onOpen }: { session: Session; papers: Paper[]; onOpen: () => void }) {
  const cards = cardsForRole(session.role)

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map(([label, value, note], index) => (
          <article key={label} className="rounded-2xl border border-line bg-white p-5 shadow-soft">
            <div className="flex items-center justify-between text-xs font-medium text-muted">
              <span>{label}</span>
              <span className={`h-2 w-2 rounded-full ${index === 0 ? 'bg-amber-400' : 'bg-emerald-400'}`} />
            </div>
            <p className="mt-4 text-[26px] font-semibold tracking-tight">{value}</p>
            <p className="mt-1 text-xs text-muted">{note}</p>
          </article>
        ))}
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <section className="rounded-2xl border border-line bg-white p-5 shadow-soft sm:p-6">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold">Recent paper activity</h2>
              <p className="mt-1 text-xs text-muted">Secure chain of custody across the workflow</p>
            </div>
            <button onClick={onOpen} className="flex items-center gap-1 text-xs font-semibold text-accent hover:text-blue-800">
              View workflow <ArrowUpRight size={14} />
            </button>
          </div>
          {papers.length ? (
            <div className="mt-5 space-y-1">
              {papers.slice(0, 3).map(paper => (
                <div key={paper.id} className="flex items-center justify-between gap-3 rounded-xl px-2 py-3 hover:bg-slate-50">
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-50 text-muted"><ClipboardList size={17} /></div>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{paper.id}</p>
                      <p className="mt-0.5 truncate text-xs text-muted">{paper.centre_id} · v{paper.version}</p>
                    </div>
                  </div>
                  <StatusBadge status={paper.status} />
                </div>
              ))}
            </div>
          ) : <p className="py-8 text-center text-sm text-muted">No paper activity yet.</p>}
        </section>

        <section className="rounded-2xl bg-ink p-6 text-white shadow-soft">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[.16em] text-blue-300">Security posture</p>
              <h2 className="mt-3 text-xl font-semibold">Release controls active</h2>
            </div>
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-white/10"><Shield size={20} /></div>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-300">Centre downloads check approval status, trustee threshold and scheduled release time.</p>
          <div className="mt-6 space-y-3 border-t border-white/10 pt-4 text-xs">
            {[
              ['Multi-party approval', '3 of 5 trustees'],
              ['Paper encryption', 'AES-256-GCM'],
              ['Privileged MFA', 'TOTP enabled'],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between">
                <span className="text-slate-400">{label}</span>
                <span className="flex items-center gap-1.5 text-slate-200"><Check size={13} className="text-emerald-300" />{value}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="mt-6 flex items-center gap-3 rounded-2xl border border-blue-100 bg-blue-50/60 p-4">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white text-accent"><Fingerprint size={18} /></div>
        <div className="min-w-0">
          <p className="text-sm font-semibold">Traceable by design</p>
          <p className="mt-0.5 text-xs text-muted">Each paper version carries a SHA-256 fingerprint and records review actions.</p>
        </div>
        <ChevronDown size={16} className="ml-auto rotate-[-90deg] text-muted" />
      </div>
      <p className="mt-3 flex items-center gap-1 text-[11px] text-muted"><Activity size={12} /> Summary figures are sample values in this starter.</p>
    </>
  )
}

function cardsForRole(role: Session['role']): string[][] {
  if (role === 'admin') return [['In review', '08', '2 need your attention'], ['Trustee approvals', '3.4 / 5', 'average per paper'], ['Approved centres', '482', '18 awaiting review'], ['Released this month', '24', 'all integrity verified']]
  if (role === 'trustee') return [['Awaiting your review', '08', '2 due today'], ['Approved by you', '16', 'this examination cycle'], ['Release checks', '03', 'time gated'], ['Active session', 'MFA on', 'TOTP verified']]
  if (role === 'setter') return [['My questions', '32', '6 awaiting review'], ['Topics covered', '08', 'of 10 topics'], ['Review notes', '03', 'need edits'], ['Submission status', 'On track', 'next paper cycle']]
  return [['Assigned papers', '02', 'one releases soon'], ['Next release', '14 Dec', '09:00 local time'], ['Centre status', 'Approved', 'verified account'], ['Device security', 'Verified', 'this device']]
}
