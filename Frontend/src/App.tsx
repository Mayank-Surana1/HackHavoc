import { useEffect, useState } from 'react'
import { Activity, BookOpenCheck, Building2, FileCheck2, LogOut, Users, X } from 'lucide-react'
import { logoutSession, request } from './api'
import { Brand } from './components/Brand'
import { MfaSetupNotice } from './components/MfaSetupNotice'
import { CentreRequestsPage } from './pages/CentreRequestsPage'
import { CentreAccessPage } from './pages/CentreAccessPage'
import { OverviewPage } from './pages/OverviewPage'
import { PaperWorkflowPage } from './pages/PaperWorkflowPage'
import { QuestionFormPage } from './pages/QuestionFormPage'
import { QuestionReviewPage } from './pages/QuestionReviewPage'
import { SignInPage } from './pages/SignInPage'
import { TeamFormPage } from './pages/TeamFormPage'
import type { DashboardSummary, Paper, Session } from './types'

const navigation = [
  { id: 'overview', label: 'Overview', icon: Activity, roles: ['admin', 'setter', 'centre', 'trustee'] },
  { id: 'centres', label: 'Centre requests', icon: Building2, roles: ['admin'] },
  { id: 'papers', label: 'Paper workflow', icon: FileCheck2, roles: ['admin', 'trustee', 'centre'] },
  { id: 'questions', label: 'Question bank', icon: BookOpenCheck, roles: ['admin', 'setter'] },
  { id: 'team', label: 'People & roles', icon: Users, roles: ['admin'] },
]

type PageId = (typeof navigation)[number]['id']

export default function App() {
  const [session, setSession] = useState<Session | null>(() => readSession())
  const [activePage, setActivePage] = useState<PageId>('overview')
  const [papers, setPapers] = useState<Paper[]>([])
  const [dashboardSummary, setDashboardSummary] = useState<DashboardSummary | null>(null)
  const [error, setError] = useState('')
  const [signInNotice, setSignInNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [pageRefreshVersion, setPageRefreshVersion] = useState(0)
  const role = session?.role

  async function loadPapers() {
    if (!session || role === 'setter' || (role === 'centre' && session.centre_status !== 'approved')) {
      setPapers([])
      return
    }
    if (session.mfa_setup_required && (role === 'admin' || role === 'trustee')) {
      setPapers([])
      return
    }

    const endpoint = role === 'trustee'
      ? '/papers/review'
      : role === 'centre'
        ? '/papers/mine'
        : '/admin/papers'

    try {
      setPapers(await request<Paper[]>(endpoint, session.access_token))
      setError('')
    } catch (cause) {
      setError((cause as Error).message)
    }
  }

  async function loadDashboardSummary() {
    if (!session || session.mfa_setup_required) {
      setDashboardSummary(null)
      return
    }
    try {
      setDashboardSummary(await request<DashboardSummary>('/dashboard/summary', session.access_token))
    } catch (cause) {
      setError((cause as Error).message)
    }
  }

  function refreshCurrentPage() {
    setError('')
    if (activePage === 'overview' || activePage === 'papers') {
      void loadPapers()
      if (activePage === 'overview') void loadDashboardSummary()
      if (activePage === 'papers') setPageRefreshVersion(version => version + 1)
      return
    }
    if (activePage === 'centres' || activePage === 'questions') {
      setPageRefreshVersion(version => version + 1)
    }
  }

  async function postAction(path: string, payload?: unknown) {
    if (!session) return
    setBusy(true)
    setError('')
    try {
      await request(path, session.access_token, {
        method: 'POST',
        body: payload === undefined ? undefined : JSON.stringify(payload),
      })
      await loadPapers()
      await loadDashboardSummary()
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function downloadPaper(paperId: string) {
    if (!session) return
    try {
      const file = await request<{ content: string; sha256: string }>(
        `/papers/${paperId}/download`,
        session.access_token,
      )
      const hashBuffer = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(file.content))
      const digest = [...new Uint8Array(hashBuffer)]
        .map(byte => byte.toString(16).padStart(2, '0'))
        .join('')

      if (digest !== file.sha256) {
        throw new Error('Integrity check failed. Do not use this paper; contact the administrator.')
      }

      const url = URL.createObjectURL(new Blob([file.content], { type: 'text/plain;charset=utf-8' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `question-paper-${paperId}.txt`
      link.click()
      URL.revokeObjectURL(url)
    } catch (cause) {
      setError((cause as Error).message)
    }
  }

  useEffect(() => {
    if (session) {
      void loadPapers()
    }
  }, [session])

  useEffect(() => {
    if (session && activePage === 'overview') void loadDashboardSummary()
  }, [session, activePage])

  useEffect(() => {
    function handleExpiredSession() {
      sessionStorage.removeItem('gp-session')
      setSession(null)
      setPapers([])
      setDashboardSummary(null)
      setActivePage('overview')
      setSignInNotice('Your session expired. Please sign in again.')
    }

    window.addEventListener('gp:session-expired', handleExpiredSession)
    return () => window.removeEventListener('gp:session-expired', handleExpiredSession)
  }, [])

  if (!session) {
    return <SignInPage notice={signInNotice} onSignedIn={nextSession => {
      setSignInNotice('')
      sessionStorage.setItem('gp-session', JSON.stringify(nextSession))
      setSession(nextSession)
    }} />
  }

  if (session.role === 'centre' && session.centre_status !== 'approved') {
    return <CentreAccessPage session={session} onSignOut={() => {
      void logoutSession()
      sessionStorage.removeItem('gp-session')
      setSession(null)
      setDashboardSummary(null)
    }} />
  }

  const visibleNavigation = navigation.filter(item => item.roles.includes(session.role))

  function signOut() {
    void logoutSession()
    sessionStorage.removeItem('gp-session')
    setSession(null)
    setPapers([])
    setDashboardSummary(null)
    setActivePage('overview')
    setSignInNotice('')
  }

  return (
    <div className="min-h-screen bg-canvas">
      <header className="sticky top-0 z-20 border-b border-line bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-[68px] max-w-[1440px] items-center justify-between px-5 sm:px-8">
          <Brand />
          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-semibold">{session.name}</p>
              <p className="text-[11px] capitalize text-muted">{session.role} workspace</p>
            </div>
            <div className="grid h-9 w-9 place-items-center rounded-full bg-blue-50 text-xs font-semibold text-accent">
              {session.name.slice(0, 1).toUpperCase()}
            </div>
            <button onClick={signOut} title="Sign out" className="rounded-lg p-2 text-muted hover:bg-slate-100 hover:text-ink">
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto grid max-w-[1440px] gap-8 px-5 py-7 sm:px-8 lg:grid-cols-[220px_minmax(0,1fr)] lg:py-10">
        <nav aria-label="Workspace" className="flex gap-1 overflow-x-auto lg:block lg:space-y-1">
          {visibleNavigation.map(item => (
            <button
              key={item.id}
              onClick={() => setActivePage(item.id)}
              className={`flex shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition lg:w-full ${activePage === item.id ? 'bg-white text-ink shadow-soft ring-1 ring-black/[.04]' : 'text-muted hover:bg-white hover:text-ink'}`}
            >
              <item.icon size={17} />{item.label}
            </button>
          ))}
        </nav>

        <main className="min-w-0 fade-up">
          <PageHeading page={activePage} role={session.role} onRefresh={refreshCurrentPage} />
          {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
          {session.mfa_setup_required && <MfaSetupNotice token={session.access_token} />}
          {!session.mfa_setup_required && activePage === 'overview' && <OverviewPage summary={dashboardSummary} papers={papers} onOpen={() => setActivePage(session.role === 'setter' ? 'questions' : 'papers')} />}
          {!session.mfa_setup_required && activePage === 'papers' && (
            <PaperWorkflowPage
              key={pageRefreshVersion}
              session={session}
              papers={papers}
              busy={busy}
              onVote={(id, vote) => postAction(`/papers/${id}/vote`, { vote })}
              onRelease={id => postAction(`/papers/${id}/release`)}
              onCreate={payload => postAction('/papers/generate', payload)}
              onDownload={downloadPaper}
            />
          )}
          {!session.mfa_setup_required && activePage === 'centres' && <CentreRequestsPage key={pageRefreshVersion} token={session.access_token} onError={setError} />}
          {!session.mfa_setup_required && activePage === 'questions' && (session.role === 'admin'
            ? <QuestionReviewPage key={pageRefreshVersion} token={session.access_token} onError={setError} />
            : <QuestionFormPage key={pageRefreshVersion} token={session.access_token} onError={setError} />)}
          {!session.mfa_setup_required && activePage === 'team' && <TeamFormPage token={session.access_token} onError={setError} />}
        </main>
      </div>
    </div>
  )
}

function readSession(): Session | null {
  try {
    return JSON.parse(sessionStorage.getItem('gp-session') || 'null') as Session | null
  } catch {
    return null
  }
}

function PageHeading({ page, role, onRefresh }: { page: PageId; role: Session['role']; onRefresh: () => void }) {
  const headings: Record<PageId, [string, string]> = {
    overview: ['Good morning', 'Here is the current status of your exam operations.'],
    centres: ['Centre access requests', 'Review registrations before assigning examination papers.'],
    papers: [role === 'trustee' ? 'Trustee review' : role === 'centre' ? 'Assigned papers' : 'Paper workflow', 'Review status, approvals and release readiness.'],
    questions: [role === 'admin' ? 'Question review' : 'Question bank', role === 'admin' ? 'Approve setter submissions for use in exam papers.' : 'Submit and track questions for the upcoming paper.'],
    team: ['People & roles', 'Provision setter and trustee accounts with least privilege.'],
  }
  const [title, subtitle] = headings[page]

  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[.16em] text-muted">{new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-[30px]">{title}</h1>
        <p className="mt-1 text-sm text-muted">{subtitle}</p>
      </div>
      {page !== 'team' && (
        <button type="button" onClick={onRefresh} className="flex items-center gap-2 rounded-xl border border-line bg-white px-3.5 py-2.5 text-sm font-medium text-ink hover:border-slate-300">
          <Activity size={15} /> Refresh
        </button>
      )}
    </div>
  )
}

function ErrorBanner({ message, onDismiss }: { message: string; onDismiss: () => void }) {
  return (
    <div className="mb-5 flex items-center justify-between rounded-xl border border-rose-100 bg-rose-50 px-4 py-3 text-sm text-rose-700">
      {message}
      <button onClick={onDismiss} aria-label="Dismiss error"><X size={16} /></button>
    </div>
  )
}
