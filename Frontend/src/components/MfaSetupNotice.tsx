import { useState } from 'react'
import { KeyRound } from 'lucide-react'
import { request } from '../api'

type Props = {
  token: string
  role: 'admin' | 'setter' | 'centre' | 'trustee'
}

export function MfaSetupNotice({ token, role }: Props) {
  const [provisioningUri, setProvisioningUri] = useState('')
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const setupKey = provisioningUri
    ? new URL(provisioningUri).searchParams.get('secret') ?? ''
    : ''

  async function beginEnrollment() {
    try {
      const result = await request<{ otpauth_uri: string }>(
        '/auth/mfa/enroll',
        token,
        { method: 'POST' },
      )
      setProvisioningUri(result.otpauth_uri)
      setMessage('In Microsoft Authenticator, choose Add account → Other account → Enter code manually. Paste the setup key below, choose Time based, then enter the current six-digit code here.')
    } catch (cause) {
      setMessage((cause as Error).message)
    }
  }

  async function confirmEnrollment() {
    try {
      await request('/auth/mfa/confirm?code=' + encodeURIComponent(code), token, { method: 'POST' })
      setMessage('MFA enabled. Sign out and sign in again to refresh your session.')
    } catch (cause) {
      setMessage((cause as Error).message)
    }
  }

  return (
    <section className="mb-5 rounded-2xl border border-amber-200 bg-amber-50 p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
        <KeyRound size={16} /> {role === 'centre' ? 'Set up centre authenticator access' : 'Secure your privileged account with MFA'}
      </div>
      <p className="mt-1 text-xs text-amber-800">
        {role === 'centre'
          ? 'Use Microsoft Authenticator or another TOTP app. The current six-digit code will be required when you sign in and open a released paper.'
          : 'Enroll an authenticator app before using administrator or trustee controls.'}
      </p>

      {!provisioningUri ? (
        <button
          onClick={beginEnrollment}
          className="mt-3 rounded-lg bg-amber-900 px-3 py-2 text-xs font-semibold text-white"
        >
          Set up authenticator
        </button>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <code className="max-w-full break-all rounded bg-white px-2 py-1 text-xs font-semibold tracking-wider">
            {setupKey || 'Setup key unavailable. Select Set up authenticator again.'}
          </code>
          <input
            value={code}
            onChange={event => setCode(event.target.value)}
            inputMode="numeric"
            maxLength={6}
            placeholder="6-digit code"
            className="w-28 rounded-lg border border-amber-200 px-2 py-1.5 text-sm"
          />
          <button
            onClick={confirmEnrollment}
            disabled={code.length !== 6}
            className="rounded-lg bg-amber-900 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
          >
            Verify
          </button>
        </div>
      )}

      {message && <p className="mt-2 text-xs text-amber-900">{message}</p>}
    </section>
  )
}
