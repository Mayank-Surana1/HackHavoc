import { useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from 'react'
import { ShieldCheck } from 'lucide-react'
import { login, request } from '../api'
import { Brand } from '../components/Brand'
import type { Session } from '../types'

type Props = {
  onSignedIn: (session: Session) => void
  notice?: string
}

export function SignInPage({ onSignedIn, notice }: Props) {
  const [registering, setRegistering] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [registered, setRegistered] = useState(false)

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setBusy(true)
    const form = new FormData(event.currentTarget)

    try {
      const session = await login(
        String(form.get('email')),
        String(form.get('password')),
        String(form.get('totp') || '') || undefined,
      )
      onSignedIn(session)
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function registerCentre(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setBusy(true)
    const form = new FormData(event.currentTarget)

    try {
      await request('/auth/register-centre', undefined, {
        method: 'POST',
        body: JSON.stringify({
          full_name: form.get('name'),
          email: form.get('email'),
          password: form.get('password'),
          centre_name: form.get('centre'),
          registration_id: form.get('reference'),
        }),
      })
      setRegistered(true)
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="grid min-h-screen bg-white lg:grid-cols-[1.05fr_.95fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-slate-900 p-12 text-white xl:p-16 lg:flex">
        <div className="absolute -right-36 -bottom-40 h-[34rem] w-[34rem] rounded-full border border-white/10" />
        <div className="absolute -right-20 -bottom-24 h-[25rem] w-[25rem] rounded-full border border-white/10" />
        <Brand light />
        <div className="relative max-w-xl">
          <span className="text-xs font-semibold uppercase tracking-[.2em] text-sky-300">Secure examination operations</span>
          <h1 className="mt-6 text-5xl font-semibold text-white leading-[1.08] tracking-[-.04em]">Every paper.<br />Accounted for.</h1>
          <p className="mt-6 max-w-md text-base leading-7 text-slate-200">A controlled workflow from question setting to trustee review and timed centre release.</p>
          <div className="mt-10 flex items-center gap-3 text-sm text-slate-200">
            <ShieldCheck size={18} className="text-sky-300" /> 3-of-5 approvals · AES-GCM encrypted
          </div>
        </div>
        <p className="text-xs text-slate-400">GHOST PAPER · OPERATIONS CONSOLE</p>
      </section>

      <section className="flex items-center justify-center bg-canvas px-6 py-12">
        <div className="w-full max-w-sm fade-up">
          <div className="mb-10 lg:hidden"><Brand /></div>
          {registering ? (
            <div>
              <button className="mb-6 text-sm font-medium text-accent" onClick={() => { setRegistering(false); setError('') }}>← Back to sign in</button>
              {registered ? (
                <>
                  <h2 className="text-2xl font-semibold">Request received</h2>
                  <p className="mt-2 text-sm leading-6 text-muted">An administrator will review the centre details. After approval, sign in to set up an authenticator app before opening examination papers.</p>
                  <button onClick={() => { setRegistering(false); setRegistered(false) }} className="mt-6 rounded-xl bg-ink px-4 py-3 text-sm font-semibold text-white">Back to sign in</button>
                </>
              ) : (
                <form onSubmit={registerCentre}>
                  <p className="text-sm font-medium text-accent">Centre access</p>
                  <h2 className="mt-2 text-3xl font-semibold tracking-tight">Request registration</h2>
                  <p className="mt-2 text-sm text-slate-700">Your account will be pending until an administrator reviews it.</p>
                  <div className="mt-7 space-y-4">
                    <Field label="Centre name" name="centre" required />
                    <Field label="Registration reference" name="reference" />
                    <Field label="Contact name" name="name" required />
                    <Field label="Work email" name="email" type="email" required />
                    <Field label="Password (12+ characters)" name="password" type="password" minLength={12} required />
                  </div>
                  {error && <ErrorMessage>{error}</ErrorMessage>}
                  <button disabled={busy} className="mt-6 w-full rounded-xl bg-accent px-4 py-3 text-sm font-semibold text-white disabled:opacity-60">
                    {busy ? 'Sending request…' : 'Send for admin review'}
                  </button>
                </form>
              )}
            </div>
          ) : (
            <form onSubmit={signIn}>
              <p className="text-sm font-semibold text-blue-800">Welcome back</p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight">Sign in to your workspace</h2>
              <p className="mt-2 text-sm text-slate-700">Use your assigned account to continue.</p>
              {notice && <p className="mt-4 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900">{notice}</p>}
              <div className="mt-8 space-y-5">
                <Field label="Work email" name="email" type="email" autoComplete="username" placeholder="name@organization.org" required />
                <Field label="Password" name="password" type="password" autoComplete="current-password" required />
                <Field label="Authenticator code" name="totp" inputMode="numeric" maxLength={6} placeholder="6-digit code" />
              </div>
              {error && <ErrorMessage>{error}</ErrorMessage>}
              <button disabled={busy} className="mt-7 w-full rounded-xl border border-blue-800 bg-blue-700 px-4 py-3 text-sm font-semibold text-white shadow-soft hover:bg-blue-800 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-blue-700/20 disabled:cursor-not-allowed disabled:opacity-60">
                {busy ? 'Signing in…' : 'Continue securely'}
              </button>
              <p className="mt-5 text-center text-xs text-slate-700">A centre needs approval before it can receive a paper.</p>
              <button type="button" onClick={() => { setError(''); setRegistering(true) }} className="mt-3 w-full text-sm font-semibold text-blue-800 hover:text-blue-950">
                Register an examination centre
              </button>
            </form>
          )}
        </div>
      </section>
    </main>
  )
}

function Field({ label, name, type = 'text', ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className="block text-sm font-semibold text-slate-900">
      {label}
      <input name={name} type={type} {...props} className="mt-2 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition placeholder:text-slate-500 focus:border-blue-700 focus:ring-4 focus:ring-blue-700/10" />
    </label>
  )
}

export function ErrorMessage({ children }: { children: ReactNode }) {
  return <p className="mt-4 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{children}</p>
}
