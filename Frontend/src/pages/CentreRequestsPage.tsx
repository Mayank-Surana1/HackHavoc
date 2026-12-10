import { useEffect, useState } from 'react'
import { request } from '../api'
import { StatusBadge } from '../components/StatusBadge'
import type { Centre } from '../types'

export function CentreRequestsPage({ token, onError }: { token: string; onError: (message: string) => void }) {
const [centres, setCentres] = useState<Centre[]>([])
  const [loading, setLoading] = useState(false)

  async function loadCentres() {
    setLoading(true)
    try {
      setCentres(await request<Centre[]>('/admin/centres', token))
    } catch (cause) {
      onError((cause as Error).message)
    } finally {
      setLoading(false)
    }
  }

  async function decide(centreId: string, approve: boolean) {
    try {
      await request(`/admin/centres/${centreId}/decision?approve=${approve}`, token, { method: 'POST' })
      await loadCentres()
    } catch (cause) {
      onError((cause as Error).message)
    }
  }

  useEffect(() => { void loadCentres() }, [token])

  return (
    <section className="rounded-2xl border border-line bg-white p-5 shadow-soft">
      <div className="flex justify-between gap-4">
        <div>
          <h2 className="font-semibold">Centre registration review</h2>
          <p className="mt-1 text-xs text-muted">Verify centre details before assigning a paper.</p>
        </div>
        <button onClick={loadCentres} disabled={loading} className="text-sm font-medium text-accent disabled:opacity-60">
          {loading ? 'Loading…' : 'Load requests'}
        </button>
      </div>
      <div className="mt-3 divide-y divide-line">
        {centres.map(centre => (
          <div key={centre.id} className="flex items-center justify-between gap-4 py-4">
            <div>
              <p className="text-sm font-medium">{centre.centre_name}</p>
              <p className="mt-1 text-xs text-muted">{centre.email} · Ref {centre.registration_id}</p>
            </div>
            {centre.status === 'pending' ? (
              <div className="flex gap-2">
                <button onClick={() => decide(centre.id, false)} className="rounded-lg border border-black border-line px-3 py-2 text-xs text-black">Decline</button>
                <button onClick={() => decide(centre.id, true)} className="rounded-lg border border-line border-black px-3 py-2 text-xs text-black">Approve</button>
              </div>
            ) : <StatusBadge status={centre.status} />}
          </div>
        ))}
        {centres.length === 0 && !loading && <p className="py-10 text-center text-sm text-muted">Load the centre list to review pending registrations.</p>}
      </div>
    </section>
  )
}
