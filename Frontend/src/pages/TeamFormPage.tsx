import { useState, type FormEvent } from 'react'
import { Users } from 'lucide-react'
import { request } from '../api'

export function TeamFormPage({ token, onError }: { token: string; onError: (message: string) => void }) {
  const [message, setMessage] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      const result = await request<{ email: string; role: string }>('/admin/users', token, {
        method: 'POST',
        body: JSON.stringify({
          full_name: form.get('name'),
          email: form.get('email'),
          password: form.get('password'),
          role: form.get('role'),
        }),
      })
      setMessage(`${result.role} account created for ${result.email}. Trustees must enroll MFA.`)
      formElement.reset()
    } catch (cause) {
      onError((cause as Error).message)
    }
  }

  return (
    <form onSubmit={submit} className="max-w-2xl rounded-2xl border border-line bg-white p-5 shadow-soft sm:p-7">
      <div className="flex items-start gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-blue-50 text-accent"><Users size={18} /></div>
        <div><h2 className="font-semibold">Provision a team account</h2><p className="mt-1 text-xs text-muted">Grant only the role needed for the person’s work.</p></div>
      </div>
      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <label className="text-sm font-medium">Full name<input name="name" required className="mt-2 w-full rounded-xl border border-line px-4 py-3 text-sm" /></label>
        <label className="text-sm font-medium">Role
          <select name="role" className="mt-2 w-full rounded-xl border border-line bg-white px-4 py-3 text-sm"><option value="setter">Question setter</option><option value="trustee">Trustee</option></select>
        </label>
        <label className="text-sm font-medium sm:col-span-2">Work email<input name="email" type="email" required className="mt-2 w-full rounded-xl border border-line px-4 py-3 text-sm" /></label>
        <label className="text-sm font-medium sm:col-span-2">Temporary password
          <input name="password" type="password" minLength={12} required className="mt-2 w-full rounded-xl border border-line px-4 py-3 text-sm" />
          <span className="mt-1 block text-xs font-normal text-muted">At least 12 characters. Share through a separate secure channel.</span>
        </label>
      </div>
      {message && <p className="mt-4 text-sm text-emerald-700">{message}</p>}
      <button className="mt-6 rounded-xl border border-black border-line px-4 py-3 text-sm font-semibold text-black   hover:bg-slate-500">Create account</button>
    </form>
  )
}
