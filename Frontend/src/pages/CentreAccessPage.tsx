import { Building2, LogOut } from 'lucide-react'
import { Brand } from '../components/Brand'
import { StatusBadge } from '../components/StatusBadge'
import type { Session } from '../types'

export function CentreAccessPage({ session, onSignOut }: { session: Session; onSignOut: () => void }) {
  const status = session.centre_status ?? 'pending'
  const message = status === 'approved'
    ? 'Your centre is approved. Sign in again and set up an authenticator app to open the paper portal.'
    : status === 'rejected'
      ? 'The administrator could not approve this registration. Contact your examination administrator for next steps.'
      : 'Your registration is in the administrator review queue. Paper access will open after approval.'

  return (
    <main className="min-h-screen bg-canvas px-5 py-8">
      <header className="mx-auto flex max-w-5xl items-center justify-between">
        <Brand />
        <button onClick={onSignOut} className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted hover:bg-white"><LogOut size={16} /> Sign out</button>
      </header>
      <section className="mx-auto mt-20 max-w-lg rounded-2xl border border-black border-line bg-white p-8 text-center shadow-soft">
        <div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-blue-50 text-accent"><Building2 size={22} /></div>
        <h1 className="mt-5 text-2xl font-semibold">Centre registration</h1>
        <div className="mt-3"><StatusBadge status={status} /></div>
        <p className="mt-4 text-sm leading-6 text-black">{message}</p>
      </section>
    </main>
  )
}
